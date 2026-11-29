"""Unit tests and sanity-check assertions for TenderGuard Module 2 rule screens."""

from __future__ import annotations

import unittest

import pandas as pd

from tenderguard.data_generator import generate_dataset
from tenderguard.rule_screens import (
    RuleScreenConfig,
    SCREEN_NAMES,
    combine_screens,
    compute_sanity_report,
    cover_bid_clustering,
    format_sanity_report_markdown,
    price_close_to_estimate,
    repeated_bidder_pairs,
    rotating_winners,
)
from tenderguard.rule_screens.screens import (
    COMBINED_OUTPUT_COLUMNS,
    SCREEN_OUTPUT_COLUMNS,
)


class TestRuleScreens(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dataset = generate_dataset(
            n_clean=500,
            n_collusive=150,
            seed=42,
            out_dir=None,
        )
        cls.tenders = cls.dataset.tenders
        cls.bids = cls.dataset.bids
        cls.vendors = cls.dataset.vendors
        cls.labels = cls.dataset.labels

    def _assert_valid_screen_output(self, df: pd.DataFrame) -> None:
        self.assertEqual(tuple(df.columns), SCREEN_OUTPUT_COLUMNS)
        self.assertEqual(len(df), len(self.tenders))
        self.assertEqual(df["tender_id"].tolist(), self.tenders["tender_id"].tolist())
        self.assertTrue(pd.api.types.is_bool_dtype(df["flagged"]))
        self.assertTrue((df["score"] >= 0.0).all() and (df["score"] <= 1.0).all())
        # Flagged rows must have a non-empty plain-language reason; unflagged must be empty
        flagged_reasons = df.loc[df["flagged"], "reason"]
        self.assertTrue((flagged_reasons.str.len() > 10).all())
        unflagged_reasons = df.loc[~df["flagged"], "reason"]
        self.assertTrue((unflagged_reasons == "").all())

    def test_each_screen_schema_and_independence(self) -> None:
        for fn in (
            repeated_bidder_pairs,
            rotating_winners,
            cover_bid_clustering,
            price_close_to_estimate,
        ):
            res = fn(self.tenders, self.bids, self.vendors)
            self._assert_valid_screen_output(res)

    def test_combine_screens_schema_and_consistency(self) -> None:
        combined = combine_screens(self.tenders, self.bids, self.vendors)
        self.assertEqual(tuple(combined.columns), COMBINED_OUTPUT_COLUMNS)
        self.assertEqual(len(combined), len(self.tenders))
        self.assertTrue(
            (combined["combined_rule_score"] >= 0.0).all()
            and (combined["combined_rule_score"] <= 1.0).all()
        )
        for row in combined.itertuples(index=False):
            self.assertIsInstance(row.flags_triggered, list)
            self.assertTrue(set(row.flags_triggered).issubset(set(SCREEN_NAMES)))
            if row.flags_triggered:
                self.assertGreater(len(row.combined_reason), 0)
            else:
                self.assertEqual(row.combined_reason, "")

    def test_config_tunability(self) -> None:
        # Tightening cover_robust_z_threshold should flag more (or equal) tenders
        strict = cover_bid_clustering(
            self.tenders,
            self.bids,
            self.vendors,
            config={"cover_robust_z_threshold": 4.0},
        )
        loose = cover_bid_clustering(
            self.tenders,
            self.bids,
            self.vendors,
            config=RuleScreenConfig(cover_robust_z_threshold=2.0),
        )
        self.assertGreaterEqual(int(loose["flagged"].sum()), int(strict["flagged"].sum()))

        # Unknown config key should raise ValueError
        with self.assertRaises(ValueError):
            RuleScreenConfig.from_dict({"nonexistent_param": 123})

    def test_sanity_report_recall_and_fpr(self) -> None:
        metrics_df, _, _ = compute_sanity_report(
            self.tenders, self.bids, self.vendors, self.labels
        )
        by_screen = metrics_df.set_index("screen")

        # 1. repeated_bidder_pairs should catch the vast majority of fixed_ring & bid_rotation
        self.assertGreaterEqual(
            float(by_screen.loc["repeated_bidder_pairs", "recall_fixed_ring"]), 0.90
        )
        self.assertGreaterEqual(
            float(by_screen.loc["repeated_bidder_pairs", "recall_bid_rotation"]), 0.90
        )
        self.assertLessEqual(
            float(by_screen.loc["repeated_bidder_pairs", "clean_fpr"]), 0.10
        )

        # 2. rotating_winners should catch bid_rotation while rarely firing on fixed_ring or clean
        self.assertGreaterEqual(
            float(by_screen.loc["rotating_winners", "recall_bid_rotation"]), 0.85
        )
        self.assertLessEqual(
            float(by_screen.loc["rotating_winners", "clean_fpr"]), 0.05
        )

        # 3. cover_bid_clustering should catch cover_bidding with very low clean FPR
        self.assertGreaterEqual(
            float(by_screen.loc["cover_bid_clustering", "recall_cover_bidding"]), 0.90
        )
        self.assertLessEqual(
            float(by_screen.loc["cover_bid_clustering", "clean_fpr"]), 0.05
        )

        # 4. price_close_to_estimate should have bounded clean FPR (~5% cutoff)
        self.assertLessEqual(
            float(by_screen.loc["price_close_to_estimate", "clean_fpr"]), 0.10
        )

        # Markdown formatting should include every screen name
        md = format_sanity_report_markdown(metrics_df, self.labels)
        for name in SCREEN_NAMES:
            self.assertIn(name, md)


if __name__ == "__main__":
    unittest.main()
