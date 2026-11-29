"""Unsupervised Isolation Forest scoring pipeline for TenderGuard Module 3."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from tenderguard.anomaly_detection.features import FEATURE_COLUMNS, build_feature_table
from tenderguard.anomaly_detection.isolation_forest import (
    ISOLATION_FOREST_BACKEND,
    IsolationForest,
    log_active_backend,
)

ANOMALY_OUTPUT_COLUMNS: tuple[str, ...] = (
    "tender_id",
    "raw_score_samples",
    "decision_score",
    "anomaly_score",
    "anomaly_percentile",
    "is_anomaly",
    "top_anomaly_features",
)


@dataclass(frozen=True)
class AnomalyConfig:
    """Configuration for unsupervised Isolation Forest scoring.

    Scoring rationale:
        We use ``score_samples(X)`` (negated to obtain Liu et al.'s path-length
        anomaly score ``s(x, n) = 2^(-E[h(x)] / c(n))`` in ``(0, 1]``) rather
        than ``decision_function(X)`` for the continuous 0-100 ``anomaly_score``
        because ``score_samples`` is invariant to the ``contamination`` offset.
        We also expose ``decision_score = decision_function(X)`` and flag
        ``is_anomaly`` when ``decision_score < 0`` (the canonical Liu et al.
        unsupervised ``s(x, n) > 0.5`` cutoff when ``contamination="auto"``).
    """

    n_estimators: int = 200
    max_samples: int | float | str = "auto"
    contamination: float | str = "auto"
    random_state: int = 42
    top_k_features: int = 2


def _extract_top_feature_drivers(
    X: np.ndarray,
    feature_names: tuple[str, ...],
    top_k: int = 2,
) -> list[str]:
    """Identify the most extreme features (by robust z-score) per tender for explainability."""
    medians = np.median(X, axis=0)
    mads = 1.4826 * np.median(np.abs(X - medians), axis=0)
    stds = np.std(X, axis=0)
    scales = np.where(mads > 1e-9, mads, np.where(stds > 1e-9, stds, 1.0))
    abs_z = np.abs((X - medians) / scales)

    drivers: list[str] = []
    for row_z in abs_z:
        top_idx = np.argsort(row_z)[::-1][:top_k]
        parts = [f"{feature_names[int(i)]} (|z|={row_z[int(i)]:.1f})" for i in top_idx]
        drivers.append(", ".join(parts))
    return drivers


def score_anomalies(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    *,
    feature_df: pd.DataFrame | None = None,
    config: AnomalyConfig | dict[str, Any] | None = None,
    verbose: bool = True,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fit an unsupervised Isolation Forest and return ``(anomaly_df, feature_df)``.

    Never touches ``labels.csv`` during feature construction, fitting, or
    threshold selection.
    """
    if config is None:
        cfg = AnomalyConfig()
    elif isinstance(config, AnomalyConfig):
        cfg = config
    elif isinstance(config, dict):
        cfg = AnomalyConfig(**config)
    else:
        raise TypeError(f"Expected AnomalyConfig, dict, or None; got {type(config).__name__}")

    log_active_backend(emit_stdout=verbose)

    if feature_df is None:
        feature_df = build_feature_table(tenders_df, bids_df, vendors_df)

    X = feature_df[list(FEATURE_COLUMNS)].to_numpy(dtype=float)

    model = IsolationForest(
        n_estimators=cfg.n_estimators,
        max_samples=cfg.max_samples,
        contamination=cfg.contamination,
        random_state=cfg.random_state,
    )
    model.fit(X)

    # score_samples(X) = -s(x, n) in [-1, 0); lower = more anomalous.
    raw_score_samples = model.score_samples(X)
    decision_scores = model.decision_function(X)

    # Negate so higher = more anomalous, then min-max normalize to [0, 100]
    raw_anomaly = -raw_score_samples
    lo = float(np.min(raw_anomaly))
    hi = float(np.max(raw_anomaly))
    if hi > lo + 1e-12:
        anomaly_score = 100.0 * (raw_anomaly - lo) / (hi - lo)
    else:
        anomaly_score = np.zeros_like(raw_anomaly)

    # Empirical percentile rank (0-100) across the dataset
    ranks = pd.Series(raw_anomaly).rank(method="average", pct=True).to_numpy()
    anomaly_percentile = 100.0 * ranks

    is_anomaly = decision_scores < 0.0
    top_drivers = _extract_top_feature_drivers(X, FEATURE_COLUMNS, top_k=cfg.top_k_features)

    anomaly_df = pd.DataFrame(
        {
            "tender_id": feature_df["tender_id"].astype(str),
            "raw_score_samples": np.round(raw_score_samples, 6),
            "decision_score": np.round(decision_scores, 6),
            "anomaly_score": np.round(anomaly_score, 2),
            "anomaly_percentile": np.round(anomaly_percentile, 2),
            "is_anomaly": is_anomaly.astype(bool),
            "top_anomaly_features": top_drivers,
        },
        columns=list(ANOMALY_OUTPUT_COLUMNS),
    )
    anomaly_df.attrs["backend"] = ISOLATION_FOREST_BACKEND
    return anomaly_df, feature_df
