"""Final combined risk scoring merging Module 2 rules and Module 3 Isolation Forest."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

RISK_OUTPUT_COLUMNS: tuple[str, ...] = (
    "tender_id",
    "risk_score",
    "risk_level",
    "combined_reason",
)


@dataclass(frozen=True)
class RiskScoreConfig:
    """Configuration for combining rule_screens output with Isolation Forest output.

    Score floor & consistency invariant:
        A tender flagged by *any* rule screen (``len(flags_triggered) >= 1``)
        or by Isolation Forest (``is_anomaly == True``) receives a continuous
        score floor at ``medium_cutoff`` *before* bucketing:
        - Flagged rule score: ``max(rule_score_100, medium_cutoff + 0.5 * rule_score_100)``
          (preserves ordering across 1, 2, 3+ flags while preventing 1-flag
          dilution from averaging with 3 zero-scoring screens).
        - Flagged anomaly score: ``max(anomaly_score, medium_cutoff)``.
        As a result, ``risk_score`` and ``risk_level`` remain strictly
        consistent, and no flagged tender can ever be classified as ``Low``.

    Data-driven cutoffs (default ``use_empirical_cutoffs=True``):
        - ``medium_cutoff``: derived unsupervised as the upper tail of
          unflagged tenders (``percentile(base_score[~any_flagged], 99.5) + 0.5``),
          making it robust to single unflagged outlier spikes while falling back
          to ``fixed_medium_cutoff`` if all tenders are flagged.
        - ``high_cutoff``: derived unsupervised as the ``high_percentile``
          (default 85th percentile) of the final ``risk_score`` distribution,
          bounded at least ``10.0`` points above ``medium_cutoff``.
        Pass ``use_empirical_cutoffs=False`` to use explicit fixed cutoffs
        (``fixed_medium_cutoff``, ``fixed_high_cutoff``) instead.
    """

    combination_method: str = "weighted"
    rule_weight: float = 0.55
    anomaly_weight: float = 0.45
    use_empirical_cutoffs: bool = True
    unflagged_cutoff_percentile: float = 99.5
    high_percentile: float = 85.0
    fixed_medium_cutoff: float = 45.0
    fixed_high_cutoff: float = 70.0
    anomaly_reason_percentile: float = 85.0


def _bucket_risk_level(score: float, medium_cutoff: float, high_cutoff: float) -> str:
    if score >= high_cutoff:
        return "High"
    if score >= medium_cutoff:
        return "Medium"
    return "Low"


def _has_rule_flags(flags_val: Any) -> bool:
    if isinstance(flags_val, (list, tuple, set)):
        return len(flags_val) > 0
    if isinstance(flags_val, str):
        cleaned = flags_val.strip()
        return cleaned not in ("", "[]", "()")
    return False


def combine_risk_score(
    rule_output: pd.DataFrame,
    anomaly_output: pd.DataFrame,
    *,
    config: RiskScoreConfig | dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Combine Module 2 ``combine_screens()`` output and Module 3 ``score_anomalies()`` output.

    Independent of ``rule_screens`` internals — consumes only its output DataFrame
    with columns ``[tender_id, flags_triggered, combined_rule_score, combined_reason]``.

    Returns a DataFrame with columns:
    ``[tender_id, risk_score, risk_level, combined_reason]``.
    The resolved cutoffs are also stored on ``result.attrs["medium_cutoff"]``
    and ``result.attrs["high_cutoff"]`` for transparency/auditing.
    """
    if config is None:
        cfg = RiskScoreConfig()
    elif isinstance(config, RiskScoreConfig):
        cfg = config
    elif isinstance(config, dict):
        cfg = RiskScoreConfig(**config)
    else:
        raise TypeError(f"Expected RiskScoreConfig, dict, or None; got {type(config).__name__}")

    if cfg.combination_method not in ("max", "weighted"):
        raise ValueError(
            f"combination_method must be 'max' or 'weighted'; got {cfg.combination_method!r}"
        )

    r_df = rule_output.copy()
    a_df = anomaly_output.copy()
    r_df["tender_id"] = r_df["tender_id"].astype(str)
    a_df["tender_id"] = a_df["tender_id"].astype(str)

    merged = r_df.merge(a_df, on="tender_id", how="inner")
    w_sum = cfg.rule_weight + cfg.anomaly_weight
    if w_sum <= 0:
        raise ValueError("rule_weight + anomaly_weight must be positive.")
    w_rule = cfg.rule_weight / w_sum
    w_anom = cfg.anomaly_weight / w_sum

    raw_rule_100 = merged["combined_rule_score"].to_numpy(dtype=float) * 100.0
    raw_anom = merged["anomaly_score"].to_numpy(dtype=float)
    has_rule_flag = np.array(
        [_has_rule_flags(v) for v in merged["flags_triggered"]], dtype=bool
    )
    is_anom = merged["is_anomaly"].astype(bool).to_numpy()
    any_flagged = has_rule_flag | is_anom

    # 1. Determine medium_cutoff (empirical unsupervised boundary or fixed)
    if cfg.use_empirical_cutoffs and np.any(~any_flagged):
        if cfg.combination_method == "max":
            unflagged_base = np.maximum(raw_rule_100[~any_flagged], raw_anom[~any_flagged])
        else:
            unflagged_base = (
                w_rule * raw_rule_100[~any_flagged] + w_anom * raw_anom[~any_flagged]
            )
        medium_cutoff = round(
            float(
                np.clip(
                    np.percentile(unflagged_base, cfg.unflagged_cutoff_percentile) + 0.5,
                    20.0,
                    65.0,
                )
            ),
            2,
        )
    else:
        medium_cutoff = float(cfg.fixed_medium_cutoff)

    # 2. Apply consistent numeric score floor to flagged inputs before combining
    eff_rule = np.where(
        has_rule_flag,
        np.minimum(100.0, np.maximum(raw_rule_100, medium_cutoff + 0.5 * raw_rule_100)),
        raw_rule_100,
    )
    eff_anom = np.where(
        is_anom,
        np.maximum(raw_anom, medium_cutoff),
        raw_anom,
    )

    if cfg.combination_method == "max":
        combined_scores = np.maximum(eff_rule, eff_anom)
    else:
        combined_scores = w_rule * eff_rule + w_anom * eff_anom
        combined_scores = np.where(
            any_flagged, np.maximum(combined_scores, medium_cutoff), combined_scores
        )

    combined_scores = np.round(np.clip(combined_scores, 0.0, 100.0), 2)

    # 3. Determine high_cutoff (empirical upper percentile or fixed)
    if cfg.use_empirical_cutoffs and len(combined_scores) > 0:
        emp_high = float(np.percentile(combined_scores, cfg.high_percentile))
        high_cutoff = round(min(95.0, max(medium_cutoff + 10.0, emp_high)), 2)
    else:
        high_cutoff = float(cfg.fixed_high_cutoff)

    # 4. Assemble output DataFrame with consistent risk_level and reasons
    rows: list[dict[str, Any]] = []
    for idx, row in enumerate(merged.itertuples(index=False)):
        risk_score = float(combined_scores[idx])
        risk_level = _bucket_risk_level(risk_score, medium_cutoff, high_cutoff)
        anom_score = float(row.anomaly_score)
        anom_pct = float(row.anomaly_percentile)

        reasons: list[str] = []
        rule_reason = (
            str(row.combined_reason).strip() if pd.notna(row.combined_reason) else ""
        )
        if rule_reason:
            reasons.append(rule_reason)

        if bool(is_anom[idx]) or anom_pct >= cfg.anomaly_reason_percentile:
            drivers = (
                str(row.top_anomaly_features).strip()
                if hasattr(row, "top_anomaly_features")
                and pd.notna(row.top_anomaly_features)
                else ""
            )
            driver_suffix = f"; top drivers: {drivers}" if drivers else ""
            reasons.append(
                f"[isolation_forest] Unsupervised anomaly score {anom_score:.1f}/100 "
                f"({anom_pct:.0f}th percentile{driver_suffix})."
            )

        rows.append(
            {
                "tender_id": str(row.tender_id),
                "risk_score": risk_score,
                "risk_level": risk_level,
                "combined_reason": " | ".join(reasons),
            }
        )

    result = pd.DataFrame(rows, columns=list(RISK_OUTPUT_COLUMNS))
    result.attrs["medium_cutoff"] = medium_cutoff
    result.attrs["high_cutoff"] = high_cutoff
    return result
