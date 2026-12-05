"""Live "Red-Team" Collusion Sandbox for TenderGuard.

Allows auditors and examiners to construct or load a synthetic test tender
(``TND-SANDBOX``), run it through the real 3-layer detection pipeline
(Modules 2 & 3 + cached Module 4 cluster lookups + Fiscal Impact +
Plain-English Explainer), and inspect the live verdict without ever mutating
``TenderGuardStore``, SQLite reviews, or CSV files. Strictly label-free.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pandas as pd

from tenderguard.anomaly_detection import combine_risk_score, score_anomalies
from tenderguard.api.explainer import build_plain_english_summary
from tenderguard.api.fiscal_impact import estimate_fiscal_impact
from tenderguard.rule_screens import (
    SCREEN_NAMES,
    combine_screens,
    cover_bid_clustering,
    price_close_to_estimate,
    repeated_bidder_pairs,
    rotating_winners,
)

SANDBOX_TENDER_ID = "TND-SANDBOX"


def _pick_default_context(store: Any) -> tuple[str, str, str]:
    """Pick the most common (department, category, district) tuple in the store."""
    tdf = store.tenders_df
    if tdf.empty:
        return ("Public Works Department", "roads", "North District")
    top_group = (
        tdf.groupby(["department", "category", "district"], sort=False)
        .size()
        .sort_values(ascending=False)
        .index[0]
    )
    return (str(top_group[0]), str(top_group[1]), str(top_group[2]))


def _pick_clean_vendors(store: Any, count: int = 4) -> list[str]:
    """Select ``count`` non-suspicious vendors with minimal flagged history."""
    vdir = getattr(store, "_vendor_directory_df", pd.DataFrame())
    if not vdir.empty and "in_suspicious_cluster" in vdir.columns:
        clean = vdir[~vdir["in_suspicious_cluster"].astype(bool)].sort_values(
            ["flagged_tenders_count", "degree", "vendor_id"],
            ascending=[True, True, True],
        )
        vids = clean["vendor_id"].astype(str).tolist()[:count]
        if len(vids) >= count:
            return vids
    return store.vendors_df["vendor_id"].astype(str).tolist()[:count]


def _pick_ring_vendors(store: Any, count: int = 4) -> tuple[list[str], int | None]:
    """Select ``count`` vendors from the top detected suspicious cluster."""
    cdf = store.clusters_df
    if not cdf.empty and "is_suspicious" in cdf.columns:
        susp = cdf[cdf["is_suspicious"].astype(bool)].sort_values(
            ["size", "avg_edge_weight", "cluster_id"],
            ascending=[False, False, True],
        )
        if not susp.empty:
            top_cid = int(susp.iloc[0]["cluster_id"])
            members = sorted(
                vid
                for vid, cid in store.node_to_cluster.items()
                if int(cid) == top_cid
            )
            if len(members) >= 2:
                return members[:count], top_cid
    return store.vendors_df["vendor_id"].astype(str).tolist()[:count], None


def get_sandbox_presets(store: Any) -> dict[str, Any]:
    """Return 4 data-grounded Red-Team presets plus valid store metadata."""
    dept, cat, dist = _pick_default_context(store)
    est_cost = 25_000_000.0
    clean_vids = _pick_clean_vendors(store, count=4)
    ring_vids, ring_cid = _pick_ring_vendors(store, count=4)

    def _make_bids(vids: list[str], multipliers: list[float]) -> list[dict[str, Any]]:
        return [
            {
                "vendor_id": vid,
                "bid_price": round(est_cost * mult, 2),
            }
            for vid, mult in zip(vids, multipliers)
        ]

    presets = [
        {
            "id": "clean_competitive",
            "label": "Clean Competitive Auction",
            "description": (
                "4 unrelated Low-risk vendors submitting healthy, well-staggered "
                "competitive bids below and around the engineer estimate."
            ),
            "department": dept,
            "category": cat,
            "district": dist,
            "estimated_cost": est_cost,
            "bids": _make_bids(clean_vids, [0.86, 0.91, 0.96, 1.03]),
        },
        {
            "id": "cover_bidding",
            "label": "Cover Bidding Scheme",
            "description": (
                "1 winner priced just above the engineer estimate plus 3 decoy "
                "cover bids tightly clustered ~2.5%–3.5% above the winning price."
            ),
            "department": dept,
            "category": cat,
            "district": dist,
            "estimated_cost": est_cost,
            "bids": _make_bids(clean_vids, [1.01, 1.036, 1.041, 1.045]),
        },
        {
            "id": "identical_pricing",
            "label": "Identical / Cloned Bids",
            "description": (
                "4 bidders submitting nearly identical prices (within ~0.05%–0.15%) "
                "near the estimate, triggering Isolation Forest variance collapse."
            ),
            "department": dept,
            "category": cat,
            "district": dist,
            "estimated_cost": est_cost,
            "bids": _make_bids(clean_vids, [0.9990, 0.9995, 1.0001, 1.0006]),
        },
        {
            "id": "ring_takeover",
            "label": "Suspicious Ring Takeover",
            "description": (
                f"Real vendors from detected Suspicious Ring C{ring_cid if ring_cid is not None else 0} "
                "co-bidding near/above the estimate so Rules, ML, and Network layers all light up."
            ),
            "department": dept,
            "category": cat,
            "district": dist,
            "estimated_cost": est_cost,
            "bids": _make_bids(ring_vids, [1.005, 1.028, 1.034, 1.039]),
        },
    ]

    susp_cids = {
        cid
        for cid, rec in store._clusters_by_id.items()
        if bool(rec.get("is_suspicious", False))
    }
    vendor_choices = [
        {
            "vendor_id": vid,
            "name": str(meta.get("name", vid)),
            "cluster_id": int(store.node_to_cluster.get(vid, -1)),
            "is_suspicious": int(store.node_to_cluster.get(vid, -1)) in susp_cids,
        }
        for vid, meta in sorted(store._vendor_meta.items())
    ]

    return {
        "presets": presets,
        "departments": sorted(store.tenders_df["department"].astype(str).unique().tolist()),
        "categories": sorted(store.tenders_df["category"].astype(str).unique().tolist()),
        "districts": sorted(store.tenders_df["district"].astype(str).unique().tolist()),
        "vendors": vendor_choices,
    }


def run_redteam_sandbox(store: Any, payload: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a synthetic test tender against the full 3-layer pipeline (stateless)."""
    department = str(payload.get("department", "")).strip() or "Public Works Department"
    category = str(payload.get("category", "")).strip() or "roads"
    district = str(payload.get("district", "")).strip() or "North District"
    estimated_cost = float(payload.get("estimated_cost", 0.0))
    raw_bids = payload.get("bids") or []

    if estimated_cost <= 0.0:
        raise ValueError("estimated_cost must be strictly greater than 0.")
    if len(raw_bids) < 2:
        raise ValueError("At least 2 bids are required for sandbox detection.")

    cleaned_bids: list[tuple[str, float]] = []
    seen_vendors: set[str] = set()
    for b in raw_bids:
        vid = str(b.get("vendor_id", "")).strip()
        price = float(b.get("bid_price", 0.0))
        if not vid:
            raise ValueError("Each bid must specify a non-empty vendor_id.")
        if price <= 0.0:
            raise ValueError(f"Bid price for '{vid}' must be strictly greater than 0.")
        if vid in seen_vendors:
            raise ValueError(f"Duplicate vendor_id '{vid}' in sandbox bids.")
        seen_vendors.add(vid)
        cleaned_bids.append((vid, price))

    # Deep-copy live DataFrames so TenderGuardStore is NEVER mutated
    sim_tenders = store.tenders_df.copy(deep=True)
    sim_bids = store.bids_df.copy(deep=True)
    sim_vendors = store.vendors_df.copy(deep=True)

    # Choose deterministic published/closing dates at the end of the dataset timeline
    max_dt = pd.to_datetime(sim_tenders["published_date"], errors="coerce").max()
    if pd.isna(max_dt):
        pub_str, close_str = "2025-12-01", "2025-12-31"
    else:
        pub_str = max_dt.strftime("%Y-%m-%d")
        close_str = (max_dt + timedelta(days=30)).strftime("%Y-%m-%d")

    new_tender_row = pd.DataFrame(
        [
            {
                "tender_id": SANDBOX_TENDER_ID,
                "department": department,
                "category": category,
                "estimated_cost": estimated_cost,
                "published_date": pub_str,
                "closing_date": close_str,
                "district": district,
            }
        ]
    )
    sim_tenders = pd.concat([sim_tenders, new_tender_row], ignore_index=True)

    # Sort bids by lowest quoted price -> rank 1 wins
    sorted_bids = sorted(cleaned_bids, key=lambda pair: (pair[1], pair[0]))
    new_bid_rows = pd.DataFrame(
        [
            {
                "tender_id": SANDBOX_TENDER_ID,
                "bidder_id": vid,
                "quoted_price": price,
                "rank": idx + 1,
                "is_winner": idx == 0,
            }
            for idx, (vid, price) in enumerate(sorted_bids)
        ]
    )
    sim_bids = pd.concat([sim_bids, new_bid_rows], ignore_index=True)

    # Ensure any ad-hoc vendor_id exists in sim_vendors
    known_vids = set(sim_vendors["vendor_id"].astype(str).tolist())
    extra_vendors = [
        {
            "vendor_id": vid,
            "name": vid,
            "registration_class": "Class-A",
            "district": district,
            "participation_count": 1,
        }
        for vid, _ in sorted_bids
        if vid not in known_vids
    ]
    if extra_vendors:
        sim_vendors = pd.concat(
            [sim_vendors, pd.DataFrame(extra_vendors)], ignore_index=True
        )

    # Module 2: Run all 4 public rule screens + combine_screens
    screen_results = {
        "repeated_bidder_pairs": repeated_bidder_pairs(
            sim_tenders, sim_bids, sim_vendors
        ),
        "rotating_winners": rotating_winners(sim_tenders, sim_bids, sim_vendors),
        "cover_bid_clustering": cover_bid_clustering(
            sim_tenders, sim_bids, sim_vendors
        ),
        "price_close_to_estimate": price_close_to_estimate(
            sim_tenders, sim_bids, sim_vendors
        ),
    }
    sim_rule_df = combine_screens(
        sim_tenders, sim_bids, sim_vendors, screen_results=screen_results
    )

    # Module 3: Public Isolation Forest + combined risk score
    sim_anomaly_df, _sim_feature_df = score_anomalies(
        sim_tenders, sim_bids, sim_vendors, verbose=False
    )
    sim_risk_df = combine_risk_score(sim_rule_df, sim_anomaly_df)

    # Fiscal Impact (unsupervised Low-risk empirical baseline)
    sim_fiscal_df = estimate_fiscal_impact(sim_tenders, sim_bids, sim_risk_df)

    # Extract TND-SANDBOX rows
    risk_row = sim_risk_df[sim_risk_df["tender_id"] == SANDBOX_TENDER_ID].iloc[0]
    rule_row = sim_rule_df[sim_rule_df["tender_id"] == SANDBOX_TENDER_ID].iloc[0]
    anom_row = sim_anomaly_df[sim_anomaly_df["tender_id"] == SANDBOX_TENDER_ID].iloc[0]
    fisc_row = sim_fiscal_df[sim_fiscal_df["tender_id"] == SANDBOX_TENDER_ID].iloc[0]

    flags_triggered = (
        list(rule_row["flags_triggered"])
        if isinstance(rule_row["flags_triggered"], list)
        else []
    )
    rule_details: list[dict[str, Any]] = []
    for name in SCREEN_NAMES:
        sdf = screen_results[name]
        srow = sdf[sdf["tender_id"] == SANDBOX_TENDER_ID].iloc[0]
        rule_details.append(
            {
                "screen": name,
                "flagged": bool(srow["flagged"]),
                "score": round(float(srow["score"]), 4),
                "reason": str(srow["reason"]),
            }
        )

    # Module 4 cached cluster membership lookup (zero mutation)
    susp_cids = {
        cid
        for cid, rec in store._clusters_by_id.items()
        if bool(rec.get("is_suspicious", False))
    }
    bids_out: list[dict[str, Any]] = []
    cluster_members_map: dict[int, list[str]] = {}
    suspicious_ring_members = 0
    for idx, (vid, price) in enumerate(sorted_bids):
        cid = int(store.node_to_cluster.get(vid, -1))
        is_susp = cid in susp_cids
        if is_susp:
            suspicious_ring_members += 1
        cluster_members_map.setdefault(cid, []).append(vid)
        vname = str(store._vendor_meta.get(vid, {}).get("name", vid))
        bids_out.append(
            {
                "vendor_id": vid,
                "vendor_name": vname,
                "bid_price": round(float(price), 2),
                "rank": idx + 1,
                "is_winner": idx == 0,
                "cluster_id": cid,
                "is_suspicious": is_susp,
            }
        )

    bidder_clusters = [
        {
            "cluster_id": cid,
            "is_suspicious": cid in susp_cids,
            "cluster_size": int(store._clusters_by_id.get(cid, {}).get("size", len(vids))),
            "bidders_in_tender": vids,
        }
        for cid, vids in sorted(
            cluster_members_map.items(),
            key=lambda kv: (kv[0] not in susp_cids, -len(kv[1]), kv[0]),
        )
    ]

    fiscal_impact = {
        "win_price": float(fisc_row["win_price"]),
        "expected_win_price": float(fisc_row["expected_win_price"]),
        "estimated_overcharge": float(fisc_row["estimated_overcharge"]),
        "overcharge_pct": float(fisc_row["overcharge_pct"]),
        "baseline_ratio": float(fisc_row["baseline_ratio"]),
        "baseline_scope": str(fisc_row["baseline_scope"]),
    }

    risk_score = round(float(risk_row["risk_score"]), 2)
    risk_level = str(risk_row["risk_level"])
    rules_score = round(float(rule_row["combined_rule_score"]) * 100.0, 2)
    anomaly_score = round(float(anom_row["anomaly_score"]), 2)
    anomaly_percentile = round(float(anom_row["anomaly_percentile"]), 2)
    is_anomaly = bool(anom_row["is_anomaly"])
    top_anomaly_drivers = str(anom_row["top_anomaly_features"])

    plain_english_summary = build_plain_english_summary(
        {
            "tender": {
                "tender_id": SANDBOX_TENDER_ID,
                "risk_level": risk_level,
                "risk_score": risk_score,
                "flags_triggered": flags_triggered,
            },
            "bids": [
                {
                    "bidder_id": b["vendor_id"],
                    "quoted_price": b["bid_price"],
                    "is_winner": b["is_winner"],
                    "in_suspicious_cluster": b["is_suspicious"],
                }
                for b in bids_out
            ],
            "anomaly": {
                "is_anomaly": is_anomaly,
                "anomaly_percentile": anomaly_percentile,
            },
            "bidder_clusters": bidder_clusters,
            "fiscal_impact": fiscal_impact,
        }
    )

    return {
        "tender_id": SANDBOX_TENDER_ID,
        "department": department,
        "category": category,
        "district": district,
        "estimated_cost": round(estimated_cost, 2),
        "risk_score": risk_score,
        "risk_level": risk_level,
        "rules_score": rules_score,
        "anomaly_score": anomaly_score,
        "anomaly_percentile": anomaly_percentile,
        "flags_triggered": flags_triggered,
        "rule_details": rule_details,
        "top_anomaly_drivers": top_anomaly_drivers,
        "fiscal_impact": fiscal_impact,
        "plain_english_summary": plain_english_summary,
        "layer_verdicts": {
            "rules_triggered": bool(len(flags_triggered) > 0),
            "ml_outlier": is_anomaly,
            "suspicious_ring_members": int(suspicious_ring_members),
        },
        "bids": bids_out,
    }
