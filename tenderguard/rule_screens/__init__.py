"""Module 2: Rule-based red-flag screening for collusive bidding patterns."""

from tenderguard.rule_screens.config import RuleScreenConfig
from tenderguard.rule_screens.report import (
    compute_sanity_report,
    format_sanity_report_markdown,
    load_dataset_csvs,
)
from tenderguard.rule_screens.screens import (
    SCREEN_NAMES,
    combine_screens,
    cover_bid_clustering,
    price_close_to_estimate,
    repeated_bidder_pairs,
    rotating_winners,
)

__all__ = [
    "RuleScreenConfig",
    "SCREEN_NAMES",
    "combine_screens",
    "compute_sanity_report",
    "cover_bid_clustering",
    "format_sanity_report_markdown",
    "load_dataset_csvs",
    "price_close_to_estimate",
    "repeated_bidder_pairs",
    "rotating_winners",
]
