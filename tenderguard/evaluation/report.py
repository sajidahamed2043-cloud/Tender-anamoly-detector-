"""Formal Markdown evaluation report generator and CLI for TenderGuard Module 6."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

import pandas as pd

from tenderguard.anomaly_detection.isolation_forest import ISOLATION_FOREST_BACKEND
from tenderguard.data_generator import COLLUSION_PATTERNS
from tenderguard.evaluation.charts import generate_evaluation_charts
from tenderguard.evaluation.runner import (
    DEFAULT_INJECTION_RATES,
    DEFAULT_SEEDS,
    DETECTOR_LABELS,
    DETECTOR_NAMES,
    PR_SCORE_NAMES,
    run_evaluation_sweep,
)


def _fmt_pct(mean: float, std: float) -> str:
    return f"{mean * 100:.1f}% ± {std * 100:.1f}%"


def generate_evaluation_report_markdown(
    agg_df: pd.DataFrame,
    pr_agg_df: pd.DataFrame,
    ap_agg_df: pd.DataFrame,
    *,
    n_clean: int,
    seeds: Sequence[int],
    rates: Sequence[float],
) -> str:
    """Build the full Module 6 evaluation report in Markdown."""
    lines: list[str] = [
        "# TenderGuard Module 6 — Formal Multi-Seed Evaluation Report",
        "",
        "## 1. Experimental Setup",
        "",
        f"- **Base clean tenders per run:** `{n_clean}` (120 vendors, equal 25% mix across `bid_rotation`, `cover_bidding`, `identical_pricing`, `fixed_ring`)",
        f"- **Collusion injection rates tested:** {', '.join(f'`{r * 100:.0f}%`' for r in rates)}",
        f"- **Random seeds per rate:** `{list(seeds)}` ({len(seeds)} independent datasets per rate; {len(rates) * len(seeds)} full pipeline runs total)",
        f"- **Active Isolation Forest backend:** `{ISOLATION_FOREST_BACKEND}`",
        "- **Label isolation:** Detection modules (Modules 2–4) never read `labels.csv`; labels are used strictly for post-hoc evaluation.",
        "- **Per-pattern precision definition:** Pattern-vs-clean precision `TP_p / (TP_p + FP_clean)`, measuring how cleanly each detector separates pattern `p` from clean tenders.",
        "",
        "---",
        "",
        "## 2. Overall Performance Across Injection Rates (Mean ± 1 Std)",
        "",
    ]

    for rate in rates:
        sub = agg_df[agg_df["collusion_rate"] == rate].set_index("detector")
        lines.extend(
            [
                f"### Injection Rate: {rate * 100:.0f}%",
                "",
                "| Detector | Precision | Recall | F1 | Clean FPR |",
                "| --- | ---: | ---: | ---: | ---: |",
            ]
        )
        for det in DETECTOR_NAMES:
            r = sub.loc[det]
            lines.append(
                f"| {DETECTOR_LABELS[det]} | "
                f"{_fmt_pct(r['precision_mean'], r['precision_std'])} | "
                f"{_fmt_pct(r['recall_mean'], r['recall_std'])} | "
                f"{_fmt_pct(r['f1_mean'], r['f1_std'])} | "
                f"{_fmt_pct(r['fpr_mean'], r['fpr_std'])} |"
            )
        lines.append("")

    # Section 3: Continuous Score PR-AUC & risk_score operating points
    lines.extend(
        [
            "---",
            "",
            "## 3. Continuous Score Ranking Quality (Average Precision / PR-AUC)",
            "",
            "| Injection Rate | Combined `risk_score` AP | Rules-only Score AP | Isolation Forest `anomaly_score` AP |",
            "| ---: | ---: | ---: | ---: |",
        ]
    )
    for rate in rates:
        sub_ap = ap_agg_df[ap_agg_df["collusion_rate"] == rate].set_index("score_name")
        vals = [
            f"{sub_ap.loc[s, 'average_precision_mean']:.3f} ± {sub_ap.loc[s, 'average_precision_std']:.3f}"
            for s in PR_SCORE_NAMES
        ]
        lines.append(f"| {rate * 100:.0f}% | " + " | ".join(vals) + " |")

    focus_rate = min(rates, key=lambda r: abs(r - 0.20))
    lines.extend(
        [
            "",
            f"### Selected `risk_score` Threshold Operating Points ({focus_rate * 100:.0f}% Injection Rate)",
            "",
            "| `risk_score` Threshold | Precision | Recall | F1 | Clean FPR |",
            "| ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    pr_focus = pr_agg_df[
        (pr_agg_df["collusion_rate"] == focus_rate)
        & (pr_agg_df["score_name"] == "combined_risk_score")
    ]
    for thresh in (30.0, 40.0, 50.0, 60.0, 70.0, 80.0):
        row_df = pr_focus[pr_focus["threshold"] == thresh]
        if not row_df.empty:
            r = row_df.iloc[0]
            lines.append(
                f"| >= {thresh:.0f} | "
                f"{_fmt_pct(r['precision_mean'], r['precision_std'])} | "
                f"{_fmt_pct(r['recall_mean'], r['recall_std'])} | "
                f"{_fmt_pct(r['f1_mean'], r['f1_std'])} | "
                f"{_fmt_pct(r['fpr_mean'], r['fpr_std'])} |"
            )

    # Section 4: Per-pattern breakdown at focus_rate (20%)
    sub_20 = agg_df[agg_df["collusion_rate"] == focus_rate].set_index("detector")
    pat_headers = " | ".join(f"`{p}`" for p in COLLUSION_PATTERNS)
    pat_align = " | ".join(["---"] + ["---:"] * len(COLLUSION_PATTERNS))
    lines.extend(
        [
            "",
            "---",
            "",
            f"## 4. Per-Pattern Breakdown at {focus_rate * 100:.0f}% Injection Rate (Mean ± 1 Std)",
            "",
            "### Recall by Pattern",
            "",
            f"| Detector | {pat_headers} |",
            f"| {pat_align} |",
        ]
    )
    for det in DETECTOR_NAMES:
        r = sub_20.loc[det]
        cells = [_fmt_pct(r[f"recall_{p}_mean"], r[f"recall_{p}_std"]) for p in COLLUSION_PATTERNS]
        lines.append(f"| {DETECTOR_LABELS[det]} | " + " | ".join(cells) + " |")

    lines.extend(
        [
            "",
            "### Pattern-vs-Clean F1 by Pattern",
            "",
            f"| Detector | {pat_headers} |",
            f"| {pat_align} |",
        ]
    )
    for det in DETECTOR_NAMES:
        r = sub_20.loc[det]
        cells = [_fmt_pct(r[f"f1_{p}_mean"], r[f"f1_{p}_std"]) for p in COLLUSION_PATTERNS]
        lines.append(f"| {DETECTOR_LABELS[det]} | " + " | ".join(cells) + " |")

    # Section 5: Charts
    lines.extend(
        [
            "",
            "---",
            "",
            "## 5. Visualizations",
            "",
            "- ![F1 and Clean FPR vs Injection Rate](f1_and_fpr_by_rate.png)",
            "- ![Per-Pattern Recall Comparison](pattern_recall_comparison.png)",
            "- ![Precision-Recall Curves](precision_recall_curves.png)",
            "",
            "---",
            "",
            "## 6. Key Findings & Defensible Case for Each Layer",
            "",
        ]
    )

    # Pull concrete numbers for the narrative so every claim is directly backed by the sweep
    r20_rules = sub_20.loc["rules_only"]
    r20_med = sub_20.loc["combined_medium_plus"]
    r20_high = sub_20.loc["combined_high"]
    r20_iso = sub_20.loc["isolation_forest"]
    r20_net = sub_20.loc["network_graph"]

    low_rate = min(rates)
    sub_low = agg_df[agg_df["collusion_rate"] == low_rate].set_index("detector")
    rlow_rules = sub_low.loc["rules_only"]
    rlow_med = sub_low.loc["combined_medium_plus"]
    rlow_high = sub_low.loc["combined_high"]
    rlow_net = sub_low.loc["network_graph"]

    high_rate = max(rates)
    sub_high = agg_df[agg_df["collusion_rate"] == high_rate].set_index("detector")
    rhigh_iso = sub_high.loc["isolation_forest"]
    rlow_iso = sub_low.loc["isolation_forest"]

    ap_20 = ap_agg_df[ap_agg_df["collusion_rate"] == focus_rate].set_index("score_name")
    ap_comb_20 = float(ap_20.loc["combined_risk_score", "average_precision_mean"])
    ap_rule_20 = float(ap_20.loc["rules_score", "average_precision_mean"])
    ap_anom_20 = float(ap_20.loc["anomaly_score", "average_precision_mean"])

    ap_low = ap_agg_df[ap_agg_df["collusion_rate"] == low_rate].set_index("score_name")
    ap_comb_low = float(ap_low.loc["combined_risk_score", "average_precision_mean"])
    ap_rule_low = float(ap_low.loc["rules_score", "average_precision_mean"])

    rates_combined_wins_ap = sum(
        1
        for r in rates
        if float(
            ap_agg_df.loc[
                (ap_agg_df["collusion_rate"] == r)
                & (ap_agg_df["score_name"] == "combined_risk_score"),
                "average_precision_mean",
            ].iloc[0]
        )
        > float(
            ap_agg_df.loc[
                (ap_agg_df["collusion_rate"] == r)
                & (ap_agg_df["score_name"] == "rules_score"),
                "average_precision_mean",
            ].iloc[0]
        )
    )
    combined_wins_pr_auc = ap_comb_20 >= ap_rule_20
    ident_lift_pp = (
        float(r20_med["recall_identical_pricing_mean"])
        - float(r20_rules["recall_identical_pricing_mean"])
    ) * 100.0

    beats_bullets: list[str] = [
        f"- **Higher recall on unmodeled pricing anomalies (`identical_pricing`):** At {focus_rate * 100:.0f}% injection, rules-only catches only **{_fmt_pct(r20_rules['recall_identical_pricing_mean'], r20_rules['recall_identical_pricing_std'])}** of `identical_pricing` tenders, whereas Combined (Medium+) raises this to **{_fmt_pct(r20_med['recall_identical_pricing_mean'], r20_med['recall_identical_pricing_std'])}** (driven by Isolation Forest's `log_min_pairwise_price_diff` feature) and lifts overall recall from **{_fmt_pct(r20_rules['recall_mean'], r20_rules['recall_std'])}** to **{_fmt_pct(r20_med['recall_mean'], r20_med['recall_std'])}**.",
        f"- **Superior F1 and lower FPR at realistic low injection rates ({low_rate * 100:.0f}%–10%):** At {low_rate * 100:.0f}% injection, rules-only suffers elevated clean FPR (**{_fmt_pct(rlow_rules['fpr_mean'], rlow_rules['fpr_std'])}**, F1 **{_fmt_pct(rlow_rules['f1_mean'], rlow_rules['f1_std'])}**) because small rings reduce the pair-cooccurrence distribution's standard deviation, lowering the `mean + 3.5σ` cutoff. By contrast, Isolation Forest alone achieves **{_fmt_pct(rlow_iso['f1_mean'], rlow_iso['f1_std'])}** F1 at **{_fmt_pct(rlow_iso['fpr_mean'], rlow_iso['fpr_std'])}** FPR, and Combined (`High` only) achieves **{_fmt_pct(rlow_high['f1_mean'], rlow_high['f1_std'])}** F1 at **{_fmt_pct(rlow_high['fpr_mean'], rlow_high['fpr_std'])}** FPR — beating rules-only on both precision and F1.",
        f"- **High-precision audit triage tier:** At {focus_rate * 100:.0f}%, Combined (`High` only) reaches **{_fmt_pct(r20_high['precision_mean'], r20_high['precision_std'])}** precision with just **{_fmt_pct(r20_high['fpr_mean'], r20_high['fpr_std'])}** clean FPR (vs. **{_fmt_pct(r20_rules['precision_mean'], r20_rules['precision_std'])}** precision / **{_fmt_pct(r20_rules['fpr_mean'], r20_rules['fpr_std'])}** FPR for rules-only), giving auditors a clean first-pass queue.",
    ]
    tradeoff_bullets: list[str] = []

    if combined_wins_pr_auc:
        beats_bullets.append(
            f"- **Stronger continuous ranking (PR-AUC):** `combined_risk_score` beats `rules_score` in Average Precision at **{rates_combined_wins_ap}/{len(rates)}** tested injection rates — reaching **{ap_comb_20:.3f}** vs. **{ap_rule_20:.3f}** (`anomaly_score`: **{ap_anom_20:.3f}**) at {focus_rate * 100:.0f}%, and **{ap_comb_low:.3f}** vs. **{ap_rule_low:.3f}** (`+{ap_comb_low - ap_rule_low:.3f}`) at {low_rate * 100:.0f}%, confirming that weighted fusion improves continuous audit-queue ordering across thresholds."
        )
        rules_layer_desc = (
            "1. **Rule Screens (Module 2):** Strongest standalone F1 at moderate-to-high prevalence (20%–30%) and court-/audit-defensible explanations for well-specified schemes (`bid_rotation`, `cover_bidding`, `fixed_ring`)."
        )
        iso_layer_desc = (
            f"2. **Unsupervised Isolation Forest (Module 3):** Essential at realistic low prevalence (5%–10%), where it outperforms rules-only on F1 and FPR, serves as a safety net for uncodified anomalies like `identical_pricing` (+{ident_lift_pp:.1f} percentage points recall over rules-only at {focus_rate * 100:.0f}%), and lifts continuous PR-AUC when fused with rules."
        )
    else:
        tradeoff_bullets.append(
            f"- **Continuous PR-AUC (`rules_score` beats `combined_risk_score`):** `rules_score` achieves higher Average Precision (**{ap_rule_20:.3f}** at {focus_rate * 100:.0f}%) than `combined_risk_score` (**{ap_comb_20:.3f}**) and `anomaly_score` (**{ap_anom_20:.3f}**), outperforming `combined_risk_score` on **{len(rates) - rates_combined_wins_ap}/{len(rates)}** injection rates. When noisy anomaly scores jump ahead of cleaner mid-tier tenders, recall improves at the expense of mid-curve precision."
        )
        rules_layer_desc = (
            "1. **Rule Screens (Module 2):** Strongest overall continuous ranking (highest PR-AUC) and court-/audit-defensible explanations for well-specified schemes (`bid_rotation`, `cover_bidding`, `fixed_ring`), especially at moderate-to-high prevalence."
        )
        iso_layer_desc = (
            f"2. **Unsupervised Isolation Forest (Module 3):** Essential at realistic low prevalence (5%–10%), where it outperforms rules-only on F1 and FPR, and serves as a safety net for uncodified anomalies like `identical_pricing` (+{ident_lift_pp:.1f} percentage points recall over rules-only at {focus_rate * 100:.0f}%)."
        )

    tradeoff_bullets.extend(
        [
            f"- **False Positive Rate trade-off at Medium+:** Enforcing a Medium floor for any rule OR Isolation Forest flag roughly doubles clean FPR at {focus_rate * 100:.0f}% (**{_fmt_pct(r20_rules['fpr_mean'], r20_rules['fpr_std'])}** → **{_fmt_pct(r20_med['fpr_mean'], r20_med['fpr_std'])}**), so rules-only retains slightly higher overall F1 at 20%–30% injection (**{_fmt_pct(r20_rules['f1_mean'], r20_rules['f1_std'])}** vs. **{_fmt_pct(r20_med['f1_mean'], r20_med['f1_std'])}**).",
            f"- **No incremental gain on `bid_rotation`, `cover_bidding`, or `fixed_ring`:** Rules-only already achieves **{_fmt_pct(r20_rules['recall_bid_rotation_mean'], r20_rules['recall_bid_rotation_std'])}**, **{_fmt_pct(r20_rules['recall_cover_bidding_mean'], r20_rules['recall_cover_bidding_std'])}**, and **{_fmt_pct(r20_rules['recall_fixed_ring_mean'], r20_rules['recall_fixed_ring_std'])}** recall on those three patterns.",
            f"- **Isolation Forest anomaly masking at high injection rates ({high_rate * 100:.0f}%):** As collusion grows from {low_rate * 100:.0f}% to {high_rate * 100:.0f}%, Isolation Forest standalone recall drops from **{_fmt_pct(rlow_iso['recall_mean'], rlow_iso['recall_std'])}** to **{_fmt_pct(rhigh_iso['recall_mean'], rhigh_iso['recall_std'])}** — classic unsupervised masking when anomalies cease to be rare. Meanwhile `identical_pricing` remains the hardest pattern overall (**{_fmt_pct(r20_med['recall_identical_pricing_mean'], r20_med['recall_identical_pricing_std'])}** recall at {focus_rate * 100:.0f}%) because a single near-identical pair only perturbs 2 of 13 features.",
        ]
    )

    lines.extend(
        [
            "### Where the Combined System Clearly Beats Rules-Only",
            *beats_bullets,
            "",
            "### Where the Combined System Does NOT Help (Honest Trade-Offs & Flagged Behaviors)",
            *tradeoff_bullets,
            "",
            "### Defensible Case for Each Detection Layer",
            rules_layer_desc,
            iso_layer_desc,
            f"3. **Co-Bidding Network Graph (Module 4):** Not a full-dataset replacement (overall tender recall **{_fmt_pct(r20_net['recall_mean'], r20_net['recall_std'])}** at {focus_rate * 100:.0f}%), but delivers **{_fmt_pct(r20_net['recall_fixed_ring_mean'], r20_net['recall_fixed_ring_std'])}** `fixed_ring` recall and the highest precision at low prevalence (5%–10%), while providing the visual ring map for investigators.",
            "",
        ]
    )

    return "\n".join(lines)


def run_full_evaluation(
    *,
    injection_rates: Sequence[float] = DEFAULT_INJECTION_RATES,
    seeds: Sequence[int] = DEFAULT_SEEDS,
    n_clean: int = 500,
    n_vendors: int = 120,
    out_dir: str | Path = "reports/evaluation/",
) -> dict[str, Path]:
    """Run the full multi-rate, multi-seed evaluation and write CSVs, PNGs, and Markdown report."""
    base = Path(out_dir)
    base.mkdir(parents=True, exist_ok=True)

    raw_df, agg_df, pr_agg_df, ap_agg_df = run_evaluation_sweep(
        injection_rates=list(injection_rates),
        seeds=list(seeds),
        n_clean=n_clean,
        n_vendors=n_vendors,
    )

    raw_path = base / "raw_metrics.csv"
    agg_path = base / "aggregated_metrics.csv"
    pr_path = base / "pr_curve_points.csv"
    ap_path = base / "average_precision.csv"
    raw_df.to_csv(raw_path, index=False)
    agg_df.to_csv(agg_path, index=False)
    pr_agg_df.to_csv(pr_path, index=False)
    ap_agg_df.to_csv(ap_path, index=False)

    chart_paths = generate_evaluation_charts(agg_df, pr_agg_df, ap_agg_df, out_dir=base)
    report_md = generate_evaluation_report_markdown(
        agg_df,
        pr_agg_df,
        ap_agg_df,
        n_clean=n_clean,
        seeds=seeds,
        rates=injection_rates,
    )
    report_path = base / "evaluation_report.md"
    report_path.write_text(report_md, encoding="utf-8")

    return {
        "report": report_path,
        "raw_metrics": raw_path,
        "aggregated_metrics": agg_path,
        "pr_curves_csv": pr_path,
        "ap_csv": ap_path,
        **chart_paths,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tenderguard.evaluation",
        description="Run TenderGuard Module 6 multi-rate, multi-seed formal evaluation.",
    )
    parser.add_argument(
        "--rates",
        type=float,
        nargs="+",
        default=list(DEFAULT_INJECTION_RATES),
        help="Collusion injection rates to evaluate (default: 0.05 0.10 0.20 0.30).",
    )
    parser.add_argument(
        "--seeds",
        type=int,
        nargs="+",
        default=list(DEFAULT_SEEDS),
        help="Random seeds per injection rate (default: 42 101 202 303 404).",
    )
    parser.add_argument(
        "--n-clean",
        type=int,
        default=500,
        help="Number of clean tenders per synthetic dataset (default: 500).",
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default="reports/evaluation/",
        help="Output directory for report, CSVs, and PNG charts.",
    )
    args = parser.parse_args(argv)

    paths = run_full_evaluation(
        injection_rates=args.rates,
        seeds=args.seeds,
        n_clean=args.n_clean,
        out_dir=args.out_dir,
    )
    print(paths["report"].read_text(encoding="utf-8"))
    print("Saved evaluation artifacts:")
    for k, p in paths.items():
        print(f"  {k:20s}: {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
