"""Core dataset generation pipeline for TenderGuard Module 1."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from faker import Faker

from tenderguard.data_generator.config import (
    BIDS_COLUMNS,
    CATEGORIES,
    CATEGORY_COST_RANGES,
    COLLUSION_PATTERNS,
    DEFAULT_COLLUSION_MIX,
    DEPARTMENTS,
    DISTRICTS,
    LABELS_COLUMNS,
    REGISTRATION_CLASSES,
    TENDERS_COLUMNS,
    VENDORS_COLUMNS,
)
from tenderguard.data_generator.patterns import (
    generate_bid_rotation_bids,
    generate_clean_bids,
    generate_cover_bidding_bids,
    generate_fixed_ring_bids,
    generate_identical_pricing_bids,
)


@dataclass(frozen=True)
class DatasetResult:
    """Container for all generated DataFrames and output file paths."""

    tenders: pd.DataFrame
    bids: pd.DataFrame
    vendors: pd.DataFrame
    labels: pd.DataFrame
    output_paths: dict[str, Path]


def _validate_and_normalize_mix(
    collusion_rate_mix: dict[str, float] | None,
) -> dict[str, float]:
    """Validate pattern names and normalize weights to sum to 1.0."""
    if collusion_rate_mix is None:
        return dict(DEFAULT_COLLUSION_MIX)

    unknown = set(collusion_rate_mix.keys()) - set(COLLUSION_PATTERNS)
    if unknown:
        raise ValueError(
            f"Unknown collusion pattern(s): {sorted(unknown)}. "
            f"Allowed: {list(COLLUSION_PATTERNS)}"
        )

    weights = {p: float(collusion_rate_mix.get(p, 0.0)) for p in COLLUSION_PATTERNS}
    if any(w < 0 for w in weights.values()):
        raise ValueError("Collusion mix weights must be non-negative.")
    total = sum(weights.values())
    if total <= 0:
        raise ValueError("Collusion mix weights must sum to a positive value.")

    return {p: w / total for p, w in weights.items()}


def _allocate_pattern_counts(
    n_collusive: int, normalized_mix: dict[str, float]
) -> dict[str, int]:
    """Allocate integer tender counts per collusion pattern using largest remainder."""
    if n_collusive == 0:
        return {p: 0 for p in COLLUSION_PATTERNS}

    raw = {p: n_collusive * w for p, w in normalized_mix.items()}
    counts = {p: int(np.floor(val)) for p, val in raw.items()}
    remainder = n_collusive - sum(counts.values())

    if remainder > 0:
        by_frac = sorted(
            COLLUSION_PATTERNS,
            key=lambda p: (raw[p] - counts[p], normalized_mix[p]),
            reverse=True,
        )
        for p in by_frac[:remainder]:
            counts[p] += 1

    return counts


def _generate_vendor_pool(
    n_vendors: int, rng: np.random.Generator, seed: int
) -> pd.DataFrame:
    """Generate synthetic vendors with shuffled vendor_id assignments."""
    faker = Faker()
    faker.seed_instance(seed)

    # Generate unique company names
    seen_names: set[str] = set()
    names: list[str] = []
    suffixes = ("Infra", "Builders", "Constructions", "Engineering", "Projects", "Works")
    while len(names) < n_vendors:
        base = faker.company()
        if base in seen_names:
            base = f"{base} {suffixes[len(names) % len(suffixes)]}"
        if base not in seen_names:
            seen_names.add(base)
            names.append(base)

    # Registration classes weighted realistically (fewer Class A, more B/C)
    class_probs = [0.15, 0.35, 0.35, 0.15]
    reg_classes = rng.choice(
        REGISTRATION_CLASSES, size=n_vendors, p=class_probs
    ).tolist()
    districts = rng.choice(DISTRICTS, size=n_vendors).tolist()

    # Assign sequential IDs; ring assignments later pick random subsets so
    # vendor_id ordering has zero correlation with collusion roles.
    width = max(4, len(str(n_vendors)))
    vendor_ids = [f"VND-{i:0{width}d}" for i in range(1, n_vendors + 1)]

    return pd.DataFrame(
        {
            "vendor_id": vendor_ids,
            "name": names,
            "registration_class": reg_classes,
            "district": districts,
            "participation_count": 0,
        }
    )


def _generate_tender_metadata(
    n_total: int,
    start_date: str,
    end_date: str,
    min_closing_days: int,
    max_closing_days: int,
    rng: np.random.Generator,
) -> list[dict[str, Any]]:
    """Generate tender metadata from one shared distribution for all tenders.

    Because clean and collusive tenders draw from this single identical pool
    and tender_ids are assigned after shuffling, no metadata field can leak
    the hidden collusion label.
    """
    start_dt = date.fromisoformat(start_date)
    end_dt = date.fromisoformat(end_date)
    total_days = (end_dt - start_dt).days
    if total_days <= 0:
        raise ValueError("end_date must be strictly after start_date.")

    departments = rng.choice(DEPARTMENTS, size=n_total).tolist()
    categories = rng.choice(CATEGORIES, size=n_total).tolist()
    districts = rng.choice(DISTRICTS, size=n_total).tolist()
    pub_offsets = rng.integers(0, total_days + 1, size=n_total).tolist()
    close_windows = rng.integers(
        min_closing_days, max_closing_days + 1, size=n_total
    ).tolist()

    records: list[dict[str, Any]] = []
    for i in range(n_total):
        category = categories[i]
        low, high = CATEGORY_COST_RANGES[category]
        # Log-uniform cost distribution gives realistic mix of small & large contracts
        log_cost = float(rng.uniform(np.log(low), np.log(high)))
        est_cost = round(float(np.exp(log_cost)), -3)  # Rounded to nearest 1,000

        pub_date = start_dt + timedelta(days=int(pub_offsets[i]))
        close_date = pub_date + timedelta(days=int(close_windows[i]))

        records.append(
            {
                "department": departments[i],
                "category": category,
                "estimated_cost": float(est_cost),
                "published_date": pub_date.isoformat(),
                "closing_date": close_date.isoformat(),
                "district": districts[i],
            }
        )

    return records


def _partition_rings(
    n_tenders: int,
    available_vendors: list[str],
    rng: np.random.Generator,
    target_tenders_per_ring: int = 14,
) -> tuple[list[list[str]], list[str]]:
    """Form disjoint rings of 3-5 vendors from available_vendors."""
    if n_tenders <= 0:
        return [], available_vendors

    n_rings = max(1, int(round(n_tenders / target_tenders_per_ring)))
    remaining = list(available_vendors)
    rings: list[list[str]] = []

    for _ in range(n_rings):
        ring_size = int(rng.integers(3, 6))  # 3, 4, or 5 vendors
        if len(remaining) < ring_size:
            break
        rings.append(remaining[:ring_size])
        remaining = remaining[ring_size:]

    if not rings:
        raise ValueError(
            "Not enough vendors to form collusion rings. Increase n_vendors."
        )

    return rings, remaining


def generate_dataset(
    n_clean: int = 500,
    n_collusive: int = 150,
    collusion_rate_mix: dict[str, float] | None = None,
    seed: int = 42,
    out_dir: str | Path | None = "data/",
    *,
    collusion_rate: float | None = None,
    n_vendors: int = 120,
    min_bidders: int = 3,
    max_bidders: int = 8,
    start_date: str = "2023-01-01",
    end_date: str = "2025-12-31",
) -> DatasetResult:
    """Generate a reproducible synthetic procurement dataset with injected collusion.

    Args:
        n_clean: Number of clean (non-collusive) tenders to generate.
        n_collusive: Number of collusive tenders to generate. Ignored if
            ``collusion_rate`` is explicitly provided.
        collusion_rate_mix: Optional mapping from pattern name
            (``bid_rotation``, ``cover_bidding``, ``identical_pricing``,
            ``fixed_ring``) to relative weights. Defaults to equal 25% each.
        seed: Random seed for full reproducibility.
        out_dir: Directory where ``tenders.csv``, ``bids.csv``, ``vendors.csv``,
            and ``labels.csv`` will be written. Pass ``None`` to skip disk I/O.
        collusion_rate: Optional target fraction of collusive tenders in
            ``[0.0, 1.0)`` (e.g., ``0.10``, ``0.20``, ``0.30``). When set,
            ``n_collusive`` is computed as
            ``round(n_clean * collusion_rate / (1 - collusion_rate))``.
        n_vendors: Total number of vendors in the vendor registry.
        min_bidders: Minimum bidders per tender (default 3).
        max_bidders: Maximum bidders per tender (default 8).
        start_date: Earliest tender ``published_date`` (ISO ``YYYY-MM-DD``).
        end_date: Latest tender ``published_date`` (ISO ``YYYY-MM-DD``).

    Returns:
        DatasetResult containing ``tenders``, ``bids``, ``vendors``, ``labels``
        DataFrames and a dict of written file paths.
    """
    if n_clean < 0:
        raise ValueError("n_clean must be non-negative.")
    if collusion_rate is not None:
        if not (0.0 <= collusion_rate < 1.0):
            raise ValueError("collusion_rate must be in [0.0, 1.0).")
        n_collusive = int(round(n_clean * collusion_rate / (1.0 - collusion_rate)))
    if n_collusive < 0:
        raise ValueError("n_collusive must be non-negative.")
    if n_clean + n_collusive == 0:
        raise ValueError("Total number of tenders (n_clean + n_collusive) must be > 0.")
    if min_bidders < 2 or max_bidders < min_bidders:
        raise ValueError("Invalid bidder bounds: require 2 <= min_bidders <= max_bidders.")

    normalized_mix = _validate_and_normalize_mix(collusion_rate_mix)
    pattern_counts = _allocate_pattern_counts(n_collusive, normalized_mix)
    n_total = n_clean + n_collusive

    rng = np.random.default_rng(seed)

    # 1. Build vendor pool and randomly partition vendor roles (so vendor_id order leaks nothing)
    vendors_df = _generate_vendor_pool(n_vendors=n_vendors, rng=rng, seed=seed)
    shuffled_vendor_ids = vendors_df["vendor_id"].tolist()
    rng.shuffle(shuffled_vendor_ids)

    rotation_rings, remaining_vendors = _partition_rings(
        pattern_counts["bid_rotation"], shuffled_vendor_ids, rng
    )
    fixed_rings, remaining_vendors = _partition_rings(
        pattern_counts["fixed_ring"], remaining_vendors, rng
    )

    # General pool for clean, cover_bidding, identical_pricing, and occasional outsiders.
    # Rotation ring members can also participate in normal tenders; fixed_ring members
    # are kept out of the general pool so they rarely bid with outsiders.
    rotation_vendor_ids = [vid for ring in rotation_rings for vid in ring]
    general_vendor_ids = remaining_vendors + rotation_vendor_ids
    if len(general_vendor_ids) < max_bidders:
        raise ValueError(
            f"Not enough general vendors ({len(general_vendor_ids)}) for "
            f"max_bidders={max_bidders}. Increase n_vendors."
        )

    # 2. Generate all tender metadata from one identical distribution
    tender_records = _generate_tender_metadata(
        n_total=n_total,
        start_date=start_date,
        end_date=end_date,
        min_closing_days=14,
        max_closing_days=45,
        rng=rng,
    )

    # 3. Assign hidden ground-truth labels and SHUFFLE before assigning tender_id
    label_specs: list[tuple[bool, str | None]] = [(False, None)] * n_clean
    for pattern in COLLUSION_PATTERNS:
        label_specs.extend([(True, pattern)] * pattern_counts[pattern])

    perm = rng.permutation(n_total)
    width = max(4, len(str(n_total)))

    tenders_rows: list[dict[str, Any]] = []
    labels_rows: list[dict[str, Any]] = []

    for seq_idx, orig_idx in enumerate(perm, start=1):
        tender_id = f"TND-{seq_idx:0{width}d}"
        meta = tender_records[int(orig_idx)]
        is_collusive, pattern_type = label_specs[int(orig_idx)]

        tenders_rows.append({"tender_id": tender_id, **meta})
        labels_rows.append(
            {
                "tender_id": tender_id,
                "is_collusive": bool(is_collusive),
                "pattern_type": pattern_type,
            }
        )

    tenders_df = pd.DataFrame(tenders_rows, columns=list(TENDERS_COLUMNS))
    labels_df = pd.DataFrame(labels_rows, columns=list(LABELS_COLUMNS))

    # 4. Pre-assign ring memberships for bid_rotation (chronological) and fixed_ring
    rotation_assignments: dict[str, tuple[list[str], int]] = {}
    if rotation_rings:
        rot_mask = labels_df["pattern_type"] == "bid_rotation"
        rot_tenders = tenders_df.loc[rot_mask, ["tender_id", "published_date"]].copy()
        # Randomly distribute rotation tenders across the rotation rings,
        # then sort each ring's tenders by published_date for chronological rotation.
        ring_indices = rng.integers(0, len(rotation_rings), size=len(rot_tenders))
        rot_tenders["ring_idx"] = ring_indices
        for ring_idx, group in rot_tenders.groupby("ring_idx"):
            ring = rotation_rings[int(ring_idx)]
            ordered_ids = group.sort_values(
                ["published_date", "tender_id"]
            )["tender_id"].tolist()
            for step, tid in enumerate(ordered_ids):
                rotation_assignments[tid] = (ring, step)

    fixed_assignments: dict[str, list[str]] = {}
    if fixed_rings:
        fixed_mask = labels_df["pattern_type"] == "fixed_ring"
        fixed_tids = tenders_df.loc[fixed_mask, "tender_id"].tolist()
        for tid in fixed_tids:
            ring = fixed_rings[int(rng.integers(0, len(fixed_rings)))]
            fixed_assignments[tid] = ring

    # 5. Generate bids for every tender
    all_bid_rows: list[dict[str, Any]] = []
    label_lookup = dict(
        zip(
            labels_df["tender_id"],
            zip(labels_df["is_collusive"], labels_df["pattern_type"]),
        )
    )

    for row in tenders_df.itertuples(index=False):
        tid = str(row.tender_id)
        est_cost = float(row.estimated_cost)
        is_collusive, pattern_type = label_lookup[tid]

        if not is_collusive:
            bid_rows = generate_clean_bids(
                tender_id=tid,
                estimated_cost=est_cost,
                general_vendor_ids=general_vendor_ids,
                min_bidders=min_bidders,
                max_bidders=max_bidders,
                rng=rng,
            )
        elif pattern_type == "bid_rotation":
            ring, step = rotation_assignments[tid]
            bid_rows = generate_bid_rotation_bids(
                tender_id=tid,
                estimated_cost=est_cost,
                ring_members=ring,
                rotation_step=step,
                general_vendor_ids=general_vendor_ids,
                max_bidders=max_bidders,
                rng=rng,
            )
        elif pattern_type == "cover_bidding":
            bid_rows = generate_cover_bidding_bids(
                tender_id=tid,
                estimated_cost=est_cost,
                general_vendor_ids=general_vendor_ids,
                min_bidders=min_bidders,
                max_bidders=max_bidders,
                rng=rng,
            )
        elif pattern_type == "identical_pricing":
            bid_rows = generate_identical_pricing_bids(
                tender_id=tid,
                estimated_cost=est_cost,
                general_vendor_ids=general_vendor_ids,
                min_bidders=min_bidders,
                max_bidders=max_bidders,
                rng=rng,
            )
        elif pattern_type == "fixed_ring":
            ring = fixed_assignments[tid]
            bid_rows = generate_fixed_ring_bids(
                tender_id=tid,
                estimated_cost=est_cost,
                ring_members=ring,
                general_vendor_ids=general_vendor_ids,
                max_bidders=max_bidders,
                rng=rng,
            )
        else:
            raise RuntimeError(f"Unhandled pattern_type: {pattern_type!r}")

        all_bid_rows.extend(bid_rows)

    bids_df = pd.DataFrame(all_bid_rows, columns=list(BIDS_COLUMNS))
    bids_df = bids_df.sort_values(["tender_id", "rank"]).reset_index(drop=True)

    # 6. Derive participation_count strictly from finalized bids table
    counts_by_vendor = bids_df.groupby("bidder_id").size()
    vendors_df["participation_count"] = (
        vendors_df["vendor_id"].map(counts_by_vendor).fillna(0).astype(int)
    )
    vendors_df = vendors_df[list(VENDORS_COLUMNS)]

    # 7. Persist to CSV if out_dir is provided
    output_paths: dict[str, Path] = {}
    if out_dir is not None:
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)

        files = {
            "tenders": (tenders_df, out_path / "tenders.csv"),
            "bids": (bids_df, out_path / "bids.csv"),
            "vendors": (vendors_df, out_path / "vendors.csv"),
            "labels": (labels_df, out_path / "labels.csv"),
        }
        for key, (df, path) in files.items():
            df.to_csv(path, index=False)
            output_paths[key] = path

    return DatasetResult(
        tenders=tenders_df,
        bids=bids_df,
        vendors=vendors_df,
        labels=labels_df,
        output_paths=output_paths,
    )
