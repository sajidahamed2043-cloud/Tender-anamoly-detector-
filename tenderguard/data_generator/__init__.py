"""Module 1: Synthetic tender, bid, and vendor data generator with injected collusion patterns."""

from tenderguard.data_generator.config import (
    COLLUSION_PATTERNS,
    DEFAULT_COLLUSION_MIX,
    CATEGORIES,
    DEPARTMENTS,
    DISTRICTS,
    REGISTRATION_CLASSES,
)
from tenderguard.data_generator.generator import DatasetResult, generate_dataset

__all__ = [
    "CATEGORIES",
    "COLLUSION_PATTERNS",
    "DEFAULT_COLLUSION_MIX",
    "DEPARTMENTS",
    "DISTRICTS",
    "REGISTRATION_CLASSES",
    "DatasetResult",
    "generate_dataset",
]
