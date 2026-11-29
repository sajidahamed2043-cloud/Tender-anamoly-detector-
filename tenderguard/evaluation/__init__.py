"""Module 6: Formal multi-rate, multi-seed evaluation for TenderGuard."""

from tenderguard.evaluation.charts import generate_evaluation_charts
from tenderguard.evaluation.metrics import (
    aggregate_metrics,
    compute_average_precision,
    compute_binary_metrics,
    compute_pattern_metrics,
    compute_pr_curve,
)
from tenderguard.evaluation.report import (
    generate_evaluation_report_markdown,
    run_full_evaluation,
)
from tenderguard.evaluation.runner import (
    DEFAULT_INJECTION_RATES,
    DEFAULT_SEEDS,
    DETECTOR_NAMES,
    run_evaluation_sweep,
    run_single_evaluation,
)

__all__ = [
    "DEFAULT_INJECTION_RATES",
    "DEFAULT_SEEDS",
    "DETECTOR_NAMES",
    "aggregate_metrics",
    "compute_average_precision",
    "compute_binary_metrics",
    "compute_pattern_metrics",
    "compute_pr_curve",
    "generate_evaluation_charts",
    "generate_evaluation_report_markdown",
    "run_evaluation_sweep",
    "run_full_evaluation",
    "run_single_evaluation",
]
