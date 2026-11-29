"""Configuration constants, domain vocabularies, and default parameters for TenderGuard Module 1."""

from __future__ import annotations

from dataclasses import dataclass, field

# Public procurement domain vocabularies
DEPARTMENTS: tuple[str, ...] = (
    "Public Works Department",
    "Municipal Corporation",
    "Rural Development Authority",
    "Irrigation & Flood Control",
    "Urban Infrastructure Board",
    "State Highway Authority",
)

CATEGORIES: tuple[str, ...] = (
    "roads",
    "drainage",
    "buildings",
)

DISTRICTS: tuple[str, ...] = (
    "North District",
    "South District",
    "East District",
    "West District",
    "Central District",
    "Metro District",
    "River Valley",
    "Highland",
)

REGISTRATION_CLASSES: tuple[str, ...] = (
    "Class A",
    "Class B",
    "Class C",
    "Class D",
)

# Realistic estimated cost ranges (in currency units) by category
CATEGORY_COST_RANGES: dict[str, tuple[float, float]] = {
    "roads": (1_500_000.0, 25_000_000.0),
    "drainage": (500_000.0, 10_000_000.0),
    "buildings": (2_000_000.0, 40_000_000.0),
}

# Supported collusion pattern identifiers
COLLUSION_PATTERNS: tuple[str, ...] = (
    "bid_rotation",
    "cover_bidding",
    "identical_pricing",
    "fixed_ring",
)

DEFAULT_COLLUSION_MIX: dict[str, float] = {
    "bid_rotation": 0.25,
    "cover_bidding": 0.25,
    "identical_pricing": 0.25,
    "fixed_ring": 0.25,
}

# Expected table schemas (column order)
TENDERS_COLUMNS: tuple[str, ...] = (
    "tender_id",
    "department",
    "category",
    "estimated_cost",
    "published_date",
    "closing_date",
    "district",
)

BIDS_COLUMNS: tuple[str, ...] = (
    "tender_id",
    "bidder_id",
    "quoted_price",
    "rank",
    "is_winner",
)

VENDORS_COLUMNS: tuple[str, ...] = (
    "vendor_id",
    "name",
    "registration_class",
    "district",
    "participation_count",
)

LABELS_COLUMNS: tuple[str, ...] = (
    "tender_id",
    "is_collusive",
    "pattern_type",
)


@dataclass(frozen=True)
class GeneratorConfig:
    """Configuration for synthetic dataset generation."""

    n_clean: int = 500
    n_collusive: int = 150
    collusion_rate_mix: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_COLLUSION_MIX)
    )
    n_vendors: int = 120
    min_bidders: int = 3
    max_bidders: int = 8
    start_date: str = "2023-01-01"
    end_date: str = "2025-12-31"
    min_closing_days: int = 14
    max_closing_days: int = 45
    seed: int = 42
