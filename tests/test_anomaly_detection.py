"""Unit tests for TenderGuard Module 3 (feature engineering, Isolation Forest, combiner)."""

from __future__ import annotations

import unittest

import numpy as np
import pandas as pd

from tenderguard.anomaly_detection import (
    ANOMALY_OUTPUT_COLUMNS,
    AnomalyConfig,
    FEATURE_COLUMNS,
    ISOLATION_FOREST_BACKEND,
    NumpyIsolationForest,
    RISK_OUTPUT_COLUMNS,
    RiskScoreConfig,
    build_feature_table,
    combine_risk_score,
    compute_module3_sanity_report,
    score_anomalies,
)
from tenderguard.anomaly_detection.isolation_forest import average_path_length
from tenderguard.data_generator import generate_dataset
from tenderguard.rule_screens import combine_screens


class TestNumpyIsolationForest(unittest.TestCase):
    def test_average_path_length_formula(self) -> None:
        self.assertEqual(average_path_length(0), 0.0)
        self.assertEqual(average_path_length(1), 0.0)
        self.assertEqual(average_path_length(2), 1.0)
        # Liu et al. (2008) c(256) = 2*(ln(255) + 0.5772156649) - 2*255/256 ≈ 10.24477
        self.assertAlmostEqual(average_path_length(256), 10.24477, places=4)

    def test_outlier_separation_and_sklearn_interface(self) -> None:
        rng = np.random.default_rng(0)
        inliers = rng.normal(loc=0.0, scale=1.0, size=(200, 3))
        outliers = np.array(
            [
                [10.0, 10.0, 10.0],
                [-10.0, 10.0, -10.0],
                [12.0, -9.0, 8.0],
                [-11.0, -11.0, -11.0],
                [9.0, 9.0, -12.0],
            ]
        )
        X = np.vstack([inliers, outliers])

        clf = NumpyIsolationForest(
            n_estimators=150, max_samples=128, contamination="auto", random_state=42
        )
        clf.fit(X)
        scores = clf.score_samples(X)
        decisions = clf.decision_function(X)
        preds = clf.predict(X)

        # Match sklearn conventions
        self.assertTrue(np.all((scores >= -1.0) & (scores < 0.0)))
        np.testing.assert_allclose(decisions, scores - clf.offset_)
        self.assertTrue(set(preds.tolist()).issubset({-1, 1}))

        # Every injected outlier must score strictly lower (more anomalous) than median inlier
        inlier_max_anom = float(np.median(scores[:200]))
        outlier_scores = scores[200:]
        self.assertTrue(np.all(outlier_scores < inlier_max_anom))
        # All 5 extreme outliers should be predicted as -1
        self.assertTrue(np.all(preds[200:] == -1))

    def test_determinism_fixed_random_state(self) -> None:
        rng = np.random.default_rng(7)
        X = rng.normal(size=(80, 4))

        c1 = NumpyIsolationForest(n_estimators=50, random_state=123).fit(X)
        c2 = NumpyIsolationForest(n_estimators=50, random_state=123).fit(X)
        c3 = NumpyIsolationForest(n_estimators=50, random_state=999).fit(X)

        np.testing.assert_allclose(c1.score_samples(X), c2.score_samples(X))
        self.assertFalse(np.allclose(c1.score_samples(X), c3.score_samples(X)))


class TestAnomalyDetectionModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dataset = generate_dataset(
            n_clean=500, n_collusive=150, seed=42, out_dir=None
        )
        cls.tenders = cls.dataset.tenders
        cls.bids = cls.dataset.bids
        cls.vendors = cls.dataset.vendors
        cls.labels = cls.dataset.labels
        cls.rule_output = combine_screens(cls.tenders, cls.bids, cls.vendors)

    def test_feature_table_schema_and_no_nans_or_infs(self) -> None:
        feat_df = build_feature_table(self.tenders, self.bids, self.vendors)
        self.assertEqual(tuple(feat_df.columns), ("tender_id", *FEATURE_COLUMNS))
        self.assertEqual(len(feat_df), len(self.tenders))
        self.assertEqual(feat_df["tender_id"].tolist(), self.tenders["tender_id"].tolist())

        numeric = feat_df[list(FEATURE_COLUMNS)].to_numpy(dtype=float)
        self.assertFalse(np.isnan(numeric).any(), "Feature table contains NaNs")
        self.assertFalse(np.isinf(numeric).any(), "Feature table contains infs")

        # Identical pricing tenders should have much smaller min_pairwise_price_diff than clean
        merged = feat_df.merge(self.labels, on="tender_id")
        ident_med = float(
            merged.loc[merged["pattern_type"] == "identical_pricing", "min_pairwise_price_diff"].median()
        )
        clean_med = float(
            merged.loc[~merged["is_collusive"], "min_pairwise_price_diff"].median()
        )
        self.assertLess(ident_med, clean_med * 0.1)

    def test_score_anomalies_schema_and_determinism(self) -> None:
        a1, _ = score_anomalies(
            self.tenders,
            self.bids,
            self.vendors,
            config=AnomalyConfig(n_estimators=100, random_state=42),
            verbose=False,
        )
        a2, _ = score_anomalies(
            self.tenders,
            self.bids,
            self.vendors,
            config=AnomalyConfig(n_estimators=100, random_state=42),
            verbose=False,
        )
        self.assertEqual(tuple(a1.columns), ANOMALY_OUTPUT_COLUMNS)
        self.assertEqual(len(a1), len(self.tenders))
        self.assertTrue((a1["anomaly_score"] >= 0.0).all() and (a1["anomaly_score"] <= 100.0).all())
        self.assertTrue((a1["anomaly_percentile"] > 0.0).all() and (a1["anomaly_percentile"] <= 100.0).all())
        self.assertIn(ISOLATION_FOREST_BACKEND, ("sklearn", "numpy_fallback"))
        pd.testing.assert_frame_equal(a1, a2)

    def test_combine_risk_score_schema_and_bucket_logic(self) -> None:
        synthetic_rules = pd.DataFrame(
            {
                "tender_id": ["T1", "T2", "T3", "T4"],
                "flags_triggered": [[], ["cover_bid_clustering"], [], ["rotating_winners"]],
                "combined_rule_score": [0.10, 0.80, 0.20, 0.60],
                "combined_reason": ["", "[cover_bid_clustering] tight", "", "[rotating_winners] rot"],
            }
        )
        synthetic_anom = pd.DataFrame(
            {
                "tender_id": ["T1", "T2", "T3", "T4"],
                "raw_score_samples": [-0.35, -0.45, -0.62, -0.52],
                "decision_score": [0.15, 0.05, -0.12, -0.02],
                "anomaly_score": [20.0, 50.0, 88.0, 55.0],
                "anomaly_percentile": [30.0, 60.0, 98.0, 90.0],
                "is_anomaly": [False, False, True, True],
                "top_anomaly_features": ["f1", "f2", "min_pairwise_price_diff (|z|=5.1)", "f4"],
            }
        )

        # Fixed cutoffs mode (max): High >= 70, Medium >= 45, Low < 45
        risk_max = combine_risk_score(
            synthetic_rules,
            synthetic_anom,
            config=RiskScoreConfig(
                combination_method="max",
                use_empirical_cutoffs=False,
                fixed_medium_cutoff=45.0,
                fixed_high_cutoff=70.0,
            ),
        )
        self.assertEqual(tuple(risk_max.columns), RISK_OUTPUT_COLUMNS)
        # T1: unflagged -> 20.0 (Low)
        # T2: rule flagged (80.0, floor 45+40=85.0) -> 85.0 (High)
        # T3: is_anomaly (88.0) -> 88.0 (High)
        # T4: rule flagged (60.0, floor 45+30=75.0) & is_anomaly (55.0) -> 75.0 (High)
        self.assertEqual(risk_max["risk_score"].tolist(), [20.0, 85.0, 88.0, 75.0])
        self.assertEqual(risk_max["risk_level"].tolist(), ["Low", "High", "High", "High"])
        self.assertEqual(risk_max.loc[0, "combined_reason"], "")
        self.assertIn("98th percentile", risk_max.loc[2, "combined_reason"])
        self.assertIn("[rotating_winners]", risk_max.loc[3, "combined_reason"])
        self.assertIn("[isolation_forest]", risk_max.loc[3, "combined_reason"])

        # Low-scoring single-flag tender must still get score floor >= Medium
        low_flag_rules = pd.DataFrame(
            {
                "tender_id": ["U1", "F1", "A1"],
                "flags_triggered": [[], ["cover_bid_clustering"], []],
                "combined_rule_score": [0.10, 0.25, 0.05],
                "combined_reason": ["", "[cover_bid_clustering] tight", ""],
            }
        )
        low_flag_anom = pd.DataFrame(
            {
                "tender_id": ["U1", "F1", "A1"],
                "raw_score_samples": [-0.35, -0.40, -0.51],
                "decision_score": [0.15, 0.10, -0.01],
                "anomaly_score": [18.0, 22.0, 42.0],
                "anomaly_percentile": [25.0, 40.0, 86.0],
                "is_anomaly": [False, False, True],
                "top_anomaly_features": ["f1", "f2", "min_pairwise_price_diff (|z|=4.0)"],
            }
        )
        for method in ("max", "weighted"):
            res = combine_risk_score(
                low_flag_rules,
                low_flag_anom,
                config=RiskScoreConfig(combination_method=method),
            )
            self.assertEqual(res.loc[0, "risk_level"], "Low")
            self.assertNotEqual(res.loc[1, "risk_level"], "Low")
            self.assertNotEqual(res.loc[2, "risk_level"], "Low")
            self.assertGreaterEqual(res.loc[1, "risk_score"], res.attrs["medium_cutoff"])
            self.assertGreaterEqual(res.loc[2, "risk_score"], res.attrs["medium_cutoff"])

    def test_any_flagged_tender_never_low_risk_on_full_dataset(self) -> None:
        anomaly_df, _ = score_anomalies(
            self.tenders,
            self.bids,
            self.vendors,
            config=AnomalyConfig(n_estimators=200, random_state=42),
            verbose=False,
        )
        for method in ("max", "weighted"):
            risk_df = combine_risk_score(
                self.rule_output,
                anomaly_df,
                config=RiskScoreConfig(combination_method=method),
            )
            merged = (
                self.rule_output[["tender_id", "flags_triggered"]]
                .merge(anomaly_df[["tender_id", "is_anomaly"]], on="tender_id")
                .merge(risk_df[["tender_id", "risk_score", "risk_level"]], on="tender_id")
            )
            flagged_mask = (
                merged["flags_triggered"].apply(lambda f: len(f) > 0)
                | merged["is_anomaly"].astype(bool)
            )
            flagged_rows = merged.loc[flagged_mask]
            self.assertGreater(len(flagged_rows), 0)
            self.assertTrue(
                (flagged_rows["risk_level"] != "Low").all(),
                f"Found flagged tender(s) classified as Low under method={method!r}",
            )
            self.assertTrue(
                (flagged_rows["risk_score"] >= risk_df.attrs["medium_cutoff"]).all(),
                "risk_score must be >= medium_cutoff for every flagged tender",
            )

    def test_module3_improves_identical_pricing_recall(self) -> None:
        metrics_df, _, _, _ = compute_module3_sanity_report(
            self.tenders,
            self.bids,
            self.vendors,
            self.labels,
            anomaly_config=AnomalyConfig(n_estimators=200, random_state=42),
            verbose=False,
        )
        by_det = metrics_df.set_index("detector")
        rules_ident = float(
            by_det.loc["Rules-only (Module 2 ANY_SCREEN)", "recall_identical_pricing"]
        )
        combined_ident = float(
            by_det.loc["Combined (rules OR is_anomaly)", "recall_identical_pricing"]
        )
        self.assertGreater(
            combined_ident,
            rules_ident,
            "Adding Isolation Forest should improve identical_pricing recall over rules-only",
        )


if __name__ == "__main__":
    unittest.main()
