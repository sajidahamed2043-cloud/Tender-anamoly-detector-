"""Human-in-the-Loop Active Learning Re-Ranking using Module 3 features.

Learns dynamically from auditor decisions (``Escalated`` = positive feedback,
``Cleared`` = negative feedback) in standardized 13-feature Module 3 space.
Strictly label-free: never reads ``labels.csv`` or ground-truth columns.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from tenderguard.anomaly_detection import FEATURE_COLUMNS

MAX_FEEDBACK_DELTA: float = 15.0
MIN_DISPLAY_DELTA: float = 0.05


def summarize_feedback_reviews(
    reviews_map: dict[str, dict[str, Any]] | None,
    valid_tender_ids: set[str] | None = None,
) -> dict[str, int]:
    """Count Escalated and Cleared auditor reviews across valid tender IDs."""
    rmap = reviews_map or {}
    escalated_count = 0
    cleared_count = 0
    for tid, rec in rmap.items():
        if valid_tender_ids is not None and str(tid) not in valid_tender_ids:
            continue
        status = str(rec.get("review_status", ""))
        if status == "Escalated":
            escalated_count += 1
        elif status == "Cleared":
            cleared_count += 1
    return {
        "escalated_count": escalated_count,
        "cleared_count": cleared_count,
    }


def _leave_one_out_centroid_cosine(
    z_mat: np.ndarray,
    z_norm: np.ndarray,
    group_indices: list[int],
) -> tuple[np.ndarray, np.ndarray]:
    """Compute cosine similarity of each row to a group's standardized centroid.

    Excludes row ``i`` from the centroid whenever ``i`` is itself a member of
    ``group_indices`` (leave-one-out). Returns ``(similarities, effective_counts)``.
    """
    n_rows = z_mat.shape[0]
    sims = np.zeros(n_rows, dtype=float)
    eff_counts = np.zeros(n_rows, dtype=int)
    n_group = len(group_indices)
    if n_group == 0:
        return sims, eff_counts

    group_set = set(group_indices)
    group_sum = z_mat[group_indices].sum(axis=0)

    # Full-group unit centroid for all rows not in group_set
    full_norm = float(np.linalg.norm(group_sum))
    if full_norm > 1e-12:
        full_unit = group_sum / full_norm
        sims = z_norm @ full_unit
    eff_counts[:] = n_group

    # Leave-one-out correction for rows inside group_set
    for idx in group_set:
        if n_group <= 1:
            sims[idx] = 0.0
            eff_counts[idx] = 0
        else:
            loo_sum = group_sum - z_mat[idx]
            loo_norm = float(np.linalg.norm(loo_sum))
            if loo_norm > 1e-12:
                sims[idx] = float(np.dot(z_norm[idx], loo_sum / loo_norm))
            else:
                sims[idx] = 0.0
            eff_counts[idx] = n_group - 1

    return np.clip(sims, -1.0, 1.0), eff_counts


def compute_feedback_scores(
    feature_df: pd.DataFrame,
    base_risk_scores: pd.Series | dict[str, float],
    reviews_map: dict[str, dict[str, Any]] | None,
    *,
    max_delta: float = MAX_FEEDBACK_DELTA,
) -> pd.DataFrame:
    """Compute active-learning adjusted risk scores from auditor feedback.

    Parameters
    ----------
    feature_df:
        Module 3 label-free feature DataFrame containing ``tender_id`` and the
        13 numeric columns in ``FEATURE_COLUMNS``.
    base_risk_scores:
        Mapping (``dict[tender_id, score]``) or Series indexed by ``tender_id``
        (or aligned with ``feature_df``) of base combined risk scores in ``[0, 100]``.
    reviews_map:
        Mapping ``tender_id -> {"review_status": ..., "auditor_notes": ...}``
        from SQLite ``ReviewStore``.
    max_delta:
        Symmetric cap on ``feedback_delta`` (default ``15.0`` -> ``[-15, +15]``).

    Returns
    -------
    pd.DataFrame
        Columns: ``tender_id``, ``adjusted_risk_score``, ``feedback_delta``,
        ``feedback_reason``.
    """
    if feature_df.empty:
        return pd.DataFrame(
            columns=[
                "tender_id",
                "adjusted_risk_score",
                "feedback_delta",
                "feedback_reason",
            ]
        )

    tids = feature_df["tender_id"].astype(str).tolist()
    if isinstance(base_risk_scores, dict):
        base_arr = np.array(
            [float(base_risk_scores.get(tid, 0.0)) for tid in tids], dtype=float
        )
    elif isinstance(base_risk_scores, pd.Series):
        if len(base_risk_scores) == len(tids) and not set(tids).issubset(
            set(base_risk_scores.index.astype(str))
        ):
            base_arr = base_risk_scores.to_numpy(dtype=float)
        else:
            score_lookup = {
                str(k): float(v) for k, v in base_risk_scores.items()
            }
            base_arr = np.array(
                [score_lookup.get(tid, 0.0) for tid in tids], dtype=float
            )
    else:
        raise TypeError("base_risk_scores must be a dict or pandas Series")

    rmap = reviews_map or {}
    escalated_indices = [
        i
        for i, tid in enumerate(tids)
        if str(rmap.get(tid, {}).get("review_status", "")) == "Escalated"
    ]
    cleared_indices = [
        i
        for i, tid in enumerate(tids)
        if str(rmap.get(tid, {}).get("review_status", "")) == "Cleared"
    ]

    if not escalated_indices and not cleared_indices:
        clamped_base = np.round(np.clip(base_arr, 0.0, 100.0), 2)
        return pd.DataFrame(
            {
                "tender_id": tids,
                "adjusted_risk_score": clamped_base,
                "feedback_delta": np.zeros(len(tids), dtype=float),
                "feedback_reason": [""] * len(tids),
            }
        )

    # Strictly select the 13 label-free Module 3 numeric features
    raw_x = feature_df[list(FEATURE_COLUMNS)].to_numpy(dtype=float, copy=True)
    raw_x = np.nan_to_num(raw_x, nan=0.0, posinf=0.0, neginf=0.0)

    # Z-score standardization with safe zero-std handling
    means = raw_x.mean(axis=0)
    stds = raw_x.std(axis=0)
    safe_stds = np.where(stds > 1e-12, stds, 1.0)
    z_mat = (raw_x - means) / safe_stds

    row_norms = np.linalg.norm(z_mat, axis=1, keepdims=True)
    z_norm = np.divide(
        z_mat,
        row_norms,
        out=np.zeros_like(z_mat),
        where=row_norms > 1e-12,
    )

    raw_sim_esc, esc_counts = _leave_one_out_centroid_cosine(
        z_mat, z_norm, escalated_indices
    )
    raw_sim_clr, clr_counts = _leave_one_out_centroid_cosine(
        z_mat, z_norm, cleared_indices
    )

    # Positive similarity to each feedback prototype drives boost / suppression
    sim_esc = np.maximum(0.0, raw_sim_esc)
    sim_clr = np.maximum(0.0, raw_sim_clr)

    raw_deltas = max_delta * (sim_esc - sim_clr)
    deltas = np.round(np.clip(raw_deltas, -max_delta, max_delta), 2)
    deltas = np.where(np.abs(deltas) < MIN_DISPLAY_DELTA, 0.0, deltas)

    adjusted = np.round(np.clip(base_arr + deltas, 0.0, 100.0), 2)

    reasons: list[str] = []
    for i in range(len(tids)):
        d = float(deltas[i])
        if d > 0.0:
            reasons.append(
                f"Similar to {int(esc_counts[i])} Escalated tender(s) "
                f"(cosine={sim_esc[i]:.2f})"
            )
        elif d < 0.0:
            reasons.append(
                f"Similar to {int(clr_counts[i])} Cleared tender(s) "
                f"(cosine={sim_clr[i]:.2f})"
            )
        else:
            reasons.append("")

    return pd.DataFrame(
        {
            "tender_id": tids,
            "adjusted_risk_score": adjusted,
            "feedback_delta": deltas,
            "feedback_reason": reasons,
        }
    )
