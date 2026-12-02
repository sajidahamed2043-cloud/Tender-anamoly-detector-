"""Temporal Ring Replay & Win-Rotation Timeline helpers for TenderGuard.

Provides cumulative quarter-by-quarter co-bidding graph replay using Module 4's
public ``build_cobidding_graph()`` and ``export_graph_json()``, plus chronological
win-rotation sequences for every detected suspicious cluster. Strictly label-free.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from tenderguard.network_graph import build_cobidding_graph, export_graph_json


def _published_date_to_quarters(series: pd.Series) -> pd.Series:
    """Convert a Series of ISO date strings into ``YYYY-Q#`` quarter labels."""
    dt = pd.to_datetime(series, errors="coerce")
    quarters = dt.dt.to_period("Q").astype(str)
    return quarters.where(dt.notna(), "")


def get_available_periods(tenders_df: pd.DataFrame) -> list[str]:
    """Extract sorted unique ``YYYY-Q#`` quarters present in ``tenders_df``."""
    if tenders_df.empty or "published_date" not in tenders_df.columns:
        return []
    q_series = _published_date_to_quarters(tenders_df["published_date"])
    valid = sorted({q for q in q_series.tolist() if q and q != "NaT"})
    return valid


def build_temporal_graph(
    store: Any,
    up_to_period: str | None = None,
    suspicious_only: bool = True,
    min_weight: int | None = None,
) -> dict[str, Any]:
    """Build node-link co-bidding graph JSON up to ``up_to_period`` (inclusive).

    When ``up_to_period`` is ``None`` or empty, returns the standard cached graph
    enriched with ``available_periods`` and ``period_summary``.
    When ``up_to_period`` is provided (e.g. ``"2024-Q2"``), rebuilds the co-bidding
    graph cumulatively through that quarter while preserving full-graph cluster IDs
    and suspicious flags so node colors remain consistent during replay.
    """
    available_periods = get_available_periods(store.tenders_df)
    period_str = (up_to_period or "").strip() or None

    if period_str is None:
        payload = dict(
            store.get_graph_payload(
                suspicious_only=suspicious_only,
                min_weight=min_weight,
            )
        )
        payload["available_periods"] = available_periods
        payload["period_summary"] = {
            "up_to_period": None,
            "tenders_count": int(len(store.tenders_df)),
            "active_nodes": int(len(payload.get("nodes", []))),
            "active_edges": int(len(payload.get("links", []))),
        }
        return payload

    tenders_q = _published_date_to_quarters(store.tenders_df["published_date"])
    keep_mask = (tenders_q != "") & (tenders_q <= period_str)
    filtered_tenders = store.tenders_df.loc[keep_mask]
    keep_tids = set(filtered_tenders["tender_id"].astype(str).tolist())

    filtered_bids = store.bids_df[
        store.bids_df["tender_id"].astype(str).isin(keep_tids)
    ]
    active_bidders = set(filtered_bids["bidder_id"].astype(str).tolist())

    # Build cumulative co-bidding graph via Module 4 public interface
    temporal_g = build_cobidding_graph(filtered_bids, store.vendors_df)

    # Preserve cluster_id and is_suspicious metadata from the full graph
    susp_cluster_ids = {
        cid
        for cid, rec in store._clusters_by_id.items()
        if bool(rec.get("is_suspicious", False))
    }
    for node in temporal_g.nodes():
        nid = str(node)
        cid = int(store.node_to_cluster.get(nid, -1))
        is_susp = cid in susp_cluster_ids
        temporal_g.nodes[node]["cluster_id"] = cid
        temporal_g.nodes[node]["is_suspicious"] = is_susp

    for u, v in temporal_g.edges():
        cu = int(temporal_g.nodes[u].get("cluster_id", -1))
        cv = int(temporal_g.nodes[v].get("cluster_id", -1))
        temporal_g.edges[u, v]["is_suspicious_edge"] = (
            cu == cv and cu in susp_cluster_ids
        )

    if suspicious_only:
        keep_nodes = {
            n
            for n, data in temporal_g.nodes(data=True)
            if bool(data.get("is_suspicious", False)) and str(n) in active_bidders
        }
        sub = temporal_g.subgraph(keep_nodes).copy()
    else:
        keep_nodes = {n for n in temporal_g.nodes() if str(n) in active_bidders}
        sub = temporal_g.subgraph(keep_nodes).copy()

    if min_weight is not None and min_weight > 1:
        drop_edges = [
            (u, v)
            for u, v, d in sub.edges(data=True)
            if int(d.get("weight", 0)) < min_weight
        ]
        sub.remove_edges_from(drop_edges)

    susp_clusters = (
        store.clusters_df[store.clusters_df["is_suspicious"].astype(bool)]
        if suspicious_only
        else store.clusters_df
    )
    payload = export_graph_json(sub, susp_clusters)
    payload["available_periods"] = available_periods
    payload["period_summary"] = {
        "up_to_period": period_str,
        "tenders_count": int(len(filtered_tenders)),
        "active_nodes": int(len(payload.get("nodes", []))),
        "active_edges": int(len(payload.get("links", []))),
    }
    return payload


def get_cluster_rotation_timelines(store: Any) -> dict[str, Any]:
    """Return chronological win-rotation timelines for every suspicious cluster."""
    available_periods = get_available_periods(store.tenders_df)
    if store.clusters_df.empty:
        return {"available_periods": available_periods, "clusters": []}

    # Precompute winning bidder per tender_id
    winner_by_tid: dict[str, str] = {}
    if not store.bids_df.empty:
        sorted_bids = store.bids_df.sort_values(
            ["tender_id", "is_winner", "rank"], ascending=[True, False, True]
        )
        first_per_tid = sorted_bids.drop_duplicates(subset=["tender_id"], keep="first")
        winner_by_tid = dict(
            zip(
                first_per_tid["tender_id"].astype(str),
                first_per_tid["bidder_id"].astype(str),
            )
        )

    # Precompute quarter column on merged_tenders_df
    mdf = store.merged_tenders_df.copy()
    mdf["published_quarter"] = _published_date_to_quarters(mdf["published_date"])
    mdf = mdf.sort_values(["published_date", "tender_id"], ascending=[True, True])

    susp_df = store.clusters_df[
        store.clusters_df["is_suspicious"].astype(bool)
    ].sort_values("cluster_id")

    clusters_out: list[dict[str, Any]] = []
    for crow in susp_df.itertuples(index=False):
        cid = int(crow.cluster_id)
        member_ids = sorted(
            vid for vid, vcid in store.node_to_cluster.items() if int(vcid) == cid
        )
        member_set = set(member_ids)
        wins_by_member: dict[str, int] = {vid: 0 for vid in member_ids}

        events: list[dict[str, Any]] = []
        for trow in mdf.itertuples(index=False):
            tid = str(trow.tender_id)
            bidders = store._tender_bidders.get(tid, set())
            ring_bidders = bidders & member_set
            if len(ring_bidders) < 2:
                continue

            win_vid = winner_by_tid.get(tid, "")
            win_name = store._vendor_meta.get(win_vid, {}).get("name", win_vid)
            if win_vid in wins_by_member:
                wins_by_member[win_vid] += 1

            est_ov = round(float(getattr(trow, "estimated_overcharge", 0.0) or 0.0), 2)
            events.append(
                {
                    "tender_id": tid,
                    "published_date": str(trow.published_date),
                    "quarter": str(trow.published_quarter),
                    "department": str(trow.department),
                    "winner_vendor_id": win_vid,
                    "winner_name": str(win_name),
                    "risk_score": round(float(trow.risk_score), 2),
                    "risk_level": str(trow.risk_level),
                    "estimated_overcharge": est_ov,
                    "ring_bidders_count": int(len(ring_bidders)),
                }
            )

        members_list = [
            {
                "vendor_id": vid,
                "name": str(store._vendor_meta.get(vid, {}).get("name", vid)),
                "total_wins_in_ring": int(wins_by_member.get(vid, 0)),
            }
            for vid in member_ids
        ]
        members_list.sort(key=lambda m: (-m["total_wins_in_ring"], m["vendor_id"]))

        total_overcharge = round(sum(e["estimated_overcharge"] for e in events), 2)
        clusters_out.append(
            {
                "cluster_id": cid,
                "member_count": int(len(member_ids)),
                "members": members_list,
                "total_ring_tenders": int(len(events)),
                "total_estimated_overcharge": total_overcharge,
                "events": events,
            }
        )

    return {
        "available_periods": available_periods,
        "clusters": clusters_out,
    }
