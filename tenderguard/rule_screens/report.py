"""Sanity evaluation report and CLI for TenderGuard Module 2 rule screens."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from tenderguard.rule_screens.config import RuleScreenConfig
from tenderguard.rule_screens.screens import (
    SCREEN_NAMES,
    combine_screens,
    cover_bid_clustering,
    price_close_to_estimate,
    repeated_bidder_pairs,
    rotating_winners,
)


def load_dataset_csvs(
    data_dir: str | Path = "data/",
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Load tenders, bids, vendors, and labels CSVs directly from disk."""
    base = Path(data_dir)
    tenders_df = pd.read_csv(base / "tenders.csv")
    bids_df = pd.read_csv(base / "bids.csv")
    vendors_df = pd.read_csv(base / "vendors.csv")
    labels_df = pd.read_csv(base / "labels.csv")
    return tenders_df, bids_df, vendors_df, labels_df


def compute_sanity_report(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    labels_df: pd.DataFrame,
    *,
    config: RuleScreenConfig | dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, pd.DataFrame]]:
    """Run all 4 screens against ground-truth labels and compute recall & clean FPR.

    Returns ``(metrics_df, combined_df, screen_results)``.
    """
    screen_results: dict[str, pd.DataFrame] = {
        "repeated_bidder_pairs": repeated_bidder_pairs(
            tenders_df, bids_df, vendors_df, config=config
        ),
        "rotating_winners": rotating_winners(
            tenders_df, bids_df, vendors_df, config=config
        ),
        "cover_bid_clustering": cover_bid_clustering(
            tenders_df, bids_df, vendors_df, config=config
        ),
        "price_close_to_estimate": price_close_to_estimate(
            tenders_df, bids_df, vendors_df, config=config
        ),
    }
    combined_df = combine_screens(
        tenders_df,
        bids_df,
        vendors_df,
        config=config,
        screen_results=screen_results,
    )

    labels = labels_df[["tender_id", "is_collusive", "pattern_type"]].copy()
    labels["tender_id"] = labels["tender_id"].astype(str)
    patterns = sorted(
        labels.loc[labels["is_collusive"].astype(bool), "pattern_type"]
        .dropna()
        .unique()
        .tolist()
    )

    eval_sources: list[tuple[str, pd.Series]] = []
    for name in SCREEN_NAMES:
        df = screen_results[name].set_index("tender_id")
        eval_sources.append((name, df["flagged"].astype(bool)))

    any_flagged = combined_df.set_index("tender_id")["flags_triggered"].apply(
        lambda flags: len(flags) > 0
    )
    eval_sources.append(("ANY_SCREEN (union)", any_flagged))

    rows: list[dict[str, Any]] = []
    for name, flagged_series in eval_sources:
        merged = labels.copy()
        merged["flagged"] = merged["tender_id"].map(flagged_series).fillna(False).astype(bool)

        row: dict[str, Any] = {"screen": name}
        for pat in patterns:
            sub = merged.loc[merged["pattern_type"] == pat, "flagged"]
            row[f"recall_{pat}"] = float(sub.mean()) if len(sub) else 0.0

        coll_sub = merged.loc[merged["is_collusive"].astype(bool), "flagged"]
        clean_sub = merged.loc[~merged["is_collusive"].astype(bool), "flagged"]
        row["overall_collusive_recall"] = float(coll_sub.mean()) if len(coll_sub) else 0.0
        row["clean_fpr"] = float(clean_sub.mean()) if len(clean_sub) else 0.0
        row["total_flagged"] = int(merged["flagged"].sum())
        rows.append(row)

    metrics_df = pd.DataFrame(rows)
    return metrics_df, combined_df, screen_results


def format_sanity_report_markdown(
    metrics_df: pd.DataFrame,
    labels_df: pd.DataFrame,
) -> str:
    """Format the sanity report metrics DataFrame as a readable Markdown summary."""
    n_total = len(labels_df)
    n_coll = int(labels_df["is_collusive"].astype(bool).sum())
    n_clean = n_total - n_coll

    recall_cols = [c for c in metrics_df.columns if c.startswith("recall_")]
    headers = (
        ["Screen"]
        + [c.replace("recall_", "") + " recall" for c in recall_cols]
        + ["Overall recall", "Clean FPR", "Flagged"]
    )

    lines = [
        "# TenderGuard Module 2 — Rule Screens Sanity Report",
        "",
        f"Evaluated on **{n_total:,}** tenders (**{n_clean:,}** clean, **{n_coll:,}** collusive).",
        "",
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] + ["---:"] * (len(headers) - 1)) + " |",
    ]

    for row in metrics_df.itertuples(index=False):
        vals = [str(row.screen)]
        for col in recall_cols:
            vals.append(f"{getattr(row, col) * 100:.1f}%")
        vals.append(f"{row.overall_collusive_recall * 100:.1f}%")
        vals.append(f"{row.clean_fpr * 100:.1f}%")
        vals.append(f"{int(row.total_flagged)}")
        lines.append("| " + " | ".join(vals) + " |")

    lines.append("")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tenderguard.rule_screens",
        description="Run TenderGuard Module 2 rule-based red-flag screens and print sanity report.",
    )
    parser.add_argument(
        "--data-dir",
        type=str,
        default="data/",
        help="Directory containing tenders.csv, bids.csv, vendors.csv, labels.csv (default: data/).",
    )
    parser.add_argument(
        "--out-report",
        type=str,
        default="reports/rule_screens_sanity_report.md",
        help="Path to save the markdown sanity report (default: reports/rule_screens_sanity_report.md).",
    )
    args = parser.parse_args(argv)

    tenders_df, bids_df, vendors_df, labels_df = load_dataset_csvs(args.data_dir)
    metrics_df, combined_df, _ = compute_sanity_report(
        tenders_df, bids_df, vendors_df, labels_df
    )
    report_md = format_sanity_report_markdown(metrics_df, labels_df)
    print(report_md)

    if args.out_report:
        out_path = Path(args.out_report)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_md, encoding="utf-8")
        print(f"Saved sanity report to '{out_path}'.")

    # Also show top 3 highest-scoring combined rule flags as examples
    top_flagged = combined_df[combined_df["flags_triggered"].apply(len) > 0].sort_values(
        "combined_rule_score", ascending=False
    ).head(3)
    if not top_flagged.empty:
        print("\nTop 3 flagged tenders by combined_rule_score:")
        for r in top_flagged.itertuples(index=False):
            print(f"  {r.tender_id} | score={r.combined_rule_score:.4f} | flags={r.flags_triggered}")
            print(f"    reason: {r.combined_reason}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
