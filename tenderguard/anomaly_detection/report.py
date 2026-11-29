"""Sanity report and CLI comparing Isolation Forest, rules-only, and combined risk."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from tenderguard.anomaly_detection.combiner import RiskScoreConfig, combine_risk_score
from tenderguard.anomaly_detection.isolation_forest import (
    ISOLATION_FOREST_BACKEND,
    log_active_backend,
)
from tenderguard.anomaly_detection.model import AnomalyConfig, score_anomalies
from tenderguard.rule_screens import combine_screens, load_dataset_csvs


def compute_module3_sanity_report(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    labels_df: pd.DataFrame,
    *,
    anomaly_config: AnomalyConfig | dict[str, Any] | None = None,
    risk_config: RiskScoreConfig | dict[str, Any] | None = None,
    verbose: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run Module 2 rules, Module 3 Isolation Forest, and combined risk score.

    Evaluates recall per ``pattern_type``, overall collusive recall, and clean
    FPR in the same tabular format as Module 2's sanity report.

    Returns ``(metrics_df, risk_df, anomaly_df, rule_df)``.
    """
    rule_df = combine_screens(tenders_df, bids_df, vendors_df)
    anomaly_df, _ = score_anomalies(
        tenders_df,
        bids_df,
        vendors_df,
        config=anomaly_config,
        verbose=verbose,
    )
    risk_df = combine_risk_score(rule_df, anomaly_df, config=risk_config)

    labels = labels_df[["tender_id", "is_collusive", "pattern_type"]].copy()
    labels["tender_id"] = labels["tender_id"].astype(str)
    patterns = sorted(
        labels.loc[labels["is_collusive"].astype(bool), "pattern_type"]
        .dropna()
        .unique()
        .tolist()
    )

    rules_flagged = rule_df.set_index("tender_id")["flags_triggered"].apply(
        lambda flags: len(flags) > 0
    )
    iso_flagged = anomaly_df.set_index("tender_id")["is_anomaly"].astype(bool)
    combined_med_high = risk_df.set_index("tender_id")["risk_level"].isin(
        ["Medium", "High"]
    )
    combined_high_only = risk_df.set_index("tender_id")["risk_level"] == "High"
    combined_union = rules_flagged | iso_flagged

    eval_sources: list[tuple[str, pd.Series]] = [
        ("Isolation Forest alone (is_anomaly)", iso_flagged),
        ("Rules-only (Module 2 ANY_SCREEN)", rules_flagged),
        ("Combined (rules OR is_anomaly)", combined_union),
        ("Combined risk_level >= Medium", combined_med_high),
        ("Combined risk_level == High", combined_high_only),
    ]

    rows: list[dict[str, Any]] = []
    for name, flagged_series in eval_sources:
        merged = labels.copy()
        merged["flagged"] = (
            merged["tender_id"].map(flagged_series).fillna(False).astype(bool)
        )

        row: dict[str, Any] = {"detector": name}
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
    return metrics_df, risk_df, anomaly_df, rule_df


def format_module3_sanity_report_markdown(
    metrics_df: pd.DataFrame,
    labels_df: pd.DataFrame,
    *,
    backend: str = ISOLATION_FOREST_BACKEND,
    medium_cutoff: float | None = None,
    high_cutoff: float | None = None,
) -> str:
    """Format Module 3 sanity metrics as a Markdown table matching Module 2's style."""
    n_total = len(labels_df)
    n_coll = int(labels_df["is_collusive"].astype(bool).sum())
    n_clean = n_total - n_coll

    recall_cols = [c for c in metrics_df.columns if c.startswith("recall_")]
    headers = (
        ["Detector"]
        + [c.replace("recall_", "") + " recall" for c in recall_cols]
        + ["Overall recall", "Clean FPR", "Flagged"]
    )

    cutoff_line = ""
    if medium_cutoff is not None and high_cutoff is not None:
        cutoff_line = (
            f"Empirical risk_level cutoffs: **Medium >= {medium_cutoff:.2f}**, "
            f"**High >= {high_cutoff:.2f}**."
        )

    lines = [
        "# TenderGuard Module 3 — Anomaly Detection & Combined Risk Sanity Report",
        "",
        f"Evaluated on **{n_total:,}** tenders (**{n_clean:,}** clean, **{n_coll:,}** collusive).",
        f"Active IsolationForest backend: **`{backend}`**.",
    ]
    if cutoff_line:
        lines.append(cutoff_line)
    lines.extend(
        [
            "",
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] + ["---:"] * (len(headers) - 1)) + " |",
        ]
    )

    for row in metrics_df.itertuples(index=False):
        vals = [str(row.detector)]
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
        prog="python -m tenderguard.anomaly_detection",
        description=(
            "Run TenderGuard Module 3 Isolation Forest anomaly scoring, "
            "combined risk scoring, and print sanity report."
        ),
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
        default="reports/anomaly_detection_sanity_report.md",
        help="Path to save the markdown sanity report.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random state for Isolation Forest (default: 42).",
    )
    args = parser.parse_args(argv)

    log_active_backend(emit_stdout=True)
    tenders_df, bids_df, vendors_df, labels_df = load_dataset_csvs(args.data_dir)
    metrics_df, risk_df, anomaly_df, _ = compute_module3_sanity_report(
        tenders_df,
        bids_df,
        vendors_df,
        labels_df,
        anomaly_config=AnomalyConfig(random_state=args.seed),
        verbose=False,
    )
    report_md = format_module3_sanity_report_markdown(
        metrics_df,
        labels_df,
        backend=ISOLATION_FOREST_BACKEND,
        medium_cutoff=risk_df.attrs.get("medium_cutoff"),
        high_cutoff=risk_df.attrs.get("high_cutoff"),
    )
    print("\n" + report_md)

    if args.out_report:
        out_path = Path(args.out_report)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report_md, encoding="utf-8")
        print(f"Saved sanity report to '{out_path}'.")

    # Show 3 example identical_pricing tenders caught by Isolation Forest
    ident_ids = set(
        labels_df.loc[labels_df["pattern_type"] == "identical_pricing", "tender_id"].astype(str)
    )
    ident_risk = risk_df[risk_df["tender_id"].isin(ident_ids)].sort_values(
        "risk_score", ascending=False
    ).head(3)
    if not ident_risk.empty:
        print("\nTop 3 identical_pricing tenders by combined risk_score:")
        for r in ident_risk.itertuples(index=False):
            print(f"  {r.tender_id} | risk={r.risk_score:.1f} ({r.risk_level})")
            print(f"    reason: {r.combined_reason}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
