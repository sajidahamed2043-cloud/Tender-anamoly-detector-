"""Unit tests for TenderGuard Module 4 (co-bidding network graph & community detection)."""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

import pandas as pd

from tenderguard.data_generator import generate_dataset
from tenderguard.network_graph import (
    CLUSTER_COLUMNS,
    NetworkGraphConfig,
    VENDOR_PROFILE_COLUMNS,
    build_cobidding_graph,
    compute_network_sanity_report,
    detect_clusters,
    export_graph_json,
    load_graph_json,
    vendor_risk_profile,
)


class TestNetworkGraphHandBuilt(unittest.TestCase):
    def setUp(self) -> None:
        self.vendors = pd.DataFrame(
            {
                "vendor_id": ["V1", "V2", "V3", "V4", "V5"],
                "name": ["Alpha", "Beta", "Gamma", "Delta", "Epsilon"],
                "registration_class": ["Class A", "Class A", "Class B", "Class C", "Class D"],
                "district": ["North", "North", "North", "South", "East"],
                "participation_count": [3, 3, 3, 1, 0],
            }
        )
        self.tenders = pd.DataFrame(
            {
                "tender_id": ["T1", "T2", "T3"],
                "estimated_cost": [100.0, 200.0, 300.0],
            }
        )
        # V1, V2, V3 bid together on T1, T2, T3 with alternating winners V1 -> V2 -> V1
        # V4 joins only T3; V5 has 0 bids (isolated node)
        self.bids = pd.DataFrame(
            {
                "tender_id": ["T1", "T1", "T1", "T2", "T2", "T2", "T3", "T3", "T3", "T3"],
                "bidder_id": ["V1", "V2", "V3", "V2", "V1", "V3", "V1", "V2", "V3", "V4"],
                "quoted_price": [105.0, 110.0, 115.0, 210.0, 220.0, 230.0, 300.0, 310.0, 320.0, 330.0],
                "rank": [1, 2, 3, 1, 2, 3, 1, 2, 3, 4],
                "is_winner": [True, False, False, True, False, False, True, False, False, False],
            }
        )

    def test_graph_construction_correctness(self) -> None:
        G = build_cobidding_graph(self.bids, self.vendors)
        self.assertEqual(G.number_of_nodes(), 5)
        self.assertEqual(G.nodes["V1"]["name"], "Alpha")
        self.assertEqual(G.nodes["V5"]["participation_count"], 0)
        self.assertEqual(G.degree("V5"), 0)

        # V1-V2 co-appeared in T1, T2, T3 with winners V1, V2, V1 -> 2 alternations
        e12 = G["V1"]["V2"]
        self.assertEqual(e12["weight"], 3)
        self.assertEqual(e12["shared_tender_ids"], ["T1", "T2", "T3"])
        self.assertEqual(e12["wins_by_vendor"], {"V1": 2, "V2": 1})
        self.assertEqual(e12["win_rotation_count"], 2)

        # V1-V4 co-appeared only in T3
        self.assertEqual(G["V1"]["V4"]["weight"], 1)
        self.assertEqual(G["V1"]["V4"]["shared_tender_ids"], ["T3"])

    def test_json_export_roundtrip(self) -> None:
        G = build_cobidding_graph(self.bids, self.vendors)
        clusters_df, _ = detect_clusters(G, config=NetworkGraphConfig(seed=42))

        with tempfile.TemporaryDirectory() as tmpdir:
            out_path = Path(tmpdir) / "graph.json"
            data = export_graph_json(G, clusters_df, out_path=out_path)
            self.assertTrue(out_path.exists())
            self.assertIn("nodes", data)
            self.assertIn("links", data)

            G_loaded = load_graph_json(out_path)
            self.assertEqual(G_loaded.number_of_nodes(), G.number_of_nodes())
            self.assertEqual(G_loaded.number_of_edges(), G.number_of_edges())
            self.assertEqual(G_loaded.nodes["V1"]["name"], "Alpha")
            self.assertIn("cluster_id", G_loaded.nodes["V1"])
            self.assertIn("is_suspicious", G_loaded.nodes["V1"])
            self.assertEqual(G_loaded["V1"]["V2"]["weight"], 3)
            self.assertEqual(G_loaded["V1"]["V2"]["shared_tender_ids"], ["T1", "T2", "T3"])

    def test_vendor_risk_profile_schema_and_values(self) -> None:
        G = build_cobidding_graph(self.bids, self.vendors)
        clusters_df, _ = detect_clusters(G, config=NetworkGraphConfig(seed=42))
        prof = vendor_risk_profile("V1", G, clusters_df, self.tenders, self.bids)
        self.assertEqual(tuple(prof.keys()), VENDOR_PROFILE_COLUMNS)
        self.assertEqual(prof["vendor_id"], "V1")
        self.assertEqual(prof["total_bids"], 3)
        self.assertEqual(prof["total_wins"], 2)
        self.assertAlmostEqual(prof["overall_win_share"], 2 / 3, places=3)
        # V1 won T1 (+5% vs 100) and T3 (0% vs 300) -> avg gap = +2.5% = 0.025
        self.assertAlmostEqual(prof["avg_win_price_gap_vs_estimate"], 0.025, places=4)
        self.assertEqual(prof["degree"], 3)
        self.assertEqual(prof["strength"], 7.0)  # 3 (V2) + 3 (V3) + 1 (V4)


class TestNetworkGraphFullDataset(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.dataset = generate_dataset(n_clean=500, n_collusive=150, seed=42, out_dir=None)
        cls.tenders = cls.dataset.tenders
        cls.bids = cls.dataset.bids
        cls.vendors = cls.dataset.vendors
        cls.labels = cls.dataset.labels

    def test_community_detection_determinism(self) -> None:
        G1 = build_cobidding_graph(self.bids, self.vendors)
        G2 = build_cobidding_graph(self.bids, self.vendors)
        c1, m1 = detect_clusters(G1, config=NetworkGraphConfig(seed=42))
        c2, m2 = detect_clusters(G2, config=NetworkGraphConfig(seed=42))

        self.assertEqual(tuple(c1.columns), CLUSTER_COLUMNS)
        pd.testing.assert_frame_equal(c1, c2)
        self.assertEqual(m1, m2)

    def test_fixed_ring_is_strongest_signal(self) -> None:
        metrics_df, clusters_df, _, _ = compute_network_sanity_report(
            self.tenders, self.bids, self.vendors, self.labels
        )
        self.assertGreater(int(clusters_df["is_suspicious"].sum()), 0)

        tender_row = metrics_df.iloc[0]
        vendor_row = metrics_df.iloc[1]
        # fixed_ring should be caught at high recall with very low clean FPR
        self.assertGreaterEqual(float(tender_row["recall_fixed_ring"]), 0.90)
        self.assertGreaterEqual(float(vendor_row["recall_fixed_ring"]), 0.90)
        self.assertLessEqual(float(tender_row["clean_fpr"]), 0.05)


if __name__ == "__main__":
    unittest.main()
