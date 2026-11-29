"""Pure evaluation metric functions and multi-seed aggregation for TenderGuard Module 6."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd


def compute_binary_metrics(
    y_true: np.ndarray | list[bool],
    y_pred: np.ndarray | list[bool],
) -> dict[str, float | int]:
    """Compute TP, FP, FN, TN, precision, recall, F1, and FPR for binary predictions."""
    yt = np.asarray(y_true, dtype=bool)
    yp = np.asarray(y_pred, dtype=bool)
    if yt.shape != yp.shape:
        raise ValueError(f"Shape mismatch: y_true {yt.shape} vs y_pred {yp.shape}")

    tp = int(np.sum(yt & yp))
    fp = int(np.sum((~yt) & yp))
    fn = int(np.sum(yt & (~yp)))
    tn = int(np.sum((~yt) & (~yp)))

    precision = float(tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    recall = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1 = (
        float(2.0 * precision * recall / (precision + recall))
        if (precision + recall) > 0
        else 0.0
    )
    fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0

    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "fpr": fpr,
    }


def compute_pattern_metrics(
    labels_df: pd.DataFrame,
    y_pred: np.ndarray | list[bool],
    patterns: tuple[str, ...] | list[str],
) -> dict[str, dict[str, float | int]]:
    """Compute per-pattern precision, recall, and F1 against clean tenders.

    For each ``pattern_type`` p:
    - ``recall`` = TP_p / N_p (fraction of pattern-p tenders flagged)
    - ``precision`` = TP_p / (TP_p + FP_clean) (pattern-vs-clean precision,
      measuring signal purity of pattern p against clean false positives)
    - ``f1`` = harmonic mean of pattern precision and pattern recall.
    """
    yp = np.asarray(y_pred, dtype=bool)
    is_clean = ~labels_df["is_collusive"].astype(bool).to_numpy()
    pattern_col = labels_df["pattern_type"].to_numpy()

    results: dict[str, dict[str, float | int]] = {}
    for pat in patterns:
        is_pat = pattern_col == pat
        mask = is_pat | is_clean
        metrics = compute_binary_metrics(is_pat[mask], yp[mask])
        results[str(pat)] = metrics
    return results


def compute_pr_curve(
    y_true: np.ndarray | list[bool],
    y_score: np.ndarray | list[float],
    thresholds: np.ndarray | list[float] | None = None,
) -> pd.DataFrame:
    """Compute Precision-Recall-F1-FPR curve across score thresholds.

    If ``thresholds`` is None, evaluates at all unique score values (descending)
    plus an endpoint above max score.
    """
    yt = np.asarray(y_true, dtype=bool)
    ys = np.asarray(y_score, dtype=float)
    if yt.shape != ys.shape:
        raise ValueError(f"Shape mismatch: y_true {yt.shape} vs y_score {ys.shape}")

    if thresholds is None:
        uniq = np.unique(ys)[::-1]
        eval_thresholds = np.concatenate([[float(uniq[0]) + 1e-6], uniq]) if len(uniq) else np.array([0.0])
    else:
        eval_thresholds = np.asarray(thresholds, dtype=float)

    rows: list[dict[str, float]] = []
    for thresh in eval_thresholds:
        yp = ys >= thresh
        m = compute_binary_metrics(yt, yp)
        # Convention: at 0 flagged (recall=0), precision=1.0 for clean PR curve start
        prec = 1.0 if (m["tp"] + m["fp"]) == 0 else float(m["precision"])
        rows.append(
            {
                "threshold": float(thresh),
                "precision": prec,
                "recall": float(m["recall"]),
                "f1": float(m["f1"]),
                "fpr": float(m["fpr"]),
            }
        )

    return pd.DataFrame(rows)


def compute_average_precision(
    y_true: np.ndarray | list[bool],
    y_score: np.ndarray | list[float],
) -> float:
    """Compute step-function Average Precision (AP / PR-AUC) from continuous scores."""
    yt = np.asarray(y_true, dtype=bool)
    ys = np.asarray(y_score, dtype=float)
    n_pos = int(np.sum(yt))
    if n_pos == 0:
        return 0.0

    # Sort descending by score; average across ties by evaluating at unique thresholds
    pr_df = compute_pr_curve(yt, ys)
    recalls = pr_df["recall"].to_numpy(dtype=float)
    precisions = pr_df["precision"].to_numpy(dtype=float)
    # AP = sum_k (R_k - R_{k-1}) * P_k
    delta_r = np.diff(recalls)
    return float(np.sum(delta_r * precisions[1:]))


def aggregate_metrics(
    raw_df: pd.DataFrame,
    group_cols: list[str],
    metric_cols: list[str],
) -> pd.DataFrame:
    """Aggregate per-seed metrics into mean and sample std (ddof=1 when n>1, else 0)."""
    rows: list[dict[str, Any]] = []
    for keys, group in raw_df.groupby(group_cols, sort=True):
        if not isinstance(keys, tuple):
            keys = (keys,)
        row: dict[str, Any] = dict(zip(group_cols, keys))
        row["n_seeds"] = int(len(group))
        for col in metric_cols:
            vals = group[col].to_numpy(dtype=float)
            row[f"{col}_mean"] = float(np.mean(vals))
            row[f"{col}_std"] = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
        rows.append(row)
    return pd.DataFrame(rows)
