"""Sanity report and CLI for TenderGuard Module 4 co-bidding network graph."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from tenderguard.network_graph.graph import (
    NetworkGraphConfig,
    build_all_vendor_profiles,
    build_cobidding_graph,
    detect_clusters,
    export_graph_json,
)
from tenderguard.rule_screens import load_dataset_csvs


def compute_network_sanity_report(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    labels_df: pd.DataFrame,
    *,
    config: NetworkGraphConfig | dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, Any]:
    """Evaluate suspicious cluster detection against labels.csv at tender & vendor levels.

    Returns ``(metrics_df, clusters_df, vendor_profiles_df, graph)``.
    """
    G = build_cobidding_graph(bids_df, vendors_df)
    clusters_df, node_to_cluster = detect_clusters(G, config=config)
    profiles_df = build_all_vendor_profiles(G, clusters_df, tenders_df, bids_df)

    suspicious_clusters = set(
        clusters_df.loc[clusters_df["is_suspicious"].astype(bool), "cluster_id"].tolist()
    )
    suspicious_vendors = {
        vid for vid, cid in node_to_cluster.items() if cid in suspicious_clusters
    }

    labels = labels_df[["tender_id", "is_collusive", "pattern_type"]].copy()
    labels["tender_id"] = labels["tender_id"].astype(str)
    patterns = sorted(
        labels.loc[labels["is_collusive"].astype(bool), "pattern_type"]
        .dropna()
        .unique()
        .tolist()
    )

    # 1. Tender-level: flag tender if >= 2 bidders belong to the SAME suspicious cluster
    tender_flagged: dict[str, bool] = {}
    for tid, group in bids_df.groupby("tender_id", sort=False):
        c_counts: dict[int, int] = {}
        for vid in group["bidder_id"].astype(str):
            cid = node_to_cluster.get(vid, -1)
            if cid in suspicious_clusters:
                c_counts[cid] = c_counts.get(cid, 0) + 1
        tender_flagged[str(tid)] = any(cnt >= 2 for cnt in c_counts.values())

    tender_row: dict[str, Any] = {"level": "Tender-level (>=2 bidders in same suspicious cluster)"}
    merged_t = labels.copy()
    merged_t["flagged"] = merged_t["tender_id"].map(tender_flagged).fillna(False).astype(bool)
    for pat in patterns:
        sub = merged_t.loc[merged_t["pattern_type"] == pat, "flagged"]
        tender_row[f"recall_{pat}"] = float(sub.mean()) if len(sub) else 0.0
    tender_row["overall_collusive_recall"] = float(
        merged_t.loc[merged_t["is_collusive"].astype(bool), "flagged"].mean()
    )
    tender_row["clean_fpr"] = float(
        merged_t.loc[~merged_t["is_collusive"].astype(bool), "flagged"].mean()
    )
    tender_row["total_flagged"] = int(merged_t["flagged"].sum())

    # 2. Vendor-level: fraction of ground-truth pattern vendors in a suspicious cluster
    #    vs. clean-only vendors (vendors that NEVER bid in a fixed_ring/bid_rotation tender,
    #    or never bid in ANY collusive tender) swept into a suspicious cluster.
    bids_labeled = bids_df[["tender_id", "bidder_id"]].copy()
    bids_labeled["tender_id"] = bids_labeled["tender_id"].astype(str)
    bids_labeled["bidder_id"] = bids_labeled["bidder_id"].astype(str)
    bids_labeled = bids_labeled.merge(labels, on="tender_id", how="left")

    vendor_row: dict[str, Any] = {"level": "Vendor-level (vendor inside a suspicious cluster)"}
    for pat in patterns:
        # Vendors who appear in >= 2 tenders of this pattern (or >= 1 if sparse)
        pat_counts = (
            bids_labeled.loc[bids_labeled["pattern_type"] == pat, "bidder_id"]
            .value_counts()
        )
        # For ring patterns (fixed_ring, bid_rotation), core ring members appear repeatedly;
        # use >= 3 appearances when available so occasional outsiders don't dilute ring vendor set.
        if pat in ("fixed_ring", "bid_rotation") and (pat_counts >= 3).any():
            pat_vendors = set(pat_counts[pat_counts >= 3].index.tolist())
        else:
            pat_vendors = set(pat_counts.index.tolist())
        vendor_row[f"recall_{pat}"] = (
            float(len(pat_vendors & suspicious_vendors) / len(pat_vendors))
            if pat_vendors
            else 0.0
        )

    # Ring-pattern core vendors vs non-ring (clean-tender) vendors
    ring_counts = (
        bids_labeled.loc[
            bids_labeled["pattern_type"].isin(["fixed_ring", "bid_rotation"]), "bidder_id"
        ].value_counts()
    )
    core_ring_vendors = set(ring_counts[ring_counts >= 3].index.tolist())
    all_vendors = set(vendors_df["vendor_id"].astype(str).tolist())
    non_ring_vendors = all_vendors - core_ring_vendors

    vendor_row["overall_collusive_recall"] = (
        float(len(core_ring_vendors & suspicious_vendors) / len(core_ring_vendors))
        if core_ring_vendors
        else 0.0
    )
    vendor_row["clean_fpr"] = (
        float(len(non_ring_vendors & suspicious_vendors) / len(non_ring_vendors))
        if non_ring_vendors
        else 0.0
    )
    vendor_row["total_flagged"] = len(suspicious_vendors)

    metrics_df = pd.DataFrame([tender_row, vendor_row])
    return metrics_df, clusters_df, profiles_df, G


def format_network_sanity_report_markdown(
    metrics_df: pd.DataFrame,
    clusters_df: pd.DataFrame,
    labels_df: pd.DataFrame,
) -> str:
    """Format Module 4 network graph sanity report as Markdown."""
    n_total = len(labels_df)
    n_coll = int(labels_df["is_collusive"].astype(bool).sum())
    n_clean = n_total - n_coll
    n_clusters = len(clusters_df)
    n_susp = int(clusters_df["is_suspicious"].astype(bool).sum()) if n_clusters else 0
    w_cut = clusters_df.attrs.get("weight_cutoff")
    d_cut = clusters_df.attrs.get("density_cutoff")

    recall_cols = [c for c in metrics_df.columns if c.startswith("recall_")]
    headers = (
        ["Evaluation Level"]
        + [c.replace("recall_", "") + " recall" for c in recall_cols]
        + ["Overall recall", "Clean FPR", "Flagged"]
    )

    lines = [
        "# TenderGuard Module 4 — Co-Bidding Network Graph Sanity Report",
        "",
        f"Evaluated on **{n_total:,}** tenders (**{n_clean:,}** clean, **{n_coll:,}** collusive).",
        f"Detected **{n_clusters}** total communities, **{n_susp}** flagged as suspicious "
        f"(data-driven cutoffs: avg edge weight >= **{w_cut}**, internal density >= **{d_cut}**).",
        "",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] + ["---:"] * (len(headers) - 1)) + " |",
    ]

    for row in metrics_df.itertuples(index=False):
        vals = [str(row.level)]
        for col in recall_cols:
            vals.append(f"{getattr(row, col) * 100:.1f}%")
        vals.append(f"{row.overall_collusive_recall * 100:.1f}%")
        vals.append(f"{row.clean_fpr * 100:.1f}%")
        vals.append(f"{int(row.total_flagged)}")
        lines.append("| " + " | ".join(vals) + " |")

    if n_susp > 0:
        lines.extend(["", "## Flagged Suspicious Clusters", ""])
        lines.append("| Cluster ID | Size | Internal Density | Avg Edge Weight | Ext. Weight Ratio | Members |")
        lines.append("| ---: | ---: | ---: | ---: | ---: | --- |")
        for c in clusters_df.loc[clusters_df["is_suspicious"]].itertuples(index=False):
            lines.append(
                f"| {c.cluster_id} | {c.size} | {c.internal_density:.2f} | "
                f"{c.avg_edge_weight:.1f} | {c.external_weight_ratio * 100:.1f}% | "
                f"`{', '.join(c.members)}` |"
            )

    lines.append("")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tenderguard.network_graph",
        description="Build TenderGuard Module 4 co-bidding network, detect rings, export JSON, and print sanity report.",
    )
    parser.add_argument("--data-dir", type=str, default="data/")
    parser.add_argument(
        "--out-json",
        type=str,
        default="data/cobidding_graph.json",
        help="Path to export node-link JSON for dashboard (default: data/cobidding_graph.json).",
    )
    parser.add_argument(
        "--out-report",
        type=str,
        default="reports/network_graph_sanity_report.md",
        help="Path to save markdown sanity report.",
    )
    args = parser.parse_args(argv)

    tenders_df, bids_df, vendors_df, labels_df = load_dataset_csvs(args.data_dir)
    metrics_df, clusters_df, profiles_df, G = compute_network_sanity_report(
        tenders_df, bids_df, vendors_df, labels_df
    )
    export_graph_json(G, clusters_df, out_path=args.out_json)

    report_md = format_network_sanity_report_markdown(metrics_df, clusters_df, labels_df)
    print(report_md)

    if args.out_report:
        out_path = Path(args.out_report)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_md, encoding="utf-8")
        print(f"Saved sanity report to '{out_path}'.")
    print(f"Exported node-link graph JSON to '{args.out_json}' ({G.number_of_nodes()} nodes, {G.number_of_edges()} edges).")

    susp_profiles = profiles_df.loc[profiles_df["in_suspicious_cluster"]].head(3)
    if not susp_profiles.empty:
        print("\nSample suspicious-cluster vendor risk profiles:")
        print(susp_profiles.to_string(index=False))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
