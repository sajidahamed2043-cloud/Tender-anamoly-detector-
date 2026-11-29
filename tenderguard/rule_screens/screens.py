"""Independent rule-based red-flag screens and combiner for TenderGuard Module 2."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd

from tenderguard.rule_screens.config import RuleScreenConfig

SCREEN_OUTPUT_COLUMNS: tuple[str, ...] = (
    "tender_id",
    "flagged",
    "score",
    "reason",
)

COMBINED_OUTPUT_COLUMNS: tuple[str, ...] = (
    "tender_id",
    "flags_triggered",
    "combined_rule_score",
    "combined_reason",
)

SCREEN_NAMES: tuple[str, ...] = (
    "repeated_bidder_pairs",
    "rotating_winners",
    "cover_bid_clustering",
    "price_close_to_estimate",
)


def _resolve_config(
    config: RuleScreenConfig | dict[str, Any] | None,
) -> RuleScreenConfig:
    if config is None:
        return RuleScreenConfig()
    if isinstance(config, RuleScreenConfig):
        return config
    if isinstance(config, dict):
        return RuleScreenConfig.from_dict(config)
    raise TypeError(f"Expected RuleScreenConfig, dict, or None; got {type(config).__name__}")


def _compute_pair_cooccurrences(
    bids_df: pd.DataFrame,
) -> tuple[Counter[tuple[str, str]], dict[str, list[str]]]:
    """Return pairwise vendor co-occurrence counts and per-tender bidder lists."""
    tender_bidders: dict[str, list[str]] = {}
    pair_counts: Counter[tuple[str, str]] = Counter()

    for tid, group in bids_df.groupby("tender_id", sort=False):
        bidders = sorted(set(group["bidder_id"].astype(str).tolist()))
        tender_bidders[str(tid)] = bidders
        for u, v in combinations(bidders, 2):
            pair_counts[(u, v)] += 1

    return pair_counts, tender_bidders


def repeated_bidder_pairs(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    *,
    config: RuleScreenConfig | dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Screen 1: Flag tenders where a bidder pair co-appears unusually often.

    The cutoff is derived from the empirical co-occurrence distribution across
    all observed vendor pairs in ``bids_df`` (top percentile).
    """
    del vendors_df  # Accepted for uniform screen signature
    cfg = _resolve_config(config)

    pair_counts, tender_bidders = _compute_pair_cooccurrences(bids_df)
    all_counts = np.array(list(pair_counts.values()), dtype=float)

    if len(all_counts) == 0:
        return pd.DataFrame(
            {
                "tender_id": tenders_df["tender_id"].astype(str),
                "flagged": False,
                "score": 0.0,
                "reason": "",
            }
        )

    pct_cutoff = float(np.percentile(all_counts, cfg.pair_cooccurrence_percentile))
    z_cutoff = float(np.mean(all_counts) + cfg.pair_z_threshold * np.std(all_counts))
    cutoff = max(float(cfg.min_pair_cooccurrences), pct_cutoff, z_cutoff)
    max_observed = float(np.max(all_counts))
    median_observed = float(np.median(all_counts))
    upper_scale = max(max_observed - cutoff, 1.0)
    lower_scale = max(cutoff - median_observed, 1.0)

    rows: list[dict[str, Any]] = []
    for tid in tenders_df["tender_id"].astype(str):
        bidders = tender_bidders.get(tid, [])
        if len(bidders) < 2:
            rows.append({"tender_id": tid, "flagged": False, "score": 0.0, "reason": ""})
            continue

        pairs = list(combinations(bidders, 2))
        scored_pairs = [(pair_counts[p], p) for p in pairs]
        scored_pairs.sort(key=lambda item: item[0], reverse=True)
        top_count, top_pair = scored_pairs[0]
        high_pairs = [item for item in scored_pairs if item[0] > cutoff]

        flagged = len(high_pairs) > 0
        if flagged:
            score = 0.5 + 0.5 * min(1.0, (top_count - cutoff) / upper_scale)
            reason = (
                f"Bidders {top_pair[0]} and {top_pair[1]} co-appeared in "
                f"{top_count} tenders (above {cfg.pair_cooccurrence_percentile:.0f}th-"
                f"percentile cutoff of {cutoff:.1f}; {len(high_pairs)} repeated pair(s) "
                f"in this tender)."
            )
        else:
            score = 0.5 * max(0.0, min(1.0, (top_count - median_observed) / lower_scale))
            reason = ""

        rows.append(
            {
                "tender_id": tid,
                "flagged": flagged,
                "score": round(float(score), 4),
                "reason": reason,
            }
        )

    return pd.DataFrame(rows, columns=list(SCREEN_OUTPUT_COLUMNS))


def _rotation_regularity_stat(winners: list[str], group_size: int) -> tuple[float, float, float, float]:
    """Compute rotation regularity statistics for a chronological winner sequence.

    Returns ``(combined_stat, period_k_match, window_uniqueness, no_repeat_rate)``.
    """
    n = len(winners)
    if n < 2 or group_size < 2:
        return 0.0, 0.0, 0.0, 0.0

    # 1. Consecutive non-repeat rate
    no_repeats = sum(1 for i in range(1, n) if winners[i] != winners[i - 1])
    no_repeat_rate = no_repeats / (n - 1)

    # 2. Sliding window uniqueness over windows of length k = min(group_size, n)
    w_len = min(group_size, n)
    n_windows = n - w_len + 1
    window_uniqueness = float(
        np.mean([len(set(winners[i : i + w_len])) / w_len for i in range(n_windows)])
    )

    # 3. Exact period-k match rate (w_t == w_{t-k})
    if n > group_size:
        matches = sum(
            1 for i in range(group_size, n) if winners[i] == winners[i - group_size]
        )
        period_k_match = matches / (n - group_size)
        combined = 0.45 * period_k_match + 0.35 * window_uniqueness + 0.20 * no_repeat_rate
    else:
        period_k_match = 0.0
        combined = 0.65 * window_uniqueness + 0.35 * no_repeat_rate

    return combined, period_k_match, window_uniqueness, no_repeat_rate


def _find_cooccurrence_cliques(
    pair_counts: Counter[tuple[str, str]],
    cutoff: float,
    min_group_size: int,
) -> list[set[str]]:
    """Find maximal cliques of size >= min_group_size in the high-cooccurrence graph.

    Using maximal cliques (Bron-Kerbosch with pivoting) rather than connected
    components prevents accidental bridge edges from merging unrelated groups.
    """
    adj: dict[str, set[str]] = defaultdict(set)
    for (u, v), count in pair_counts.items():
        if count > cutoff:
            adj[u].add(v)
            adj[v].add(u)

    cliques: list[set[str]] = []

    def _bron_kerbosch(r: set[str], p: set[str], x: set[str]) -> None:
        if not p and not x:
            if len(r) >= min_group_size:
                cliques.append(set(r))
            return
        union_px = p | x
        pivot = max(union_px, key=lambda node: len(adj[node] & p))
        for v in sorted(p - adj[pivot]):
            _bron_kerbosch(r | {v}, p & adj[v], x & adj[v])
            p = p - {v}
            x = x | {v}

    if adj:
        _bron_kerbosch(set(), set(adj.keys()), set())

    return cliques


def rotating_winners(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    *,
    config: RuleScreenConfig | dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Screen 2: Flag tenders belonging to a recurring group with rotating winners.

    Identifies recurring vendor groups via the empirical pair co-occurrence
    distribution, then runs a chronological permutation test on each group's
    winner sequence to distinguish regular rotation from random winning.
    """
    del vendors_df  # Accepted for uniform screen signature
    cfg = _resolve_config(config)

    pair_counts, tender_bidders = _compute_pair_cooccurrences(bids_df)
    all_counts = np.array(list(pair_counts.values()), dtype=float)

    if len(all_counts) == 0:
        return pd.DataFrame(
            {
                "tender_id": tenders_df["tender_id"].astype(str),
                "flagged": False,
                "score": 0.0,
                "reason": "",
            }
        )

    pct_cutoff = float(np.percentile(all_counts, cfg.rotation_pair_percentile))
    z_cutoff = float(np.mean(all_counts) + cfg.rotation_pair_z_threshold * np.std(all_counts))
    cutoff = max(float(cfg.min_pair_cooccurrences), pct_cutoff, z_cutoff)
    components = _find_cooccurrence_cliques(
        pair_counts, cutoff, cfg.rotation_min_group_size
    )

    # Map tender_id -> published_date and winner bidder_id
    pub_dates = dict(
        zip(tenders_df["tender_id"].astype(str), tenders_df["published_date"].astype(str))
    )
    winners_df = bids_df.loc[bids_df["is_winner"].astype(bool), ["tender_id", "bidder_id"]]
    tender_winner = dict(
        zip(winners_df["tender_id"].astype(str), winners_df["bidder_id"].astype(str))
    )

    rng = np.random.default_rng(cfg.rotation_seed)
    tender_hits: dict[str, tuple[float, str]] = {}

    for comp in components:
        group_size = len(comp)
        # Find tenders where the full recurring group participates together
        shared_tids = [
            tid
            for tid, bidders in tender_bidders.items()
            if comp.issubset(bidders) and tender_winner.get(tid) in comp
        ]
        if len(shared_tids) < max(cfg.rotation_min_shared_tenders, group_size):
            continue

        shared_tids.sort(key=lambda tid: (pub_dates.get(tid, ""), tid))
        winner_seq = [tender_winner[tid] for tid in shared_tids]

        obs_stat, period_match, win_uniq, no_rep = _rotation_regularity_stat(
            winner_seq, group_size
        )

        # Monte Carlo permutation test against random winner order
        perm_ge = 0
        arr = np.array(winner_seq, dtype=object)
        for _ in range(cfg.rotation_n_permutations):
            shuffled = rng.permutation(arr).tolist()
            perm_stat, _, _, _ = _rotation_regularity_stat(shuffled, group_size)
            if perm_stat >= obs_stat - 1e-12:
                perm_ge += 1
        p_value = (perm_ge + 1) / (cfg.rotation_n_permutations + 1)

        if p_value <= cfg.rotation_alpha:
            score = float(np.clip(obs_stat * (1.0 - p_value), 0.5, 1.0))
            group_label = ", ".join(sorted(comp))
            reason = (
                f"Recurring group of {group_size} vendors ({group_label}) shared "
                f"{len(shared_tids)} tenders with regular winner rotation "
                f"(period-{group_size} match={period_match:.0%}, window uniqueness="
                f"{win_uniq:.0%}, permutation p={p_value:.4f} <= {cfg.rotation_alpha})."
            )
            for tid in shared_tids:
                prev = tender_hits.get(tid)
                if prev is None or score > prev[0]:
                    tender_hits[tid] = (score, reason)

    rows: list[dict[str, Any]] = []
    for tid in tenders_df["tender_id"].astype(str):
        hit = tender_hits.get(tid)
        if hit is not None:
            rows.append(
                {
                    "tender_id": tid,
                    "flagged": True,
                    "score": round(hit[0], 4),
                    "reason": hit[1],
                }
            )
        else:
            rows.append(
                {
                    "tender_id": tid,
                    "flagged": False,
                    "score": 0.0,
                    "reason": "",
                }
            )

    return pd.DataFrame(rows, columns=list(SCREEN_OUTPUT_COLUMNS))


def cover_bid_clustering(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    *,
    config: RuleScreenConfig | dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Screen 3: Flag tenders where losing bids cluster unusually tightly above winner.

    Computes the relative price spread ``(max_bid - min_bid) / min_bid`` per tender,
    log-transforms it, and flags left-tail outliers using robust median / MAD
    statistics derived from the dataset itself.
    """
    del vendors_df  # Accepted for uniform screen signature
    cfg = _resolve_config(config)

    spread_by_tender: dict[str, float] = {}
    for tid, group in bids_df.groupby("tender_id", sort=False):
        prices = np.sort(group["quoted_price"].to_numpy(dtype=float))
        if len(prices) < 2 or prices[0] <= 0:
            continue
        spread_by_tender[str(tid)] = float((prices[-1] - prices[0]) / prices[0])

    if not spread_by_tender:
        return pd.DataFrame(
            {
                "tender_id": tenders_df["tender_id"].astype(str),
                "flagged": False,
                "score": 0.0,
                "reason": "",
            }
        )

    spreads = np.array(list(spread_by_tender.values()), dtype=float)
    eps = 1e-9
    log_spreads = np.log(spreads + eps)
    median_log = float(np.median(log_spreads))
    mad_log = float(1.4826 * np.median(np.abs(log_spreads - median_log)))
    if mad_log < 1e-9:
        mad_log = float(np.std(log_spreads)) or 1.0

    median_spread_pct = float(np.median(spreads)) * 100.0
    z_thresh = float(cfg.cover_robust_z_threshold)

    rows: list[dict[str, Any]] = []
    for tid in tenders_df["tender_id"].astype(str):
        rel_spread = spread_by_tender.get(tid)
        if rel_spread is None:
            rows.append({"tender_id": tid, "flagged": False, "score": 0.0, "reason": ""})
            continue

        z = (median_log - float(np.log(rel_spread + eps))) / mad_log
        flagged = z >= z_thresh
        # Smoothly map z into [0, 1] with z == z_thresh -> 0.5
        score = float(1.0 / (1.0 + np.exp(-(z - z_thresh))))

        if flagged:
            reason = (
                f"All losing bids cluster within {rel_spread * 100:.2f}% above the "
                f"winning bid (dataset median spread is {median_spread_pct:.2f}%; "
                f"robust z={z:.2f} >= {z_thresh:.1f})."
            )
        else:
            reason = ""

        rows.append(
            {
                "tender_id": tid,
                "flagged": flagged,
                "score": round(score, 4),
                "reason": reason,
            }
        )

    return pd.DataFrame(rows, columns=list(SCREEN_OUTPUT_COLUMNS))


def price_close_to_estimate(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    *,
    config: RuleScreenConfig | dict[str, Any] | None = None,
) -> pd.DataFrame:
    """Screen 4: Flag tenders where winning price is unusually close to estimated_cost.

    Computes ``|winning_price - estimated_cost| / estimated_cost`` for all tenders
    and flags the lower tail below the dataset's empirical percentile cutoff.
    """
    del vendors_df  # Accepted for uniform screen signature
    cfg = _resolve_config(config)

    winners = bids_df.loc[bids_df["is_winner"].astype(bool), ["tender_id", "quoted_price"]].copy()
    winners["tender_id"] = winners["tender_id"].astype(str)
    merged = tenders_df[["tender_id", "estimated_cost"]].copy()
    merged["tender_id"] = merged["tender_id"].astype(str)
    merged = merged.merge(winners, on="tender_id", how="left")

    valid_mask = merged["quoted_price"].notna() & (merged["estimated_cost"] > 0)
    if not bool(valid_mask.any()):
        return pd.DataFrame(
            {
                "tender_id": tenders_df["tender_id"].astype(str),
                "flagged": False,
                "score": 0.0,
                "reason": "",
            }
        )

    abs_devs = np.abs(
        merged.loc[valid_mask, "quoted_price"].to_numpy(dtype=float)
        - merged.loc[valid_mask, "estimated_cost"].to_numpy(dtype=float)
    ) / merged.loc[valid_mask, "estimated_cost"].to_numpy(dtype=float)

    cutoff = float(np.percentile(abs_devs, cfg.estimate_close_percentile))
    median_dev = float(np.median(abs_devs))
    dev_scale = max(median_dev - cutoff, 1e-6)

    rows: list[dict[str, Any]] = []
    for row in merged.itertuples(index=False):
        tid = str(row.tender_id)
        if pd.isna(row.quoted_price) or float(row.estimated_cost) <= 0:
            rows.append({"tender_id": tid, "flagged": False, "score": 0.0, "reason": ""})
            continue

        win_price = float(row.quoted_price)
        est_cost = float(row.estimated_cost)
        dev = abs(win_price - est_cost) / est_cost
        flagged = dev <= cutoff

        if flagged:
            denom = max(cutoff, 1e-9)
            score = 0.5 + 0.5 * (1.0 - min(1.0, dev / denom))
            reason = (
                f"Winning bid ({win_price:,.2f}) is within {dev * 100:.2f}% of "
                f"estimated cost ({est_cost:,.0f}), below the dataset "
                f"{cfg.estimate_close_percentile:.0f}th-percentile cutoff of "
                f"{cutoff * 100:.2f}% (median deviation {median_dev * 100:.2f}%)."
            )
        else:
            score = 0.5 * max(0.0, 1.0 - min(1.0, (dev - cutoff) / dev_scale))
            reason = ""

        rows.append(
            {
                "tender_id": tid,
                "flagged": flagged,
                "score": round(float(score), 4),
                "reason": reason,
            }
        )

    return pd.DataFrame(rows, columns=list(SCREEN_OUTPUT_COLUMNS))


def combine_screens(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
    *,
    config: RuleScreenConfig | dict[str, Any] | None = None,
    screen_results: dict[str, pd.DataFrame] | None = None,
) -> pd.DataFrame:
    """Run (or accept precomputed) all 4 screens and combine into one per-tender table.

    Returns a DataFrame with columns:
    ``[tender_id, flags_triggered, combined_rule_score, combined_reason]``.
    """
    cfg = _resolve_config(config)

    if screen_results is None:
        screen_results = {
            "repeated_bidder_pairs": repeated_bidder_pairs(
                tenders_df, bids_df, vendors_df, config=cfg
            ),
            "rotating_winners": rotating_winners(
                tenders_df, bids_df, vendors_df, config=cfg
            ),
            "cover_bid_clustering": cover_bid_clustering(
                tenders_df, bids_df, vendors_df, config=cfg
            ),
            "price_close_to_estimate": price_close_to_estimate(
                tenders_df, bids_df, vendors_df, config=cfg
            ),
        }

    weights = {
        name: float(cfg.screen_weights.get(name, 1.0)) for name in SCREEN_NAMES
    }
    total_weight = sum(weights.values())
    if total_weight <= 0:
        raise ValueError("Sum of screen_weights must be positive.")

    indexed = {
        name: df.set_index("tender_id") for name, df in screen_results.items()
    }

    rows: list[dict[str, Any]] = []
    for tid in tenders_df["tender_id"].astype(str):
        flags_triggered: list[str] = []
        reasons: list[str] = []
        weighted_score = 0.0

        for name in SCREEN_NAMES:
            if name not in indexed:
                continue
            rec = indexed[name].loc[tid]
            score = float(rec["score"])
            weighted_score += weights[name] * score
            if bool(rec["flagged"]):
                flags_triggered.append(name)
                reason_text = str(rec["reason"]).strip()
                if reason_text:
                    reasons.append(f"[{name}] {reason_text}")

        rows.append(
            {
                "tender_id": tid,
                "flags_triggered": flags_triggered,
                "combined_rule_score": round(weighted_score / total_weight, 4),
                "combined_reason": " | ".join(reasons),
            }
        )

    return pd.DataFrame(rows, columns=list(COMBINED_OUTPUT_COLUMNS))
