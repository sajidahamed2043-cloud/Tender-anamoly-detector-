"""Plain-English Case Story generator for TenderGuard tenders.

Translates technical rule flags, Isolation Forest anomaly scores, co-bidding
cluster membership, and unsupervised fiscal overcharge estimates into 2-3
jargon-free sentences for human auditors. Strictly label-free.
"""

from __future__ import annotations

from typing import Any

RULE_PLAIN_EXPLANATIONS: dict[str, str] = {
    "repeated_bidder_pairs": (
        "The same pair of bidders has appeared together on an unusually high "
        "number of past tenders."
    ),
    "rotating_winners": (
        "Bidders in this group appear to take turns winning contracts rather "
        "than competing independently."
    ),
    "cover_bid_clustering": (
        "Losing bids are tightly bunched just above the winning price, a common "
        "sign of token ('cover') bids."
    ),
    "price_close_to_estimate": (
        "The winning bid landed unusually close to the confidential department "
        "cost estimate."
    ),
}


def build_plain_english_summary(tender_detail: dict[str, Any]) -> dict[str, Any]:
    """Build a jargon-free case story from a tender's observable evidence dict.

    Returns
    -------
    dict[str, Any]
        ``{"headline": str, "why_flagged": list[str], "recommended_action": str}``
    """
    tender = tender_detail.get("tender") or {}
    bids = tender_detail.get("bids") or []
    anomaly = tender_detail.get("anomaly") or {}
    bidder_clusters = tender_detail.get("bidder_clusters") or []
    fiscal = tender_detail.get("fiscal_impact") or {}

    risk_level = str(tender.get("risk_level") or "Low")
    flags = [str(f) for f in (tender.get("flags_triggered") or [])]
    n_bids = len(bids)

    susp_clusters = [c for c in bidder_clusters if bool(c.get("is_suspicious"))]
    primary_cluster = susp_clusters[0] if susp_clusters else None
    primary_cid = (
        int(primary_cluster["cluster_id"]) if primary_cluster is not None else None
    )

    overcharge_amt = float(fiscal.get("estimated_overcharge", 0.0) or 0.0)
    overcharge_pct = float(fiscal.get("overcharge_pct", 0.0) or 0.0)
    is_anomaly = bool(anomaly.get("is_anomaly", False))

    # 1. Build 1-sentence headline
    if risk_level == "Low":
        headline = (
            "Low risk: Bidding pattern and pricing align with normal local competition."
        )
    else:
        subject = (
            f"{n_bids} bids involving Suspicious Ring C{primary_cid}"
            if primary_cid is not None
            else f"{n_bids} bids on this tender"
        )
        if overcharge_amt > 0.0 and overcharge_pct >= 0.5:
            headline = (
                f"{risk_level} risk: {subject} came in {overcharge_pct:.1f}% above "
                f"the local competitive baseline."
            )
        elif flags:
            flag_count = len(flags)
            headline = (
                f"{risk_level} risk: {subject} triggered {flag_count} statistical "
                f"red flag{'s' if flag_count != 1 else ''} warranting auditor review."
            )
        elif is_anomaly:
            headline = (
                f"{risk_level} risk: {subject} showed statistically unusual bid "
                f"spacing compared with peer tenders."
            )
        else:
            headline = (
                f"{risk_level} risk: {subject} showed elevated statistical indicators "
                f"warranting a closer look."
            )

    # 2. Build 1-3 concise, jargon-free bullets explaining why it was flagged
    why_flagged: list[str] = []
    for flag in flags:
        msg = RULE_PLAIN_EXPLANATIONS.get(flag)
        if msg and msg not in why_flagged:
            why_flagged.append(msg)
        if len(why_flagged) >= 3:
            break

    if len(why_flagged) < 3 and primary_cluster is not None:
        in_tender = len(primary_cluster.get("bidders_in_tender") or [])
        c_size = int(primary_cluster.get("cluster_size", in_tender))
        why_flagged.append(
            f"{in_tender} of {c_size} vendors from Suspicious Ring C{primary_cid} "
            f"co-bid on this tender."
        )

    if len(why_flagged) < 3 and is_anomaly:
        pct = float(anomaly.get("anomaly_percentile", 0.0) or 0.0)
        why_flagged.append(
            f"Bid pricing and spacing ranked in the top unusual tier "
            f"({pct:.0f}th percentile) under unsupervised anomaly screening."
        )

    if len(why_flagged) < 3 and overcharge_amt > 0.0 and overcharge_pct >= 0.5:
        why_flagged.append(
            f"The winning bid is ~{overcharge_pct:.1f}% above the local competitive "
            f"baseline (~{overcharge_amt:,.0f} estimated overcharge)."
        )

    if not why_flagged:
        why_flagged.append(
            "No statistical collusion red flags or unusual pricing gaps were detected."
        )

    # 3. Concrete next step for a human auditor
    if risk_level == "High":
        if primary_cid is not None:
            recommended_action = (
                f"Verify vendor ownership links in Cluster C{primary_cid} and "
                f"compare bid documents before awarding."
            )
        else:
            recommended_action = (
                "Audit supporting bid documents, cost breakdowns, and bidder "
                "relationships before awarding."
            )
    elif risk_level == "Medium":
        recommended_action = (
            "Spot-check bid pricing against the engineer estimate and review "
            "bidder co-bidding history."
        )
    else:
        recommended_action = (
            "No immediate escalation needed; proceed with standard procurement review."
        )

    return {
        "headline": headline,
        "why_flagged": why_flagged[:3],
        "recommended_action": recommended_action,
    }
