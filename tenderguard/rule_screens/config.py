"""Tunable statistical configuration for TenderGuard Module 2 rule screens."""

from __future__ import annotations

from dataclasses import dataclass, field


DEFAULT_SCREEN_WEIGHTS: dict[str, float] = {
    "repeated_bidder_pairs": 0.30,
    "rotating_winners": 0.30,
    "cover_bid_clustering": 0.25,
    "price_close_to_estimate": 0.15,
}


@dataclass(frozen=True)
class RuleScreenConfig:
    """Data-driven statistical parameters for all four rule screens.

    All thresholds are expressed as dataset-relative statistical cutoffs
    (percentiles, robust z-scores, or permutation p-values) rather than
    hardcoded domain magic constants.
    """

    # Screen 1: repeated_bidder_pairs
    pair_cooccurrence_percentile: float = 99.0
    pair_z_threshold: float = 3.5
    min_pair_cooccurrences: int = 3

    # Screen 2: rotating_winners
    rotation_pair_percentile: float = 99.0
    rotation_pair_z_threshold: float = 3.5
    rotation_min_group_size: int = 3
    rotation_min_shared_tenders: int = 4
    rotation_alpha: float = 0.05
    rotation_n_permutations: int = 300
    rotation_seed: int = 42

    # Screen 3: cover_bid_clustering
    cover_robust_z_threshold: float = 3.0

    # Screen 4: price_close_to_estimate
    estimate_close_percentile: float = 5.0

    # Combination weights
    screen_weights: dict[str, float] = field(
        default_factory=lambda: dict(DEFAULT_SCREEN_WEIGHTS)
    )

    @classmethod
    def from_dict(cls, overrides: dict | None = None) -> "RuleScreenConfig":
        """Build a RuleScreenConfig from an optional dict of parameter overrides."""
        if not overrides:
            return cls()
        valid_fields = cls.__dataclass_fields__.keys()
        unknown = set(overrides.keys()) - set(valid_fields)
        if unknown:
            raise ValueError(
                f"Unknown RuleScreenConfig parameter(s): {sorted(unknown)}"
            )
        return cls(**overrides)
