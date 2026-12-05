"""Benford's Law & Round-Number Forensic Audit for TenderGuard.

Evaluates leading-digit (1-9) distributions and round-number pricing shares
across predicted ``Flagged`` (Medium/High) vs. ``Low``-risk bid cohorts.
Strictly label-free: uses only predicted ``risk_level``, never ``labels.csv``.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

BENFORD_EXPECTED_PCT: dict[int, float] = {
    d: round(math.log10(1.0 + 1.0 / d) * 100.0, 2) for d in range(1, 10)
}
BENFORD_EXPECTED_PROP: dict[int, float] = {
    d: math.log10(1.0 + 1.0 / d) for d in range(1, 10)
}


def _nigrini_conformity(mad: float) -> str:
    """Classify Benford Mean Absolute Deviation per Nigrini (2012) first-digit thresholds."""
    if mad < 0.006:
        return "Close Conformity"
    if mad < 0.012:
        return "Acceptable Conformity"
    if mad < 0.015:
        return "Marginally Acceptable"
    return "Nonconformity"


def _first_significant_digit(value: float) -> int | None:
    """Return leading significant digit 1..9 for any finite positive float."""
    if not math.isfinite(value) or value <= 0.0:
        return None
    first_char = f"{value:.12e}"[0]
    if "1" <= first_char <= "9":
        return int(first_char)
    return None


def _analyze_cohort(prices: np.ndarray) -> dict[str, Any]:
    """Compute Benford per-digit stats, MAD, Pearson chi-square, and Nigrini label."""
    counts = {d: 0 for d in range(1, 10)}
    total = 0
    for val in prices:
        d = _first_significant_digit(float(val))
        if d is not None:
            counts[d] += 1
            total += 1

    digits_out: list[dict[str, Any]] = []
    abs_diffs: list[float] = []
    chi_sq = 0.0

    for d in range(1, 10):
        exp_prop = BENFORD_EXPECTED_PROP[d]
        exp_pct = BENFORD_EXPECTED_PCT[d]
        obs_cnt = counts[d]
        obs_prop = (obs_cnt / total) if total > 0 else 0.0
        obs_pct = round(obs_prop * 100.0, 2)
        dev_pct = round(obs_pct - exp_pct, 2)

        abs_diffs.append(abs(obs_prop - exp_prop))
        if total > 0:
            exp_cnt = total * exp_prop
            if exp_cnt > 0.0:
                chi_sq += ((obs_cnt - exp_cnt) ** 2) / exp_cnt

        digits_out.append(
            {
                "digit": d,
                "expected_pct": exp_pct,
                "observed_pct": obs_pct,
                "count": int(obs_cnt),
                "deviation_pct": dev_pct,
            }
        )

    mad = round(float(sum(abs_diffs) / 9.0), 5) if total > 0 else 0.0
    conformity = _nigrini_conformity(mad) if total > 0 else "Insufficient Data"

    return {
        "total_bids": int(total),
        "mad": mad,
        "chi_square": round(float(chi_sq), 3),
        "df": 8,
        "conformity": conformity,
        "digits": digits_out,
    }


def _round_number_stats(prices: np.ndarray, divisor: int) -> tuple[int, float]:
    """Count and percentage of exact integer multiples of ``divisor``."""
    valid = prices[np.isfinite(prices) & (prices > 0.0)]
    n = int(len(valid))
    if n == 0:
        return 0, 0.0
    nearest_int = np.rint(valid)
    is_int_like = np.abs(valid - nearest_int) < 1e-6
    is_div = is_int_like & ((nearest_int.astype(np.int64) % divisor) == 0)
    cnt = int(is_div.sum())
    pct = round((cnt / n) * 100.0, 2)
    return cnt, pct


def compute_benford_analysis(
    bids_df: pd.DataFrame,
    combined_risk_df: pd.DataFrame,
) -> dict[str, Any]:
    """Compute Benford's Law & Round-Number Forensic Audit across predicted risk cohorts.

    Parameters
    ----------
    bids_df:
        Visible bids table containing ``tender_id`` and ``quoted_price``.
    combined_risk_df:
        Module 3 combined risk table containing ``tender_id`` and predicted
        ``risk_level`` (``High`` / ``Medium`` / ``Low``). Never reads ``labels.csv``.
    """
    if bids_df.empty:
        empty_cohort = _analyze_cohort(np.array([], dtype=float))
        return {
            "all_bids": empty_cohort,
            "flagged_bids": empty_cohort,
            "low_risk_bids": empty_cohort,
            "round_number_audit": {
                "divisible_by_1000": {
                    "all_pct": 0.0,
                    "flagged_pct": 0.0,
                    "low_risk_pct": 0.0,
                    "flagged_count": 0,
                    "low_risk_count": 0,
                },
                "divisible_by_10000": {
                    "all_pct": 0.0,
                    "flagged_pct": 0.0,
                    "low_risk_pct": 0.0,
                    "flagged_count": 0,
                    "low_risk_count": 0,
                },
            },
            "plain_english_interpretation": (
                "No bid price data available to run Benford's Law forensic analysis."
            ),
        }

    bdf = bids_df[["tender_id", "quoted_price"]].copy()
    bdf["tender_id"] = bdf["tender_id"].astype(str)
    bdf["quoted_price"] = pd.to_numeric(bdf["quoted_price"], errors="coerce")

    rdf = combined_risk_df[["tender_id", "risk_level"]].copy()
    rdf["tender_id"] = rdf["tender_id"].astype(str)
    merged = bdf.merge(rdf, on="tender_id", how="left")
    merged["risk_level"] = merged["risk_level"].fillna("Low").astype(str)

    all_prices = merged["quoted_price"].to_numpy(dtype=float)
    flagged_prices = merged.loc[
        merged["risk_level"].isin(["Medium", "High"]), "quoted_price"
    ].to_numpy(dtype=float)
    low_prices = merged.loc[
        merged["risk_level"] == "Low", "quoted_price"
    ].to_numpy(dtype=float)

    all_cohort = _analyze_cohort(all_prices)
    flagged_cohort = _analyze_cohort(flagged_prices)
    low_cohort = _analyze_cohort(low_prices)

    _, all_1k_pct = _round_number_stats(all_prices, 1000)
    flg_1k_cnt, flg_1k_pct = _round_number_stats(flagged_prices, 1000)
    low_1k_cnt, low_1k_pct = _round_number_stats(low_prices, 1000)

    _, all_10k_pct = _round_number_stats(all_prices, 10000)
    flg_10k_cnt, flg_10k_pct = _round_number_stats(flagged_prices, 10000)
    low_10k_cnt, low_10k_pct = _round_number_stats(low_prices, 10000)

    # Plain-English interpretation
    flg_mad = flagged_cohort["mad"]
    low_mad = low_cohort["mad"]
    if flg_mad > low_mad + 0.002:
        benford_sentence = (
            f"Flagged tenders deviate more strongly from Benford's Law "
            f"(MAD={flg_mad:.4f}, {flagged_cohort['conformity']}) than Low-risk tenders "
            f"(MAD={low_mad:.4f}, {low_cohort['conformity']})."
        )
    else:
        benford_sentence = (
            f"Flagged tenders (MAD={flg_mad:.4f}, {flagged_cohort['conformity']}) and "
            f"Low-risk tenders (MAD={low_mad:.4f}, {low_cohort['conformity']}) show "
            f"comparable leading-digit distributions."
        )

    if flg_1k_pct > low_1k_pct + 0.5:
        round_sentence = (
            f" Round-number pricing (divisible by 1,000) is elevated in flagged bids "
            f"({flg_1k_pct:.1f}% vs. {low_1k_pct:.1f}% in Low-risk bids)."
        )
    else:
        round_sentence = (
            f" Round-number pricing (divisible by 1,000) is similar across cohorts "
            f"({flg_1k_pct:.1f}% flagged vs. {low_1k_pct:.1f}% Low-risk)."
        )

    return {
        "all_bids": all_cohort,
        "flagged_bids": flagged_cohort,
        "low_risk_bids": low_cohort,
        "round_number_audit": {
            "divisible_by_1000": {
                "all_pct": all_1k_pct,
                "flagged_pct": flg_1k_pct,
                "low_risk_pct": low_1k_pct,
                "flagged_count": flg_1k_cnt,
                "low_risk_count": low_1k_cnt,
            },
            "divisible_by_10000": {
                "all_pct": all_10k_pct,
                "flagged_pct": flg_10k_pct,
                "low_risk_pct": low_10k_pct,
                "flagged_count": flg_10k_cnt,
                "low_risk_count": low_10k_cnt,
            },
        },
        "plain_english_interpretation": benford_sentence + round_sentence,
    }
