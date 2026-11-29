"""Clean bid generation and collusion pattern injectors for TenderGuard Module 1."""

from __future__ import annotations

from typing import Any

import numpy as np


def _assign_ranks_and_build_rows(
    tender_id: str,
    bidder_prices: list[tuple[str, float]],
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    """Round prices, break exact ties randomly, and assign 1-based ranks."""
    rounded = [(bidder_id, round(float(price), 2)) for bidder_id, price in bidder_prices]
    # Random tie-breaker ensures vendor_id ordering never biases exact ties
    tie_breakers = rng.random(len(rounded))
    indexed = [
        (price, tie_breakers[idx], bidder_id)
        for idx, (bidder_id, price) in enumerate(rounded)
    ]
    indexed.sort(key=lambda item: (item[0], item[1]))

    rows: list[dict[str, Any]] = []
    for rank, (price, _, bidder_id) in enumerate(indexed, start=1):
        rows.append(
            {
                "tender_id": tender_id,
                "bidder_id": bidder_id,
                "quoted_price": price,
                "rank": rank,
                "is_winner": rank == 1,
            }
        )
    return rows


def _draw_clean_prices(
    estimated_cost: float,
    n_bidders: int,
    rng: np.random.Generator,
    mean_ratio: float = 1.0,
    std_ratio: float = 0.08,
    min_ratio: float = 0.75,
    max_ratio: float = 1.30,
    min_relative_gap: float = 0.002,
) -> np.ndarray:
    """Draw independent normal bid prices around estimated_cost.

    Guards against accidental near-identical ties (< min_relative_gap) so clean
    ground-truth tenders do not accidentally mimic the identical_pricing pattern.
    """
    low = estimated_cost * min_ratio
    high = estimated_cost * max_ratio

    for _ in range(15):
        prices = rng.normal(
            loc=estimated_cost * mean_ratio,
            scale=estimated_cost * std_ratio,
            size=n_bidders,
        )
        prices = np.clip(prices, low, high)
        sorted_p = np.sort(prices)
        if n_bidders < 2:
            return prices
        rel_gaps = np.diff(sorted_p) / np.maximum(sorted_p[:-1], 1.0)
        if float(np.min(rel_gaps)) >= min_relative_gap:
            return prices

    # Fallback: gently separate any remaining colliding pair
    order = np.argsort(prices)
    sorted_p = prices[order].copy()
    for i in range(1, len(sorted_p)):
        min_allowed = sorted_p[i - 1] * (1.0 + min_relative_gap)
        if sorted_p[i] < min_allowed:
            sorted_p[i] = min_allowed
    result = np.empty_like(sorted_p)
    result[order] = sorted_p
    return result


def generate_clean_bids(
    tender_id: str,
    estimated_cost: float,
    general_vendor_ids: list[str],
    min_bidders: int,
    max_bidders: int,
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    """Generate independent, competitive bids for a clean tender."""
    n_bidders = int(rng.integers(min_bidders, max_bidders + 1))
    chosen = rng.choice(general_vendor_ids, size=n_bidders, replace=False).tolist()
    prices = _draw_clean_prices(estimated_cost, n_bidders, rng)
    return _assign_ranks_and_build_rows(tender_id, list(zip(chosen, prices)), rng)


def generate_bid_rotation_bids(
    tender_id: str,
    estimated_cost: float,
    ring_members: list[str],
    rotation_step: int,
    general_vendor_ids: list[str],
    max_bidders: int,
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    """Pattern A: Bid rotation.

    The same small group of vendors appears across many tenders, and the winner
    rotates predictably (round-robin in chronological order) among ring members.
    """
    designated_winner = ring_members[rotation_step % len(ring_members)]

    # Occasionally 1-2 outsiders also participate, keeping total bidders <= max_bidders
    ring_set = set(ring_members)
    outsider_pool = [v for v in general_vendor_ids if v not in ring_set]
    max_outsiders = min(2, max_bidders - len(ring_members), len(outsider_pool))
    if max_outsiders > 0 and rng.random() < 0.35:
        n_outsiders = int(rng.integers(1, max_outsiders + 1))
        outsiders = rng.choice(
            outsider_pool, size=n_outsiders, replace=False
        ).tolist()
    else:
        outsiders = []

    winner_price = estimated_cost * float(rng.uniform(0.99, 1.05))
    bidder_prices: list[tuple[str, float]] = [(designated_winner, winner_price)]

    for member in ring_members:
        if member == designated_winner:
            continue
        # Losing ring members submit higher bids with realistic spread (not tight cover)
        price = winner_price * float(rng.uniform(1.03, 1.12))
        bidder_prices.append((member, price))

    for outsider in outsiders:
        # Outsiders bid above the designated winner so the rotation holds
        price = winner_price * float(rng.uniform(1.04, 1.16))
        bidder_prices.append((outsider, price))

    return _assign_ranks_and_build_rows(tender_id, bidder_prices, rng)


def generate_cover_bidding_bids(
    tender_id: str,
    estimated_cost: float,
    general_vendor_ids: list[str],
    min_bidders: int,
    max_bidders: int,
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    """Pattern B: Cover bidding.

    Losing bids are clustered suspiciously close just above the winning bid
    (0.25% to 1.5% above the winner) rather than naturally spread.
    """
    n_bidders = int(rng.integers(min_bidders, max_bidders + 1))
    chosen = rng.choice(general_vendor_ids, size=n_bidders, replace=False).tolist()

    winner_price = estimated_cost * float(rng.uniform(0.97, 1.05))
    # Space cover bids tightly above winner_price within [0.25%, 1.5%]
    # while keeping them distinct from identical_pricing (< 0.1%)
    n_cover = n_bidders - 1
    base_offsets = np.linspace(0.0025, 0.0145, n_cover)
    jitter = rng.uniform(-0.0004, 0.0004, size=n_cover)
    offsets = np.clip(base_offsets + jitter, 0.002, 0.016)
    rng.shuffle(offsets)

    bidder_prices: list[tuple[str, float]] = [(chosen[0], winner_price)]
    for bidder, offset in zip(chosen[1:], offsets):
        bidder_prices.append((bidder, winner_price * (1.0 + float(offset))))

    return _assign_ranks_and_build_rows(tender_id, bidder_prices, rng)


def generate_identical_pricing_bids(
    tender_id: str,
    estimated_cost: float,
    general_vendor_ids: list[str],
    min_bidders: int,
    max_bidders: int,
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    """Pattern C: Identical / near-identical pricing.

    Two or three bids are within a tiny tolerance of each other (0% to 0.08%),
    while the remaining bids follow normal independent pricing.
    """
    n_bidders = int(rng.integers(min_bidders, max_bidders + 1))
    chosen = rng.choice(general_vendor_ids, size=n_bidders, replace=False).tolist()
    prices = _draw_clean_prices(estimated_cost, n_bidders, rng).tolist()

    # Choose 2 (or 3 when enough bidders exist) colluding bidders to share a price
    n_matching = 3 if (n_bidders >= 5 and rng.random() < 0.25) else 2
    match_indices = rng.choice(n_bidders, size=n_matching, replace=False)
    anchor_price = prices[int(match_indices[0])]

    exact_match = bool(rng.random() < 0.35)
    for idx in match_indices[1:]:
        if exact_match:
            prices[int(idx)] = anchor_price
        else:
            # Tiny perturbation: 0.005% to 0.08% relative difference
            sign = -1.0 if rng.random() < 0.5 else 1.0
            delta = float(rng.uniform(0.00005, 0.0008))
            prices[int(idx)] = anchor_price * (1.0 + sign * delta)

    return _assign_ranks_and_build_rows(tender_id, list(zip(chosen, prices)), rng)


def generate_fixed_ring_bids(
    tender_id: str,
    estimated_cost: float,
    ring_members: list[str],
    general_vendor_ids: list[str],
    max_bidders: int,
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    """Pattern D: Fixed ring.

    A closed set of 3-5 vendors repeatedly bids together across many tenders,
    rarely with outsiders. Winner is not strictly round-robin (distinguishing
    this pattern from bid_rotation); the signature is the tight co-bidding clique.
    """
    participants = list(ring_members)
    ring_set = set(ring_members)
    outsider_pool = [v for v in general_vendor_ids if v not in ring_set]
    if len(participants) < max_bidders and outsider_pool and rng.random() < 0.10:
        outsider = str(rng.choice(outsider_pool))
        participants.append(outsider)

    prices = _draw_clean_prices(
        estimated_cost=estimated_cost,
        n_bidders=len(participants),
        rng=rng,
        mean_ratio=1.03,
        std_ratio=0.055,
        min_ratio=0.85,
        max_ratio=1.25,
    )
    return _assign_ranks_and_build_rows(
        tender_id, list(zip(participants, prices)), rng
    )
