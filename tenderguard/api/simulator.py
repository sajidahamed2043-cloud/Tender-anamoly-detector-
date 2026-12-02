"""Stateless counterfactual "What-If" bid simulator for TenderGuard.

Allows auditors to test hypothetical bid modifications (dropping a suspected
cover bidder or adjusting quoted prices) on any tender without mutating the
live in-memory ``TenderGuardStore``. Strictly label-free.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from tenderguard.anomaly_detection import combine_risk_score, score_anomalies
from tenderguard.rule_screens import combine_screens


def _build_counterfactual_summary(
    *,
    dropped_count: int,
    price_changed_count: int,
    orig_score: float,
    orig_level: str,
    sim_score: float,
    sim_level: str,
    flags_removed: list[str],
    flags_added: list[str],
) -> str:
    """Build a concise plain-English explanation of the counterfactual outcome."""
    actions: list[str] = []
    if dropped_count > 0:
        actions.append(
            f"Dropping {dropped_count} bidder" + ("s" if dropped_count != 1 else "")
        )
    if price_changed_count > 0:
        verb = "adjusting" if actions else "Adjusting"
        actions.append(
            f"{verb} {price_changed_count} bid price"
            + ("s" if price_changed_count != 1 else "")
        )
    action_text = " and ".join(actions) if actions else "Keeping current bids unchanged"

    diff = round(sim_score - orig_score, 1)
    if diff < 0:
        movement = (
            f"lowered Risk Score from {orig_score:.1f} ({orig_level}) "
            f"to {sim_score:.1f} ({sim_level})"
        )
    elif diff > 0:
        movement = (
            f"raised Risk Score from {orig_score:.1f} ({orig_level}) "
            f"to {sim_score:.1f} ({sim_level})"
        )
    else:
        movement = f"kept Risk Score at {sim_score:.1f} ({sim_level})"

    flag_clauses: list[str] = []
    if flags_removed:
        flag_clauses.append(f"cleared {', '.join(flags_removed)}")
    if flags_added:
        flag_clauses.append(f"triggered {', '.join(flags_added)}")

    if flag_clauses:
        return f"{action_text} {movement} and {'; '.join(flag_clauses)}."
    return f"{action_text} {movement}."


def simulate_tender_counterfactual(
    store: Any,
    tender_id: str,
    bid_modifications: list[dict[str, Any]],
) -> dict[str, Any]:
    """Run a stateless counterfactual simulation for ``tender_id``.

    Parameters
    ----------
    store:
        Live ``TenderGuardStore`` instance (never mutated).
    tender_id:
        Target tender identifier.
    bid_modifications:
        List of dicts ``{"vendor_id": str, "bid_price": float | None, "drop": bool}``.

    Returns
    -------
    dict[str, Any]
        Structured comparison with ``tender_id``, ``original``, ``simulated``,
        ``delta``, and plain-English ``summary``.
    """
    tid = str(tender_id).strip()
    orig_row_df = store.merged_tenders_df[store.merged_tenders_df["tender_id"] == tid]
    if orig_row_df.empty:
        raise KeyError(f"Tender '{tid}' not found")
    orig_row = orig_row_df.iloc[0]

    # Deep-copy bids_df so live store state is never mutated
    sim_bids_df = store.bids_df.copy(deep=True)
    tenders_df = store.tenders_df.copy(deep=True)
    vendors_df = store.vendors_df.copy(deep=True)

    tender_mask = sim_bids_df["tender_id"].astype(str) == tid
    tender_bids = sim_bids_df.loc[tender_mask].copy()
    other_bids = sim_bids_df.loc[~tender_mask]

    existing_vendors = set(tender_bids["bidder_id"].astype(str).tolist())

    drop_vendors: set[str] = set()
    price_updates: dict[str, float] = {}
    for mod in bid_modifications:
        vid = str(mod.get("vendor_id", "")).strip()
        if not vid or vid not in existing_vendors:
            continue
        if bool(mod.get("drop", False)):
            drop_vendors.add(vid)
        elif mod.get("bid_price") is not None:
            new_price = float(mod["bid_price"])
            if new_price <= 0.0:
                raise ValueError(
                    f"Invalid bid_price {new_price} for vendor '{vid}': must be > 0."
                )
            price_updates[vid] = new_price

    # Apply drops
    if drop_vendors:
        tender_bids = tender_bids[
            ~tender_bids["bidder_id"].astype(str).isin(drop_vendors)
        ].copy()

    if len(tender_bids) < 2:
        raise ValueError(
            f"At least 2 bids must remain for tender '{tid}' after drops "
            f"(only {len(tender_bids)} remaining)."
        )

    # Apply price updates and count actual changes
    price_changed_count = 0
    for vid, new_price in price_updates.items():
        vmask = tender_bids["bidder_id"].astype(str) == vid
        if vmask.any():
            old_price = float(tender_bids.loc[vmask, "quoted_price"].iloc[0])
            if abs(new_price - old_price) > 1e-6:
                tender_bids.loc[vmask, "quoted_price"] = new_price
                price_changed_count += 1

    # Recompute rank and is_winner (lowest remaining quoted_price wins)
    tender_bids = tender_bids.sort_values(
        ["quoted_price", "bidder_id"], ascending=[True, True]
    ).reset_index(drop=True)
    tender_bids["rank"] = range(1, len(tender_bids) + 1)
    tender_bids["is_winner"] = tender_bids["rank"] == 1

    combined_sim_bids = pd.concat([other_bids, tender_bids], ignore_index=True)

    # Re-run public Module 2 and Module 3 pipelines on the simulated bids
    sim_rule_df = combine_screens(tenders_df, combined_sim_bids, vendors_df)
    sim_anomaly_df, _sim_feature_df = score_anomalies(
        tenders_df, combined_sim_bids, vendors_df, verbose=False
    )
    sim_risk_df = combine_risk_score(sim_rule_df, sim_anomaly_df)

    # Extract original metrics
    orig_flags = (
        list(orig_row["flags_triggered"])
        if isinstance(orig_row["flags_triggered"], list)
        else []
    )
    orig_score = round(float(orig_row["risk_score"]), 2)
    orig_level = str(orig_row["risk_level"])
    orig_anomaly_score = round(float(orig_row["anomaly_score"]), 2)
    orig_reason = str(orig_row["combined_reason"])

    # Extract simulated metrics for target tender
    sim_risk_row = sim_risk_df[sim_risk_df["tender_id"].astype(str) == tid].iloc[0]
    sim_rule_row = sim_rule_df[sim_rule_df["tender_id"].astype(str) == tid].iloc[0]
    sim_anom_row = sim_anomaly_df[sim_anomaly_df["tender_id"].astype(str) == tid].iloc[0]

    sim_flags = (
        list(sim_rule_row["flags_triggered"])
        if isinstance(sim_rule_row["flags_triggered"], list)
        else []
    )
    sim_score = round(float(sim_risk_row["risk_score"]), 2)
    sim_level = str(sim_risk_row["risk_level"])
    sim_anomaly_score = round(float(sim_anom_row["anomaly_score"]), 2)
    sim_reason = str(sim_risk_row["combined_reason"])

    flags_removed = sorted(set(orig_flags) - set(sim_flags))
    flags_added = sorted(set(sim_flags) - set(orig_flags))
    risk_score_delta = round(sim_score - orig_score, 2)
    level_changed = sim_level != orig_level

    summary = _build_counterfactual_summary(
        dropped_count=len(drop_vendors),
        price_changed_count=price_changed_count,
        orig_score=orig_score,
        orig_level=orig_level,
        sim_score=sim_score,
        sim_level=sim_level,
        flags_removed=flags_removed,
        flags_added=flags_added,
    )

    return {
        "tender_id": tid,
        "original": {
            "risk_score": orig_score,
            "risk_level": orig_level,
            "anomaly_score": orig_anomaly_score,
            "flags_triggered": orig_flags,
            "combined_reason": orig_reason,
        },
        "simulated": {
            "risk_score": sim_score,
            "risk_level": sim_level,
            "anomaly_score": sim_anomaly_score,
            "flags_triggered": sim_flags,
            "combined_reason": sim_reason,
        },
        "delta": {
            "risk_score_delta": risk_score_delta,
            "level_changed": level_changed,
            "flags_removed": flags_removed,
            "flags_added": flags_added,
        },
        "summary": summary,
    }
