"""Unsupervised Estimated Public Overcharge (Fiscal Impact Estimator).

Computes per-tender estimated overcharge against an empirical competitive
baseline derived strictly from predicted ``Low``-risk tenders (never ``labels.csv``).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

MIN_BASELINE_GROUP_SIZE: int = 5

FISCAL_COLUMNS: tuple[str, ...] = (
    "tender_id",
    "win_price",
    "expected_win_price",
    "estimated_overcharge",
    "overcharge_pct",
    "baseline_ratio",
    "baseline_scope",
)


def estimate_fiscal_impact(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    combined_risk_df: pd.DataFrame,
    *,
    min_group_size: int = MIN_BASELINE_GROUP_SIZE,
) -> pd.DataFrame:
    """Estimate potential public overcharge per tender using Low-risk empirical baselines.

    Parameters
    ----------
    tenders_df:
        Visible tenders table containing ``tender_id``, ``category``, ``district``,
        and ``estimated_cost``.
    bids_df:
        Visible bids table containing ``tender_id``, ``quoted_price``, and
        optionally ``is_winner``.
    combined_risk_df:
        Module 3 combined risk output containing ``tender_id`` and predicted
        ``risk_level`` (``High`` / ``Medium`` / ``Low``). Never uses ``labels.csv``.
    min_group_size:
        Minimum number of ``Low``-risk tenders required to use a ``(category, district)``
        or ``category`` median baseline (default ``5``).

    Returns
    -------
    pd.DataFrame
        One row per tender with columns ``FISCAL_COLUMNS``.
    """
    if tenders_df.empty:
        return pd.DataFrame(columns=list(FISCAL_COLUMNS))

    tdf = tenders_df[["tender_id", "category", "district", "estimated_cost"]].copy()
    tdf["tender_id"] = tdf["tender_id"].astype(str)
    tdf["category"] = tdf["category"].astype(str)
    tdf["district"] = tdf["district"].astype(str)
    tdf["estimated_cost"] = pd.to_numeric(tdf["estimated_cost"], errors="coerce").fillna(0.0)

    # Identify winning bid price per tender (is_winner == True, fallback to min quoted_price)
    bdf = bids_df.copy()
    bdf["tender_id"] = bdf["tender_id"].astype(str)
    bdf["quoted_price"] = pd.to_numeric(bdf["quoted_price"], errors="coerce")

    min_all_bids = bdf.groupby("tender_id", sort=False)["quoted_price"].min()
    if "is_winner" in bdf.columns:
        win_mask = bdf["is_winner"].astype(bool)
        win_only = bdf.loc[win_mask].groupby("tender_id", sort=False)["quoted_price"].min()
        win_price_series = win_only.combine_first(min_all_bids)
    else:
        win_price_series = min_all_bids

    tdf["win_price"] = tdf["tender_id"].map(win_price_series)
    tdf["win_price"] = tdf["win_price"].fillna(tdf["estimated_cost"]).astype(float)

    tdf["win_to_estimate_ratio"] = np.where(
        tdf["estimated_cost"] > 0.0,
        tdf["win_price"] / tdf["estimated_cost"],
        1.0,
    )

    # Merge predicted risk_level (strictly unsupervised — never ground-truth labels)
    rdf = combined_risk_df[["tender_id", "risk_level"]].copy()
    rdf["tender_id"] = rdf["tender_id"].astype(str)
    tdf = tdf.merge(rdf, on="tender_id", how="left")
    tdf["risk_level"] = tdf["risk_level"].fillna("Low").astype(str)

    # Build competitive baseline ONLY from predicted Low-risk tenders
    low_df = tdf[
        (tdf["risk_level"] == "Low")
        & (tdf["estimated_cost"] > 0.0)
        & np.isfinite(tdf["win_to_estimate_ratio"])
    ]
    if low_df.empty:
        # Degenerate fallback if all tenders were flagged
        valid_all = tdf[(tdf["estimated_cost"] > 0.0) & np.isfinite(tdf["win_to_estimate_ratio"])]
        global_median = float(valid_all["win_to_estimate_ratio"].median()) if not valid_all.empty else 1.0
        cat_dist_medians: dict[tuple[str, str], float] = {}
        cat_medians: dict[str, float] = {}
    else:
        global_median = float(low_df["win_to_estimate_ratio"].median())

        cd_stats = low_df.groupby(["category", "district"], sort=False)[
            "win_to_estimate_ratio"
        ].agg(["count", "median"])
        cat_dist_medians = {
            (str(idx[0]), str(idx[1])): float(row["median"])
            for idx, row in cd_stats.iterrows()
            if int(row["count"]) >= min_group_size
        }

        c_stats = low_df.groupby("category", sort=False)[
            "win_to_estimate_ratio"
        ].agg(["count", "median"])
        cat_medians = {
            str(idx): float(row["median"])
            for idx, row in c_stats.iterrows()
            if int(row["count"]) >= min_group_size
        }

    records: list[dict[str, object]] = []
    for row in tdf.itertuples(index=False):
        cd_key = (str(row.category), str(row.district))
        c_key = str(row.category)
        if cd_key in cat_dist_medians:
            baseline_ratio = cat_dist_medians[cd_key]
            baseline_scope = "category+district"
        elif c_key in cat_medians:
            baseline_ratio = cat_medians[c_key]
            baseline_scope = "category"
        else:
            baseline_ratio = global_median
            baseline_scope = "global"

        est_cost = float(row.estimated_cost)
        win_price = round(float(row.win_price), 2)
        expected_win_price = round(est_cost * baseline_ratio, 2)
        raw_overcharge = win_price - expected_win_price
        estimated_overcharge = round(max(0.0, raw_overcharge), 2)
        if expected_win_price > 0.0 and raw_overcharge > 0.0:
            overcharge_pct = round((raw_overcharge / expected_win_price) * 100.0, 2)
        else:
            overcharge_pct = 0.0

        records.append(
            {
                "tender_id": str(row.tender_id),
                "win_price": win_price,
                "expected_win_price": expected_win_price,
                "estimated_overcharge": estimated_overcharge,
                "overcharge_pct": overcharge_pct,
                "baseline_ratio": round(float(baseline_ratio), 4),
                "baseline_scope": baseline_scope,
            }
        )

    return pd.DataFrame(records, columns=list(FISCAL_COLUMNS))
