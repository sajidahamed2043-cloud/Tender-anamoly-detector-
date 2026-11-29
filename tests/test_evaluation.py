"""Unit tests for TenderGuard Module 6 evaluation metrics and multi-seed aggregation."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from tenderguard.evaluation import (
    aggregate_metrics,
    compute_average_precision,
    compute_binary_metrics,
    compute_pattern_metrics,
    compute_pr_curve,
)


class TestEvaluationMetrics(unittest.TestCase):
    def test_binary_metrics_hand_built_confusion_cases(self) -> None:
        # TP=2, FP=1, FN=1, TN=2
        y_true = [True, True, True, False, False, False]
        y_pred = [True, True, False, True, False, False]
        m = compute_binary_metrics(y_true, y_pred)
        self.assertEqual((m["tp"], m["fp"], m["fn"], m["tn"]), (2, 1, 1, 2))
        self.assertAlmostEqual(m["precision"], 2 / 3)
        self.assertAlmostEqual(m["recall"], 2 / 3)
        self.assertAlmostEqual(m["f1"], 2 / 3)
        self.assertAlmostEqual(m["fpr"], 1 / 3)

        # Edge case: zero predicted positives -> precision=0, recall=0, f1=0, fpr=0
        m_none = compute_binary_metrics([True, False], [False, False])
        self.assertEqual(m_none["precision"], 0.0)
        self.assertEqual(m_none["recall"], 0.0)
        self.assertEqual(m_none["f1"], 0.0)
        self.assertEqual(m_none["fpr"], 0.0)

        # Perfect classifier -> all 1.0, fpr=0.0
        m_perf = compute_binary_metrics([True, True, False, False], [True, True, False, False])
        self.assertEqual(m_perf["precision"], 1.0)
        self.assertEqual(m_perf["recall"], 1.0)
        self.assertEqual(m_perf["f1"], 1.0)
        self.assertEqual(m_perf["fpr"], 0.0)

    def test_pattern_metrics(self) -> None:
        labels_df = pd.DataFrame(
            {
                "tender_id": ["T1", "T2", "T3", "T4", "T5", "T6"],
                "is_collusive": [True, True, True, True, False, False],
                "pattern_type": ["fixed_ring", "fixed_ring", "cover_bidding", "cover_bidding", None, None],
            }
        )
        # Catches both fixed_ring (2/2), 1/2 cover_bidding, and 1/2 clean FP
        y_pred = [True, True, True, False, True, False]
        by_pat = compute_pattern_metrics(labels_df, y_pred, ["fixed_ring", "cover_bidding"])

        # fixed_ring vs clean: TP=2, FP=1, FN=0 -> recall=1.0, precision=2/3
        self.assertAlmostEqual(by_pat["fixed_ring"]["recall"], 1.0)
        self.assertAlmostEqual(by_pat["fixed_ring"]["precision"], 2 / 3)
        # cover_bidding vs clean: TP=1, FP=1, FN=1 -> recall=0.5, precision=0.5, f1=0.5
        self.assertAlmostEqual(by_pat["cover_bidding"]["recall"], 0.5)
        self.assertAlmostEqual(by_pat["cover_bidding"]["precision"], 0.5)
        self.assertAlmostEqual(by_pat["cover_bidding"]["f1"], 0.5)

    def test_pr_curve_and_average_precision(self) -> None:
        # Perfect separation: all positives score strictly above all negatives -> AP = 1.0
        y_true = [True, True, False, False]
        y_score = [0.95, 0.85, 0.20, 0.10]
        ap = compute_average_precision(y_true, y_score)
        self.assertAlmostEqual(ap, 1.0)

        pr = compute_pr_curve(y_true, y_score, thresholds=[1.0, 0.8, 0.0])
        self.assertEqual(len(pr), 3)
        self.assertAlmostEqual(float(pr.loc[0, "recall"]), 0.0)
        self.assertAlmostEqual(float(pr.loc[1, "recall"]), 1.0)
        self.assertAlmostEqual(float(pr.loc[1, "precision"]), 1.0)
        self.assertAlmostEqual(float(pr.loc[2, "precision"]), 0.5)

    def test_multi_seed_aggregation_correctness(self) -> None:
        raw_df = pd.DataFrame(
            {
                "collusion_rate": [0.10, 0.10, 0.10, 0.20, 0.20, 0.20],
                "detector": ["rules_only"] * 6,
                "seed": [1, 2, 3, 1, 2, 3],
                "recall": [0.70, 0.80, 0.90, 0.80, 0.80, 0.80],
                "fpr": [0.05, 0.07, 0.09, 0.04, 0.06, 0.08],
            }
        )
        agg = aggregate_metrics(raw_df, ["collusion_rate", "detector"], ["recall", "fpr"])
        self.assertEqual(len(agg), 2)

        row_10 = agg[agg["collusion_rate"] == 0.10].iloc[0]
        self.assertEqual(int(row_10["n_seeds"]), 3)
        self.assertAlmostEqual(float(row_10["recall_mean"]), 0.80)
        self.assertAlmostEqual(float(row_10["recall_std"]), float(np.std([0.7, 0.8, 0.9], ddof=1)))
        self.assertAlmostEqual(float(row_10["fpr_mean"]), 0.07)

        row_20 = agg[agg["collusion_rate"] == 0.20].iloc[0]
        self.assertAlmostEqual(float(row_20["recall_mean"]), 0.80)
        self.assertAlmostEqual(float(row_20["recall_std"]), 0.0)


if __name__ == "__main__":
    unittest.main()
