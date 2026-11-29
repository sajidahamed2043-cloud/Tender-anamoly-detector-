"""Matplotlib visualization generators for TenderGuard Module 6 evaluation."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from tenderguard.data_generator import COLLUSION_PATTERNS
from tenderguard.evaluation.runner import DETECTOR_LABELS, DETECTOR_NAMES, PR_SCORE_NAMES

DETECTOR_COLORS: dict[str, str] = {
    "rules_only": "#2563eb",
    "isolation_forest": "#d97706",
    "combined_medium_plus": "#dc2626",
    "combined_high": "#7c3aed",
    "network_graph": "#059669",
}

SCORE_LABELS: dict[str, str] = {
    "combined_risk_score": "Combined risk_score",
    "rules_score": "Rules-only score",
    "anomaly_score": "Isolation Forest anomaly_score",
}

SCORE_COLORS: dict[str, str] = {
    "combined_risk_score": "#dc2626",
    "rules_score": "#2563eb",
    "anomaly_score": "#d97706",
}


def plot_f1_and_fpr_by_rate(agg_df: pd.DataFrame, out_path: Path) -> Path:
    """Line charts with +/-1 std error bars for Overall F1 and Clean FPR across rates."""
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.5, 4.8))
    rates = sorted(agg_df["collusion_rate"].unique().tolist())
    x_pct = [r * 100.0 for r in rates]

    for det in DETECTOR_NAMES:
        sub = agg_df[agg_df["detector"] == det].sort_values("collusion_rate")
        color = DETECTOR_COLORS[det]
        label = DETECTOR_LABELS[det]

        ax1.errorbar(
            x_pct,
            sub["f1_mean"] * 100.0,
            yerr=sub["f1_std"] * 100.0,
            marker="o",
            capsize=3,
            linewidth=2,
            color=color,
            label=label,
        )
        ax2.errorbar(
            x_pct,
            sub["fpr_mean"] * 100.0,
            yerr=sub["fpr_std"] * 100.0,
            marker="s",
            capsize=3,
            linewidth=2,
            color=color,
            label=label,
        )

    ax1.set_title("Overall F1 Score vs. Collusion Injection Rate")
    ax1.set_xlabel("Collusion Injection Rate (%)")
    ax1.set_ylabel("F1 Score (%)")
    ax1.set_xticks(x_pct)
    ax1.set_ylim(0, 105)
    ax1.grid(True, linestyle="--", alpha=0.4)
    ax1.legend(loc="lower right", fontsize=8.5)

    ax2.set_title("Clean Tender False Positive Rate vs. Injection Rate")
    ax2.set_xlabel("Collusion Injection Rate (%)")
    ax2.set_ylabel("False Positive Rate (%)")
    ax2.set_xticks(x_pct)
    ax2.set_ylim(0, max(20.0, float(agg_df["fpr_mean"].max() * 100.0) + 5.0))
    ax2.grid(True, linestyle="--", alpha=0.4)
    ax2.legend(loc="upper right", fontsize=8.5)

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def plot_pattern_recall_comparison(
    agg_df: pd.DataFrame,
    out_path: Path,
    *,
    focus_rate: float = 0.20,
) -> Path:
    """Grouped bar chart of per-pattern recall (+/-1 std) across all 5 detectors."""
    available_rates = sorted(agg_df["collusion_rate"].unique().tolist())
    rate = min(available_rates, key=lambda r: abs(r - focus_rate))
    sub = agg_df[agg_df["collusion_rate"] == rate].set_index("detector")

    fig, ax = plt.subplots(figsize=(11, 5.2))
    n_det = len(DETECTOR_NAMES)
    x = np.arange(len(COLLUSION_PATTERNS))
    width = 0.16

    for idx, det in enumerate(DETECTOR_NAMES):
        means = [float(sub.loc[det, f"recall_{p}_mean"]) * 100.0 for p in COLLUSION_PATTERNS]
        stds = [float(sub.loc[det, f"recall_{p}_std"]) * 100.0 for p in COLLUSION_PATTERNS]
        offset = (idx - (n_det - 1) / 2.0) * width
        ax.bar(
            x + offset,
            means,
            width,
            yerr=stds,
            capsize=2.5,
            label=DETECTOR_LABELS[det],
            color=DETECTOR_COLORS[det],
            alpha=0.9,
        )

    ax.set_title(
        f"Per-Pattern Recall Comparison at {rate * 100:.0f}% Collusion Rate (Mean ± 1 Std across Seeds)"
    )
    ax.set_xticks(x)
    ax.set_xticklabels(list(COLLUSION_PATTERNS), fontsize=10)
    ax.set_ylabel("Recall (%)")
    ax.set_ylim(0, 112)
    ax.grid(True, axis="y", linestyle="--", alpha=0.4)
    ax.legend(loc="upper right", fontsize=8.5)

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def plot_precision_recall_curves(
    pr_agg_df: pd.DataFrame,
    ap_agg_df: pd.DataFrame,
    out_path: Path,
) -> Path:
    """Multi-panel Precision-Recall curves comparing continuous risk_score vs baselines."""
    rates = sorted(pr_agg_df["collusion_rate"].unique().tolist())
    n_panels = len(rates)
    cols = 2 if n_panels > 1 else 1
    rows = (n_panels + cols - 1) // cols

    fig, axes = plt.subplots(rows, cols, figsize=(6.0 * cols, 4.4 * rows), squeeze=False)

    for idx, rate in enumerate(rates):
        ax = axes[idx // cols][idx % cols]
        sub_pr = pr_agg_df[pr_agg_df["collusion_rate"] == rate]
        sub_ap = ap_agg_df[ap_agg_df["collusion_rate"] == rate].set_index("score_name")

        for sname in PR_SCORE_NAMES:
            curve = sub_pr[sub_pr["score_name"] == sname].sort_values(
                "threshold", ascending=False
            )
            ap_m = float(sub_ap.loc[sname, "average_precision_mean"])
            ap_s = float(sub_ap.loc[sname, "average_precision_std"])
            ax.plot(
                curve["recall_mean"] * 100.0,
                curve["precision_mean"] * 100.0,
                linewidth=2,
                color=SCORE_COLORS[sname],
                label=f"{SCORE_LABELS[sname]} (AP={ap_m:.3f}±{ap_s:.3f})",
            )

        ax.set_title(f"Precision-Recall Curve ({rate * 100:.0f}% Injection Rate)")
        ax.set_xlabel("Recall (%)")
        ax.set_ylabel("Precision (%)")
        ax.set_xlim(0, 102)
        ax.set_ylim(0, 105)
        ax.grid(True, linestyle="--", alpha=0.4)
        ax.legend(loc="lower left", fontsize=8)

    # Hide unused subplots if any
    for idx in range(n_panels, rows * cols):
        axes[idx // cols][idx % cols].axis("off")

    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    return out_path


def generate_evaluation_charts(
    agg_df: pd.DataFrame,
    pr_agg_df: pd.DataFrame,
    ap_agg_df: pd.DataFrame,
    out_dir: str | Path = "reports/evaluation/",
) -> dict[str, Path]:
    """Generate and save all Module 6 evaluation charts as PNGs."""
    base = Path(out_dir)
    base.mkdir(parents=True, exist_ok=True)
    return {
        "f1_and_fpr": plot_f1_and_fpr_by_rate(agg_df, base / "f1_and_fpr_by_rate.png"),
        "pattern_recall": plot_pattern_recall_comparison(
            agg_df, base / "pattern_recall_comparison.png"
        ),
        "pr_curves": plot_precision_recall_curves(
            pr_agg_df, ap_agg_df, base / "precision_recall_curves.png"
        ),
    }
