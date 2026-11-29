"""Module 3: Unsupervised Isolation Forest anomaly detection and combined risk scoring."""

from tenderguard.anomaly_detection.combiner import (
    RISK_OUTPUT_COLUMNS,
    RiskScoreConfig,
    combine_risk_score,
)
from tenderguard.anomaly_detection.features import (
    FEATURE_COLUMNS,
    FEATURE_DESCRIPTIONS,
    build_feature_table,
)
from tenderguard.anomaly_detection.isolation_forest import (
    ISOLATION_FOREST_BACKEND,
    IsolationForest,
    NumpyIsolationForest,
)
from tenderguard.anomaly_detection.model import (
    ANOMALY_OUTPUT_COLUMNS,
    AnomalyConfig,
    score_anomalies,
)
from tenderguard.anomaly_detection.report import (
    compute_module3_sanity_report,
    format_module3_sanity_report_markdown,
)

__all__ = [
    "ANOMALY_OUTPUT_COLUMNS",
    "AnomalyConfig",
    "FEATURE_COLUMNS",
    "FEATURE_DESCRIPTIONS",
    "ISOLATION_FOREST_BACKEND",
    "IsolationForest",
    "NumpyIsolationForest",
    "RISK_OUTPUT_COLUMNS",
    "RiskScoreConfig",
    "build_feature_table",
    "combine_risk_score",
    "compute_module3_sanity_report",
    "format_module3_sanity_report_markdown",
    "score_anomalies",
]
