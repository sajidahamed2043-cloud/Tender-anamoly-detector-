"""10-seed diagnostic benchmark for Module 3 combine_risk_score() cutoffs and PR-AUC.

Compares the current combiner against:
  - Candidate A: Decoupled continuous weighted ranking score (without floor
    distorting rank order) + existing floor/cutoffs for risk_level bucketing.
  - Candidate B: Robust 99th-percentile unflagged medium_cutoff + weighted
    combiner (preserving the flagged >= medium_cutoff floor invariant).

Runs at 10% collusion injection rate (n_clean=500) across 10 seeds without
modifying any production code.
"""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tenderguard.anomaly_detection import (
    AnomalyConfig,
    RiskScoreConfig,
    combine_risk_score,
    score_anomalies,
)
from tenderguard.data_generator import generate_dataset
from tenderguard.evaluation.metrics import (
    compute_average_precision,
    compute_binary_metrics,
)
from tenderguard.rule_screens import combine_screens

SEEDS: tuple[int, ...] = (42, 101, 202, 303, 404, 505, 606, 707, 808, 909)
INJECTION_RATE: float = 0.10
N_CLEAN: int = 500


def _eval_candidate(
    y_true: np.ndarray,
    any_flagged: np.ndarray,
    rank_score: np.ndarray,
    risk_levels: np.ndarray,
    medium_cutoff: float,
    high_cutoff: float,
) -> dict[str, float]:
    ap = compute_average_precision(y_true, rank_score)
    med_plus = np.isin(risk_levels, ["Medium", "High"])
    high_only = risk_levels == "High"
    m_med = compute_binary_metrics(y_true, med_plus)
    m_high = compute_binary_metrics(y_true, high_only)
    flagged_low = int(np.sum(any_flagged & (risk_levels == "Low")))
    return {
        "medium_cutoff": medium_cutoff,
        "high_cutoff": high_cutoff,
        "pr_auc": ap,
        "med_precision": float(m_med["precision"]),
        "med_recall": float(m_med["recall"]),
        "med_f1": float(m_med["f1"]),
        "med_fpr": float(m_med["fpr"]),
        "high_precision": float(m_high["precision"]),
        "high_recall": float(m_high["recall"]),
        "high_f1": float(m_high["f1"]),
        "high_fpr": float(m_high["fpr"]),
        "flagged_dropped_to_low": float(flagged_low),
    }


def _run_candidate_b(
    raw_rule_100: np.ndarray,
    raw_anom: np.ndarray,
    has_rule_flag: np.ndarray,
    is_anom: np.ndarray,
    *,
    unflagged_pct: float = 99.0,
    w_rule: float = 0.55,
    w_anom: float = 0.45,
    high_percentile: float = 85.0,
) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Candidate B: 99th-percentile unflagged medium_cutoff + weighted combiner with floor."""
    any_flagged = has_rule_flag | is_anom
    unflagged_base = w_rule * raw_rule_100[~any_flagged] + w_anom * raw_anom[~any_flagged]
    medium_cutoff = round(
        float(np.clip(np.percentile(unflagged_base, unflagged_pct), 20.0, 65.0)), 2
    )

    eff_rule = np.where(
        has_rule_flag,
        np.minimum(100.0, np.maximum(raw_rule_100, medium_cutoff + 0.5 * raw_rule_100)),
        raw_rule_100,
    )
    eff_anom = np.where(is_anom, np.maximum(raw_anom, medium_cutoff), raw_anom)
    scores = w_rule * eff_rule + w_anom * eff_anom
    scores = np.where(any_flagged, np.maximum(scores, medium_cutoff), scores)
    scores = np.round(np.clip(scores, 0.0, 100.0), 2)

    high_cutoff = round(
        min(95.0, max(medium_cutoff + 10.0, float(np.percentile(scores, high_percentile)))),
        2,
    )
    levels = np.where(
        scores >= high_cutoff,
        "High",
        np.where(scores >= medium_cutoff, "Medium", "Low"),
    )
    return scores, levels, medium_cutoff, high_cutoff


def main() -> int:
    rows: list[dict[str, Any]] = []
    outlier_gaps: list[dict[str, float]] = []

    for seed in SEEDS:
        ds = generate_dataset(
            n_clean=N_CLEAN,
            collusion_rate=INJECTION_RATE,
            seed=seed,
            out_dir=None,
        )
        tenders_df, bids_df, vendors_df, labels_df = (
            ds.tenders,
            ds.bids,
            ds.vendors,
            ds.labels,
        )
        y_true = labels_df["is_collusive"].astype(bool).to_numpy()

        rule_df = combine_screens(tenders_df, bids_df, vendors_df)
        anomaly_df, _ = score_anomalies(
            tenders_df,
            bids_df,
            vendors_df,
            config=AnomalyConfig(n_estimators=200, random_state=seed),
            verbose=False,
        )

        raw_rule_100 = rule_df["combined_rule_score"].to_numpy(dtype=float) * 100.0
        raw_anom = anomaly_df["anomaly_score"].to_numpy(dtype=float)
        has_rule_flag = (
            rule_df["flags_triggered"].apply(lambda f: len(f) > 0).to_numpy(dtype=bool)
        )
        is_anom = anomaly_df["is_anomaly"].astype(bool).to_numpy()
        any_flagged = has_rule_flag | is_anom

        # Inspect unflagged max vs p99 gap for outlier spike diagnostics
        unflagged_max_base = np.maximum(raw_rule_100[~any_flagged], raw_anom[~any_flagged])
        p99_u = float(np.percentile(unflagged_max_base, 99.0))
        max_u = float(np.max(unflagged_max_base))
        outlier_gaps.append(
            {"seed": seed, "unflagged_p99": p99_u, "unflagged_max": max_u, "gap": max_u - p99_u}
        )

        # 0. Rules-only reference AP
        rules_ap = compute_average_precision(y_true, raw_rule_100)

        # 1. Current combiner (production code as-is)
        cur_risk = combine_risk_score(rule_df, anomaly_df, config=RiskScoreConfig())
        cur_metrics = _eval_candidate(
            y_true,
            any_flagged,
            cur_risk["risk_score"].to_numpy(dtype=float),
            cur_risk["risk_level"].to_numpy(dtype=object),
            float(cur_risk.attrs["medium_cutoff"]),
            float(cur_risk.attrs["high_cutoff"]),
        )
        rows.append({"variant": "Current (max + max_unflagged)", "seed": seed, "rules_ap": rules_ap, **cur_metrics})

        # 2. Candidate A: Decoupled weighted continuous ranking (0.55 rule + 0.45 anom, no floor)
        #    + existing floor/cutoffs for risk_level bucketing
        cand_a_rank = 0.55 * raw_rule_100 + 0.45 * raw_anom
        cand_a_metrics = _eval_candidate(
            y_true,
            any_flagged,
            cand_a_rank,
            cur_risk["risk_level"].to_numpy(dtype=object),
            float(cur_risk.attrs["medium_cutoff"]),
            float(cur_risk.attrs["high_cutoff"]),
        )
        rows.append({"variant": "Candidate A (decoupled weighted rank)", "seed": seed, "rules_ap": rules_ap, **cand_a_metrics})

        # 3. Candidate B: Robust p99 unflagged medium_cutoff + weighted combiner (with floor)
        b_scores, b_levels, b_med, b_high = _run_candidate_b(
            raw_rule_100, raw_anom, has_rule_flag, is_anom, unflagged_pct=99.0
        )
        cand_b_metrics = _eval_candidate(
            y_true, any_flagged, b_scores, b_levels, b_med, b_high
        )
        rows.append({"variant": "Candidate B (p99 cutoff + weighted)", "seed": seed, "rules_ap": rules_ap, **cand_b_metrics})

        # 4. Candidate B2: Robust p99.5 unflagged medium_cutoff + weighted combiner (with floor)
        b2_scores, b2_levels, b2_med, b2_high = _run_candidate_b(
            raw_rule_100, raw_anom, has_rule_flag, is_anom, unflagged_pct=99.5
        )
        cand_b2_metrics = _eval_candidate(
            y_true, any_flagged, b2_scores, b2_levels, b2_med, b2_high
        )
        rows.append({"variant": "Candidate B2 (p99.5 cutoff + weighted)", "seed": seed, "rules_ap": rules_ap, **cand_b2_metrics})

    df = pd.DataFrame(rows)
    gaps_df = pd.DataFrame(outlier_gaps)

    print("=== 10-Seed Unflagged Outlier Gap (max vs p99) at 10% Injection Rate ===")
    print(gaps_df.to_string(index=False))
    print(
        f"Max-vs-p99 gap: mean={gaps_df['gap'].mean():.2f}, "
        f"max={gaps_df['gap'].max():.2f} (rules_score baseline AP = "
        f"{df.loc[df['variant'].str.startswith('Current'), 'rules_ap'].mean():.3f} "
        f"± {df.loc[df['variant'].str.startswith('Current'), 'rules_ap'].std():.3f})\n"
    )

    print("=== Cutoff Stability Across 10 Seeds ===")
    for variant, grp in df.groupby("variant", sort=False):
        print(
            f"{variant:40s} | "
            f"medium: {grp['medium_cutoff'].mean():.2f} ± {grp['medium_cutoff'].std():.2f} "
            f"[{grp['medium_cutoff'].min():.2f}, {grp['medium_cutoff'].max():.2f}] | "
            f"high: {grp['high_cutoff'].mean():.2f} ± {grp['high_cutoff'].std():.2f} "
            f"[{grp['high_cutoff'].min():.2f}, {grp['high_cutoff'].max():.2f}]"
        )

    print("\n=== Performance Comparison Across 10 Seeds (Mean ± Std) ===")
    header = (
        f"{'Variant':40s} | {'PR-AUC':13s} | {'Med+ F1':13s} | {'Med+ Rec':13s} | "
        f"{'Med+ FPR':13s} | {'High F1':13s} | {'High Prec':13s} | {'High Rec':13s} | {'DropLow'}"
    )
    print(header)
    print("-" * len(header))
    for variant, grp in df.groupby("variant", sort=False):
        def fmt(col: str, pct: bool = True) -> str:
            m, s = grp[col].mean(), grp[col].std()
            return f"{m * 100:5.1f}%±{s * 100:4.1f}%" if pct else f"{m:.3f} ± {s:.3f}"

        print(
            f"{variant:40s} | {fmt('pr_auc', False):13s} | {fmt('med_f1'):13s} | "
            f"{fmt('med_recall'):13s} | {fmt('med_fpr'):13s} | {fmt('high_f1'):13s} | "
            f"{fmt('high_precision'):13s} | {fmt('high_recall'):13s} | "
            f"{int(grp['flagged_dropped_to_low'].sum())}"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
