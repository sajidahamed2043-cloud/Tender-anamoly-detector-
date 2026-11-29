"""Isolation Forest wrapper with sklearn primary and pure-NumPy Liu et al. (2008) fallback.

Attempts ``from sklearn.ensemble import IsolationForest`` first. If importing
``sklearn`` fails (e.g., due to OS/DLL application-control restrictions on
``scipy``), transparently falls back to ``NumpyIsolationForest``, which
implements the exact Liu, Ting, and Zhou (2008) Isolation Forest algorithm with
a matching scikit-learn interface (``fit``, ``score_samples``,
``decision_function``, ``predict``).
"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

EULER_MASCHERONI: float = 0.5772156649015329


def average_path_length(n: float | np.ndarray) -> float | np.ndarray:
    """Average path length c(n) of unsuccessful search in a BST (Liu et al. 2008, Eq. 1).

    c(n) = 2 * H(n - 1) - 2 * (n - 1) / n   for n > 2
    c(2) = 1.0
    c(n) = 0.0                              for n <= 1
    where H(i) = ln(i) + gamma (Euler-Mascheroni constant).
    """
    is_scalar = np.ndim(n) == 0
    arr = np.atleast_1d(np.asarray(n, dtype=float))
    result = np.zeros_like(arr, dtype=float)

    eq2 = arr == 2.0
    gt2 = arr > 2.0
    result[eq2] = 1.0
    if np.any(gt2):
        m = arr[gt2]
        harmonic = np.log(m - 1.0) + EULER_MASCHERONI
        result[gt2] = 2.0 * harmonic - (2.0 * (m - 1.0) / m)

    return float(result[0]) if is_scalar else result


@dataclass
class _IsolationNode:
    """Single node in an Isolation Tree (iTree)."""

    size: int
    split_feature: int | None = None
    split_value: float | None = None
    left: "_IsolationNode | None" = None
    right: "_IsolationNode | None" = None

    @property
    def is_leaf(self) -> bool:
        return self.split_feature is None


def _build_itree(
    X: np.ndarray,
    depth: int,
    height_limit: int,
    rng: np.random.Generator,
) -> _IsolationNode:
    """Recursively build an Isolation Tree (Liu et al. 2008, Algorithm 2)."""
    n_samples, n_features = X.shape
    if depth >= height_limit or n_samples <= 1:
        return _IsolationNode(size=n_samples)

    # Identify features with non-zero variance in this node
    col_mins = np.min(X, axis=0)
    col_maxs = np.max(X, axis=0)
    valid_features = np.flatnonzero(col_maxs > col_mins)
    if len(valid_features) == 0:
        return _IsolationNode(size=n_samples)

    feature = int(rng.choice(valid_features))
    low = float(col_mins[feature])
    high = float(col_maxs[feature])
    split_val = float(rng.uniform(low, high))

    left_mask = X[:, feature] < split_val
    # Guard against degenerate split if split_val == low due to float precision
    if not np.any(left_mask) or np.all(left_mask):
        return _IsolationNode(size=n_samples)

    left_node = _build_itree(X[left_mask], depth + 1, height_limit, rng)
    right_node = _build_itree(X[~left_mask], depth + 1, height_limit, rng)
    return _IsolationNode(
        size=n_samples,
        split_feature=feature,
        split_value=split_val,
        left=left_node,
        right=right_node,
    )


def _path_lengths_for_tree(node: _IsolationNode, X: np.ndarray) -> np.ndarray:
    """Vectorized path length evaluation for all samples in X on one iTree."""
    n_samples = X.shape[0]
    lengths = np.empty(n_samples, dtype=float)

    def _traverse(curr: _IsolationNode, indices: np.ndarray, depth: int) -> None:
        if len(indices) == 0:
            return
        if curr.is_leaf:
            lengths[indices] = float(depth) + float(average_path_length(curr.size))
            return
        assert curr.split_feature is not None and curr.split_value is not None
        assert curr.left is not None and curr.right is not None
        go_left = X[indices, curr.split_feature] < curr.split_value
        _traverse(curr.left, indices[go_left], depth + 1)
        _traverse(curr.right, indices[~go_left], depth + 1)

    _traverse(node, np.arange(n_samples), 0)
    return lengths


class NumpyIsolationForest:
    """Pure-NumPy implementation of Liu et al. (2008) Isolation Forest.

    Mirrors ``sklearn.ensemble.IsolationForest`` constructor parameters and
    scoring conventions:
    - ``score_samples(X)`` returns ``-2 ** (-E[h(x)] / c(max_samples_))`` in
      ``[-1, 0)`` (lower / more negative = more anomalous).
    - ``decision_function(X)`` returns ``score_samples(X) - offset_`` (values
      ``< 0`` are flagged as anomalies; ``>= 0`` as inliers).
    - ``predict(X)`` returns ``-1`` for anomalies and ``+1`` for inliers.
    """

    def __init__(
        self,
        n_estimators: int = 100,
        *,
        max_samples: int | float | str = "auto",
        contamination: float | str = "auto",
        random_state: int | None = None,
    ) -> None:
        self.n_estimators = int(n_estimators)
        self.max_samples = max_samples
        self.contamination = contamination
        self.random_state = random_state

        self.estimators_: list[_IsolationNode] = []
        self.max_samples_: int = 0
        self.offset_: float = -0.5

    def _resolve_max_samples(self, n_samples: int) -> int:
        if self.max_samples == "auto":
            return min(256, n_samples)
        if isinstance(self.max_samples, (int, np.integer)):
            if self.max_samples < 1:
                raise ValueError("max_samples must be >= 1.")
            return min(int(self.max_samples), n_samples)
        if isinstance(self.max_samples, float):
            if not (0.0 < self.max_samples <= 1.0):
                raise ValueError("Float max_samples must be in (0.0, 1.0].")
            return max(1, int(self.max_samples * n_samples))
        raise ValueError(f"Invalid max_samples: {self.max_samples!r}")

    def fit(self, X: np.ndarray, y: Any = None) -> "NumpyIsolationForest":
        """Fit an ensemble of random Isolation Trees unsupervised on X."""
        del y  # Unsupervised
        arr = np.asarray(X, dtype=float)
        if arr.ndim != 2 or arr.shape[0] == 0:
            raise ValueError("X must be a non-empty 2D array.")

        n_samples = arr.shape[0]
        self.max_samples_ = self._resolve_max_samples(n_samples)
        height_limit = int(np.ceil(np.log2(max(self.max_samples_, 2))))

        rng = np.random.default_rng(self.random_state)
        self.estimators_ = []
        for _ in range(self.n_estimators):
            sample_idx = rng.choice(n_samples, size=self.max_samples_, replace=False)
            tree = _build_itree(arr[sample_idx], 0, height_limit, rng)
            self.estimators_.append(tree)

        if self.contamination == "auto":
            self.offset_ = -0.5
        else:
            contam = float(self.contamination)
            if not (0.0 < contam <= 0.5):
                raise ValueError("contamination must be 'auto' or in (0.0, 0.5].")
            train_scores = self.score_samples(arr)
            self.offset_ = float(np.percentile(train_scores, 100.0 * contam))

        return self

    def score_samples(self, X: np.ndarray) -> np.ndarray:
        """Opposite of Liu et al. anomaly score s(x, n); lower = more anomalous."""
        if not self.estimators_:
            raise RuntimeError("IsolationForest instance is not fitted yet.")
        arr = np.asarray(X, dtype=float)
        if arr.ndim != 2:
            raise ValueError("X must be a 2D array.")

        path_matrix = np.vstack(
            [_path_lengths_for_tree(tree, arr) for tree in self.estimators_]
        )
        mean_depths = np.mean(path_matrix, axis=0)
        c_n = float(average_path_length(self.max_samples_))
        if c_n <= 0.0:
            return -np.ones(arr.shape[0], dtype=float) * 0.5

        anomaly_s = np.power(2.0, -mean_depths / c_n)
        return -anomaly_s

    def decision_function(self, X: np.ndarray) -> np.ndarray:
        """Shifted anomaly score: negative = anomaly, non-negative = inlier."""
        return self.score_samples(X) - self.offset_

    def predict(self, X: np.ndarray) -> np.ndarray:
        """Return -1 for anomalies and +1 for inliers."""
        return np.where(self.decision_function(X) < 0.0, -1, 1)


# Try scikit-learn first; fall back cleanly to NumpyIsolationForest if unavailable.
try:
    from sklearn.ensemble import IsolationForest as _SklearnIsolationForest

    IsolationForest = _SklearnIsolationForest
    ISOLATION_FOREST_BACKEND: str = "sklearn"
    _FALLBACK_REASON: str | None = None
except (ImportError, OSError) as exc:
    IsolationForest = NumpyIsolationForest
    ISOLATION_FOREST_BACKEND = "numpy_fallback"
    _FALLBACK_REASON = f"{type(exc).__name__}: {exc}"


def log_active_backend(*, emit_stdout: bool = False) -> str:
    """Log (and optionally print) which Isolation Forest backend is active."""
    if ISOLATION_FOREST_BACKEND == "sklearn":
        msg = "[tenderguard.anomaly_detection] IsolationForest backend: scikit-learn (sklearn.ensemble.IsolationForest)"
    else:
        msg = (
            "[tenderguard.anomaly_detection] IsolationForest backend: pure-NumPy fallback "
            f"(Liu et al. 2008) — sklearn import failed ({_FALLBACK_REASON})"
        )
    logger.info(msg)
    if emit_stdout:
        print(msg)
    return msg
