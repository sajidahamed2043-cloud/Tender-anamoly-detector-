"""Unit, pattern-signature, and anti-leakage tests for TenderGuard Module 1."""

from __future__ import annotations

import unittest
from pathlib import Path
import tempfile

import numpy as np
import pandas as pd

from tenderguard.data_generator import (
    COLLUSION_PATTERNS,
    generate_dataset,
)
from tenderguard.data_generator.config import (
    BIDS_COLUMNS,
    LABELS_COLUMNS,
    TENDERS_COLUMNS,
    VENDORS_COLUMNS,
)


class TestDataGenerator(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.result = generate_dataset(
            n_clean=500,
            n_collusive=150,
            seed=42,
            out_dir=None,
        )

    def test_schemas_and_strict_label_separation(self) -> None:
        self.assertEqual(tuple(self.result.tenders.columns), TENDERS_COLUMNS)
        self.assertEqual(tuple(self.result.bids.columns), BIDS_COLUMNS)
        self.assertEqual(tuple(self.result.vendors.columns), VENDORS_COLUMNS)
        self.assertEqual(tuple(self.result.labels.columns), LABELS_COLUMNS)

        forbidden = {"is_collusive", "pattern_type"}
        for name, df in (
            ("tenders", self.result.tenders),
            ("bids", self.result.bids),
            ("vendors", self.result.vendors),
        ):
            self.assertFalse(
                forbidden & set(df.columns),
                f"Ground-truth label leaked into visible table '{name}'",
            )

    def test_counts_and_referential_integrity(self) -> None:
        tenders = self.result.tenders
        bids = self.result.bids
        vendors = self.result.vendors
        labels = self.result.labels

        self.assertEqual(len(tenders), 650)
        self.assertEqual(len(labels), 650)
        self.assertEqual(int(labels["is_collusive"].sum()), 150)
        self.assertEqual(int((~labels["is_collusive"]).sum()), 500)

        # Clean tenders must have null pattern_type; collusive must have valid pattern
        clean_patterns = labels.loc[~labels["is_collusive"], "pattern_type"]
        self.assertTrue(clean_patterns.isna().all())
        coll_patterns = labels.loc[labels["is_collusive"], "pattern_type"]
        self.assertTrue(set(coll_patterns.unique()).issubset(set(COLLUSION_PATTERNS)))

        # Referential integrity
        self.assertEqual(set(bids["tender_id"]), set(tenders["tender_id"]))
        self.assertTrue(set(bids["bidder_id"]).issubset(set(vendors["vendor_id"])))

        # Per-tender bid invariants: 3-8 unique bidders, ranks 1..k, single winner, sorted prices
        for tid, group in bids.groupby("tender_id"):
            k = len(group)
            self.assertGreaterEqual(k, 3, f"{tid} has fewer than 3 bidders")
            self.assertLessEqual(k, 8, f"{tid} has more than 8 bidders")
            self.assertEqual(group["bidder_id"].nunique(), k, f"Duplicate bidder in {tid}")
            self.assertEqual(group["rank"].tolist(), list(range(1, k + 1)))
            self.assertEqual(int(group["is_winner"].sum()), 1)
            self.assertTrue(bool(group.iloc[0]["is_winner"]))
            prices = group["quoted_price"].to_numpy()
            self.assertTrue(np.all(np.diff(prices) >= 0), f"Prices not sorted in {tid}")

        # Derived participation_count matches bids exactly
        expected_counts = bids.groupby("bidder_id").size()
        actual_counts = vendors.set_index("vendor_id")["participation_count"]
        for vid, actual in actual_counts.items():
            self.assertEqual(int(actual), int(expected_counts.get(vid, 0)))

    def test_reproducibility(self) -> None:
        r1 = generate_dataset(n_clean=80, n_collusive=20, seed=123, out_dir=None)
        r2 = generate_dataset(n_clean=80, n_collusive=20, seed=123, out_dir=None)
        r3 = generate_dataset(n_clean=80, n_collusive=20, seed=999, out_dir=None)

        pd.testing.assert_frame_equal(r1.tenders, r2.tenders)
        pd.testing.assert_frame_equal(r1.bids, r2.bids)
        pd.testing.assert_frame_equal(r1.vendors, r2.vendors)
        pd.testing.assert_frame_equal(r1.labels, r2.labels)
        self.assertFalse(r1.bids["quoted_price"].equals(r3.bids["quoted_price"]))

    def test_collusion_rate_parameter(self) -> None:
        for rate in (0.10, 0.20, 0.30):
            res = generate_dataset(
                n_clean=200, collusion_rate=rate, seed=42, out_dir=None
            )
            actual_rate = float(res.labels["is_collusive"].mean())
            self.assertAlmostEqual(actual_rate, rate, delta=0.01)

    def test_pattern_signatures(self) -> None:
        bids = self.result.bids
        labels = self.result.labels

        # Cover bidding: all losing bids clustered tightly just above winner (<= 2% above)
        cover_ids = labels.loc[labels["pattern_type"] == "cover_bidding", "tender_id"]
        self.assertGreater(len(cover_ids), 0)
        for tid in cover_ids:
            prices = bids.loc[bids["tender_id"] == tid, "quoted_price"].sort_values().to_numpy()
            spread = (prices[-1] - prices[0]) / prices[0]
            self.assertLessEqual(spread, 0.02, f"Cover bidding spread too wide in {tid}")

        # Identical pricing: at least one pair within 0.1% relative difference
        ident_ids = labels.loc[labels["pattern_type"] == "identical_pricing", "tender_id"]
        self.assertGreater(len(ident_ids), 0)
        for tid in ident_ids:
            prices = bids.loc[bids["tender_id"] == tid, "quoted_price"].sort_values().to_numpy()
            min_rel_gap = float(np.min(np.diff(prices) / prices[:-1]))
            self.assertLessEqual(
                min_rel_gap, 0.001, f"Identical pricing gap too large in {tid}"
            )

        # Clean tenders should not have accidental identical pairs (< 0.1%)
        clean_ids = labels.loc[~labels["is_collusive"], "tender_id"]
        for tid in clean_ids:
            prices = bids.loc[bids["tender_id"] == tid, "quoted_price"].sort_values().to_numpy()
            min_rel_gap = float(np.min(np.diff(prices) / prices[:-1]))
            self.assertGreater(min_rel_gap, 0.0015, f"Clean tender {tid} has accidental near-tie")

        # Fixed ring: ring tenders should have high repeated vendor overlap
        fixed_ids = labels.loc[labels["pattern_type"] == "fixed_ring", "tender_id"]
        self.assertGreater(len(fixed_ids), 0)
        fixed_bids = bids[bids["tender_id"].isin(fixed_ids)]
        avg_appearances = fixed_bids.groupby("bidder_id")["tender_id"].nunique().mean()
        self.assertGreater(avg_appearances, 4.0)

    def test_no_accidental_metadata_or_id_leakage(self) -> None:
        tenders = self.result.tenders.merge(self.result.labels, on="tender_id")

        # 1. tender_id order is shuffled: mean index position of collusive tenders ~ 0.5
        tenders["pos"] = np.linspace(0.0, 1.0, len(tenders))
        mean_pos = float(tenders.loc[tenders["is_collusive"], "pos"].mean())
        self.assertGreater(mean_pos, 0.42)
        self.assertLess(mean_pos, 0.58)

        # 2. published_date means should not systematically diverge
        pub_ordinal = pd.to_datetime(tenders["published_date"]).astype("int64") // 86_400_000_000_000
        clean_mean_day = float(pub_ordinal[~tenders["is_collusive"]].mean())
        coll_mean_day = float(pub_ordinal[tenders["is_collusive"]].mean())
        self.assertLess(abs(clean_mean_day - coll_mean_day), 60.0)

        # 3. estimated_cost log-means should not systematically diverge
        log_cost = np.log(tenders["estimated_cost"])
        self.assertLess(
            abs(
                float(log_cost[~tenders["is_collusive"]].mean())
                - float(log_cost[tenders["is_collusive"]].mean())
            ),
            0.25,
        )

    def test_csv_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            res = generate_dataset(n_clean=30, n_collusive=12, seed=7, out_dir=tmpdir)
            for fname in ("tenders.csv", "bids.csv", "vendors.csv", "labels.csv"):
                path = Path(tmpdir) / fname
                self.assertTrue(path.exists(), f"Missing output file {fname}")

            tenders_disk = pd.read_csv(Path(tmpdir) / "tenders.csv")
            labels_disk = pd.read_csv(Path(tmpdir) / "labels.csv")
            self.assertEqual(len(tenders_disk), 42)
            self.assertEqual(len(labels_disk), 42)
            self.assertNotIn("is_collusive", tenders_disk.columns)
            self.assertEqual(int(labels_disk["is_collusive"].sum()), 12)
            self.assertEqual(len(res.output_paths), 4)

    def test_closing_date_strictly_after_published_date_across_seeds(self) -> None:
        for seed in (7, 42, 101, 202, 303):
            res = generate_dataset(n_clean=100, n_collusive=30, seed=seed, out_dir=None)
            pub = pd.to_datetime(res.tenders["published_date"])
            close = pd.to_datetime(res.tenders["closing_date"])
            self.assertTrue(
                bool((close > pub).all()),
                f"Found tender with closing_date <= published_date for seed={seed}",
            )

    def test_fixed_ring_clique_recurs_across_multiple_tenders(self) -> None:
        for seed in (42, 101, 202):
            with tempfile.TemporaryDirectory() as tmpdir:
                generate_dataset(n_clean=200, n_collusive=60, seed=seed, out_dir=tmpdir)
                bids_disk = pd.read_csv(Path(tmpdir) / "bids.csv")
                labels_disk = pd.read_csv(Path(tmpdir) / "labels.csv")

                fixed_tids = set(
                    labels_disk.loc[
                        labels_disk["pattern_type"] == "fixed_ring", "tender_id"
                    ].astype(str)
                )
                self.assertGreaterEqual(len(fixed_tids), 2)

                fixed_bids = bids_disk[
                    bids_disk["tender_id"].astype(str).isin(fixed_tids)
                ]
                bidder_sets = [
                    frozenset(grp["bidder_id"].astype(str).tolist())
                    for _, grp in fixed_bids.groupby("tender_id")
                ]

                # Count exact recurring cliques of size 3-5 across fixed_ring tenders
                clique_counts: dict[frozenset[str], int] = {}
                for bset in bidder_sets:
                    clique_counts[bset] = clique_counts.get(bset, 0) + 1

                recurring_cliques = {
                    c: cnt for c, cnt in clique_counts.items() if len(c) >= 3 and cnt >= 2
                }
                self.assertGreater(
                    len(recurring_cliques),
                    0,
                    f"No fixed_ring vendor clique recurred across multiple tenders (seed={seed})",
                )
                # Every fixed_ring tender must contain at least one recurring clique (allowing 1 outsider)
                for bset in bidder_sets:
                    self.assertTrue(
                        any(clique.issubset(bset) for clique in recurring_cliques),
                        f"Fixed ring tender bidder set {bset} does not belong to a recurring clique",
                    )


if __name__ == "__main__":
    unittest.main()
