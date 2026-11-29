"""Multi-rate, multi-seed evaluation sweep runner across TenderGuard Modules 1-4."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from tenderguard.anomaly_detection import AnomalyConfig, combine_risk_score, score_anomalies
from tenderguard.data_generator import COLLUSION_PATTERNS, generate_dataset
from tenderguard.evaluation.metrics import (
    aggregate_metrics,
    compute_average_precision,
    compute_binary_metrics,
    compute_pattern_metrics,
    compute_pr_curve,
)
from tenderguard.network_graph import build_cobidding_graph, detect_clusters
from tenderguard.rule_screens import combine_screens

DEFAULT_INJECTION_RATES: tuple[float, ...] = (0.05, 0.10, 0.20, 0.30)
DEFAULT_SEEDS: tuple[int, ...] = (42, 101, 202, 303, 404)

DETECTOR_NAMES: tuple[str, ...] = (
    "rules_only",
    "isolation_forest",
    "combined_medium_plus",
    "combined_high",
    "network_graph",
)

DETECTOR_LABELS: dict[str, str] = {
    "rules_only": "Rules-only (Module 2)",
    "isolation_forest": "Isolation Forest alone",
    "combined_medium_plus": "Combined (Medium+)",
    "combined_high": "Combined (High only)",
    "network_graph": "Network Graph clusters",
}

PR_SCORE_NAMES: tuple[str, ...] = (
    "combined_risk_score",
    "rules_score",
    "anomaly_score",
)


def _network_tender_flags(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    seed: int,
) -> np.ndarray:
    """Compute Module 4 tender-level flags (>=2 bidders in same suspicious cluster)."""
    G = build_cobidding_graph(bids_df, vendors_df)
    clusters_df, node_to_cluster = detect_clusters(G, config={"seed": seed})
    suspicious_clusters = set(
        clusters_df.loc[clusters_df["is_suspicious"].astype(bool), "cluster_id"].tolist()
    )

    flagged_map: dict[str, bool] = {}
    for tid, group in bids_df.groupby("tender_id", sort=False):
        counts: dict[int, int] = {}
        for vid in group["bidder_id"].astype(str):
            cid = node_to_cluster.get(vid, -1)
            if cid in suspicious_clusters:
                counts[cid] = counts.get(cid, 0) + 1
        flagged_map[str(tid)] = any(cnt >= 2 for cnt in counts.values())

    return (
        tenders_df["tender_id"]
        .astype(str)
        .map(flagged_map)
        .fillna(False)
        .astype(bool)
        .to_numpy()
    )


def run_single_evaluation(
    *,
    collusion_rate: float,
    seed: int,
    n_clean: int = 500,
    n_vendors: int = 120,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, float]]:
    """Run the full Modules 1-4 pipeline on one regenerated dataset and collect metrics.

    Does NOT modify any detection logic in Modules 2-4; strictly measures them.
    Returns ``(detector_rows, pr_rows, ap_scores)``.
    """
    ds = generate_dataset(
        n_clean=n_clean,
        collusion_rate=collusion_rate,
        n_vendors=n_vendors,
        seed=seed,
        out_dir=None,
    )
    tenders_df, bids_df, vendors_df, labels_df = (
        ds.tenders,
        ds.bids,
        ds.vendors,
        ds.labels,
    )

    # Module 2: Rule screens
    rule_df = combine_screens(tenders_df, bids_df, vendors_df)
    # Module 3: Isolation Forest + Combined risk score
    anomaly_df, _ = score_anomalies(
        tenders_df,
        bids_df,
        vendors_df,
        config=AnomalyConfig(n_estimators=200, random_state=seed),
        verbose=False,
    )
    risk_df = combine_risk_score(rule_df, anomaly_df)
    # Module 4: Network graph tender-level cluster flag
    net_flags = _network_tender_flags(tenders_df, bids_df, vendors_df, seed=seed)

    # Align everything strictly on tenders_df["tender_id"] order
    y_true = labels_df["is_collusive"].astype(bool).to_numpy()
    detector_preds: dict[str, np.ndarray] = {
        "rules_only": rule_df["flags_triggered"]
        .apply(lambda f: len(f) > 0)
        .to_numpy(dtype=bool),
        "isolation_forest": anomaly_df["is_anomaly"].astype(bool).to_numpy(),
        "combined_medium_plus": risk_df["risk_level"]
        .isin(["Medium", "High"])
        .to_numpy(dtype=bool),
        "combined_high": (risk_df["risk_level"] == "High").to_numpy(dtype=bool),
        "network_graph": net_flags,
    }

    detector_rows: list[dict[str, Any]] = []
    for det_name in DETECTOR_NAMES:
        y_pred = detector_preds[det_name]
        overall = compute_binary_metrics(y_true, y_pred)
        by_pat = compute_pattern_metrics(labels_df, y_pred, COLLUSION_PATTERNS)

        row: dict[str, Any] = {
            "collusion_rate": float(collusion_rate),
            "seed": int(seed),
            "detector": det_name,
            "n_tenders": int(len(labels_df)),
            "n_collusive": int(np.sum(y_true)),
            "precision": overall["precision"],
            "recall": overall["recall"],
            "f1": overall["f1"],
            "fpr": overall["fpr"],
        }
        for pat in COLLUSION_PATTERNS:
            row[f"precision_{pat}"] = by_pat[pat]["precision"]
            row[f"recall_{pat}"] = by_pat[pat]["recall"]
            row[f"f1_{pat}"] = by_pat[pat]["f1"]
        detector_rows.append(row)

    # Continuous score PR curves at fixed 0..100 threshold grid + AP (PR-AUC)
    continuous_scores: dict[str, np.ndarray] = {
        "combined_risk_score": risk_df["risk_score"].to_numpy(dtype=float),
        "rules_score": rule_df["combined_rule_score"].to_numpy(dtype=float) * 100.0,
        "anomaly_score": anomaly_df["anomaly_score"].to_numpy(dtype=float),
    }
    threshold_grid = np.linspace(0.0, 100.0, 51)
    pr_rows: list[dict[str, Any]] = []
    ap_scores: dict[str, float] = {}
    for score_name, score_arr in continuous_scores.items():
        ap = compute_average_precision(y_true, score_arr)
        ap_scores[score_name] = ap
        curve_df = compute_pr_curve(y_true, score_arr, thresholds=threshold_grid)
        for c in curve_df.itertuples(index=False):
            pr_rows.append(
                {
                    "collusion_rate": float(collusion_rate),
                    "seed": int(seed),
                    "score_name": score_name,
                    "threshold": float(c.threshold),
                    "precision": float(c.precision),
                    "recall": float(c.recall),
                    "f1": float(c.f1),
                    "fpr": float(c.fpr),
                    "average_precision": ap,
                }
            )

    return detector_rows, pr_rows, ap_scores


def run_evaluation_sweep(
    *,
    injection_rates: tuple[float, ...] | list[float] = DEFAULT_INJECTION_RATES,
    seeds: tuple[int, ...] | list[int] = DEFAULT_SEEDS,
    n_clean: int = 500,
    n_vendors: int = 120,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run multi-rate, multi-seed evaluation and aggregate mean +/- std.

    Returns ``(raw_df, agg_df, pr_agg_df, ap_agg_df)``.
    """
    all_det_rows: list[dict[str, Any]] = []
    all_pr_rows: list[dict[str, Any]] = []
    all_ap_rows: list[dict[str, Any]] = []

    for rate in injection_rates:
        for seed in seeds:
            det_rows, pr_rows, ap_scores = run_single_evaluation(
                collusion_rate=float(rate),
                seed=int(seed),
                n_clean=n_clean,
                n_vendors=n_vendors,
            )
            all_det_rows.extend(det_rows)
            all_pr_rows.extend(pr_rows)
            for sname, ap_val in ap_scores.items():
                all_ap_rows.append(
                    {
                        "collusion_rate": float(rate),
                        "seed": int(seed),
                        "score_name": sname,
                        "average_precision": float(ap_val),
                    }
                )

    raw_df = pd.DataFrame(all_det_rows)
    pr_raw_df = pd.DataFrame(all_pr_rows)
    ap_raw_df = pd.DataFrame(all_ap_rows)

    metric_cols = ["precision", "recall", "f1", "fpr"] + [
        f"{m}_{p}"
        for p in COLLUSION_PATTERNS
        for m in ("precision", "recall", "f1")
    ]
    agg_df = aggregate_metrics(raw_df, ["collusion_rate", "detector"], metric_cols)
    pr_agg_df = aggregate_metrics(
        pr_raw_df,
        ["collusion_rate", "score_name", "threshold"],
        ["precision", "recall", "f1", "fpr"],
    )
    ap_agg_df = aggregate_metrics(
        ap_raw_df,
        ["collusion_rate", "score_name"],
        ["average_precision"],
    )

    return raw_df, agg_df, pr_agg_df, ap_agg_df
