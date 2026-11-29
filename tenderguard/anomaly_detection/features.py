"""Per-tender unsupervised feature engineering for TenderGuard Module 3.

Builds a strictly label-free numeric feature table from ``tenders_df``,
``bids_df``, and ``vendors_df``. Every feature is documented with its
procurement-audit rationale in ``FEATURE_DESCRIPTIONS``.
"""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd

FEATURE_DESCRIPTIONS: dict[str, str] = {
    "n_bidders": (
        "Number of unique bidders participating in the tender. Collusive rings "
        "often operate with small, fixed bidder counts compared to open competition."
    ),
    "price_cv": (
        "Coefficient of variation (std / mean) of quoted_price within the tender. "
        "Abnormally low dispersion indicates coordinated or cover bidding."
    ),
    "price_spread_ratio": (
        "Relative min-max bid spread (max_price - min_price) / min_price. "
        "Captures overall compression across all bids in the tender."
    ),
    "min_pairwise_price_diff": (
        "Minimum relative pairwise difference |price_i - price_j| / min(price_i, price_j) "
        "across all bidder pairs in the tender. Directly exposes identical or near-identical "
        "pricing (shared cost sheets / copy-pasted BoQs) even when global spread looks normal."
    ),
    "log_min_pairwise_price_diff": (
        "Base-10 logarithm of (min_pairwise_price_diff + 1e-6). Spreads out tiny "
        "near-zero pairwise gaps (0.0% to 0.1%) from normal gaps (1% to 10%) so "
        "axis-aligned Isolation Forest splits isolate identical_pricing cleanly."
    ),
    "second_vs_first_gap": (
        "Relative gap between rank-2 and rank-1 (winning) bids: (p_2 - p_1) / p_1. "
        "Unusually tiny gaps signal cover bidding or leaked winning prices; "
        "unusually large gaps can signal single-bidder dominance."
    ),
    "min_consecutive_gap_ratio": (
        "Smallest consecutive ranked price gap divided by the tender's mean consecutive gap. "
        "Near-zero values flag a tightly clustered pair/trio embedded inside an otherwise "
        "normally spaced bid distribution."
    ),
    "max_consecutive_gap_ratio": (
        "Largest consecutive ranked price gap divided by the tender's mean consecutive gap. "
        "Captures rank-ordering irregularities such as a cluster of cover bids separated "
        "from genuine outsiders."
    ),
    "win_to_estimate_ratio": (
        "Ratio of winning quoted_price to department estimated_cost. Collusive rings "
        "and bid rotation tend to sustain elevated winning prices at or above estimate."
    ),
    "abs_win_estimate_dev": (
        "Absolute relative deviation |winning_price - estimated_cost| / estimated_cost. "
        "Suspiciously small deviations suggest leakage of confidential cost estimates."
    ),
    "avg_bidder_cooccurrence": (
        "Average historical co-appearance count across all bidder pairs in the tender. "
        "Elevated values flag fixed rings and bid-rotation cliques."
    ),
    "max_bidder_cooccurrence": (
        "Maximum historical co-appearance count among any bidder pair in the tender. "
        "Flags repeated collusive pairs even when outsiders also participate."
    ),
    "avg_vendor_participation": (
        "Mean participation_count (from vendors_df) of the bidders in this tender. "
        "Captures atypical activity levels of dedicated ring vs. occasional vendors."
    ),
}

FEATURE_COLUMNS: tuple[str, ...] = tuple(FEATURE_DESCRIPTIONS.keys())


def build_feature_table(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
) -> pd.DataFrame:
    """Construct a label-free per-tender feature DataFrame for anomaly detection.

    Returns a DataFrame with ``tender_id`` followed by ``FEATURE_COLUMNS``,
    guaranteed free of NaN and infinite values.
    """
    # Precompute vendor participation lookup (fall back to bid counts if missing)
    if "participation_count" in vendors_df.columns:
        part_lookup = dict(
            zip(
                vendors_df["vendor_id"].astype(str),
                vendors_df["participation_count"].astype(float),
            )
        )
    else:
        counts = bids_df.groupby("bidder_id").size()
        part_lookup = {str(k): float(v) for k, v in counts.items()}

    # Precompute historical pairwise bidder co-occurrence across all tenders
    pair_counts: Counter[tuple[str, str]] = Counter()
    bids_by_tender: dict[str, pd.DataFrame] = {}
    for tid, group in bids_df.groupby("tender_id", sort=False):
        tid_str = str(tid)
        bids_by_tender[tid_str] = group
        bidders = sorted(set(group["bidder_id"].astype(str).tolist()))
        for u, v in combinations(bidders, 2):
            pair_counts[(u, v)] += 1

    rows: list[dict[str, Any]] = []
    for row in tenders_df.itertuples(index=False):
        tid = str(row.tender_id)
        est_cost = float(row.estimated_cost)
        est_safe = est_cost if est_cost > 0 else 1.0

        group = bids_by_tender.get(tid)
        if group is None or len(group) == 0:
            rows.append({"tender_id": tid, **{col: 0.0 for col in FEATURE_COLUMNS}})
            continue

        prices = np.sort(group["quoted_price"].to_numpy(dtype=float))
        bidders = sorted(set(group["bidder_id"].astype(str).tolist()))
        n_bidders = len(prices)

        mean_p = float(np.mean(prices))
        std_p = float(np.std(prices, ddof=0))
        min_p = float(prices[0])
        max_p = float(prices[-1])

        price_cv = std_p / mean_p if mean_p > 0 else 0.0
        price_spread_ratio = (max_p - min_p) / min_p if min_p > 0 else 0.0

        if n_bidders >= 2:
            consec_diffs = np.diff(prices)
            # Because prices are sorted ascending, the minimum pairwise relative
            # difference is always achieved by an adjacent sorted pair.
            denom_pairs = np.maximum(prices[:-1], 1e-9)
            min_pair_diff = float(np.min(consec_diffs / denom_pairs))
            second_vs_first = float(consec_diffs[0] / max(prices[0], 1e-9))

            mean_gap = float(np.mean(consec_diffs))
            if mean_gap > 1e-9:
                min_consec_ratio = float(np.min(consec_diffs) / mean_gap)
                max_consec_ratio = float(np.max(consec_diffs) / mean_gap)
            else:
                min_consec_ratio = 0.0
                max_consec_ratio = 1.0
        else:
            min_pair_diff = 0.0
            second_vs_first = 0.0
            min_consec_ratio = 1.0
            max_consec_ratio = 1.0

        log_min_pair_diff = float(np.log10(max(min_pair_diff, 0.0) + 1e-6))

        # Winning price vs estimated cost
        winners = group.loc[group["is_winner"].astype(bool), "quoted_price"]
        win_price = float(winners.iloc[0]) if len(winners) > 0 else min_p
        win_to_estimate = win_price / est_safe
        abs_win_dev = abs(win_price - est_safe) / est_safe

        # Vendor-level aggregates
        pairs = list(combinations(bidders, 2))
        if pairs:
            co_vals = [float(pair_counts[p]) for p in pairs]
            avg_co = float(np.mean(co_vals))
            max_co = float(np.max(co_vals))
        else:
            avg_co = 0.0
            max_co = 0.0

        part_vals = [part_lookup.get(b, 0.0) for b in bidders]
        avg_part = float(np.mean(part_vals)) if part_vals else 0.0

        rows.append(
            {
                "tender_id": tid,
                "n_bidders": float(n_bidders),
                "price_cv": price_cv,
                "price_spread_ratio": price_spread_ratio,
                "min_pairwise_price_diff": min_pair_diff,
                "log_min_pairwise_price_diff": log_min_pair_diff,
                "second_vs_first_gap": second_vs_first,
                "min_consecutive_gap_ratio": min_consec_ratio,
                "max_consecutive_gap_ratio": max_consec_ratio,
                "win_to_estimate_ratio": win_to_estimate,
                "abs_win_estimate_dev": abs_win_dev,
                "avg_bidder_cooccurrence": avg_co,
                "max_bidder_cooccurrence": max_co,
                "avg_vendor_participation": avg_part,
            }
        )

    df = pd.DataFrame(rows, columns=["tender_id", *FEATURE_COLUMNS])
    # Defensive sanitization against any unexpected NaN / inf
    num_cols = list(FEATURE_COLUMNS)
    df[num_cols] = df[num_cols].replace([np.inf, -np.inf], np.nan).fillna(0.0)
    return df
