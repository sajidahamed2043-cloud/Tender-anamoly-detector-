"""Integration tests for TenderGuard Module 5 FastAPI backend using TestClient."""

from __future__ import annotations

import io
from pathlib import Path
import tempfile
import unittest

from fastapi.testclient import TestClient
import pandas as pd

from tenderguard.api import create_app
from tenderguard.api.store import EXPORT_COLUMNS
from tenderguard.data_generator import generate_dataset


class TestTenderGuardAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        cls.reviews_db = Path(cls._tmpdir.name) / "test_reviews.db"
        cls.app = create_app(data_dir="data/", reviews_db_path=cls.reviews_db)
        cls.client = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmpdir.cleanup()

    def test_stats_endpoint_schema(self) -> None:
        resp = self.client.get("/stats")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["total_tenders"], 650)
        self.assertEqual(body["total_vendors"], 120)
        by_level = body["flagged_by_level"]
        self.assertEqual(
            by_level["High"] + by_level["Medium"] + by_level["Low"], 650
        )
        self.assertGreater(body["suspicious_clusters_count"], 0)
        self.assertGreater(len(body["top_departments_by_risk"]), 0)
        self.assertIn("department", body["top_departments_by_risk"][0])

    def test_analytics_endpoint_totals_and_no_label_leakage(self) -> None:
        stats = self.client.get("/stats").json()
        resp = self.client.get("/analytics")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        # Verify zero label leakage anywhere in serialized payload
        raw_text = resp.text
        self.assertNotIn("is_collusive", raw_text)
        self.assertNotIn("pattern_type", raw_text)

        # Department, category, and district totals must match /stats exactly
        for group_key, name_field in (
            ("by_department", "department"),
            ("by_category", "category"),
            ("by_district", "district"),
        ):
            rows = data[group_key]
            self.assertGreater(len(rows), 0)
            self.assertEqual(sum(r["total_tenders"] for r in rows), stats["total_tenders"])
            self.assertEqual(
                sum(r["high_risk_count"] for r in rows),
                stats["flagged_by_level"]["High"],
            )
            self.assertEqual(
                sum(r["medium_risk_count"] for r in rows),
                stats["flagged_by_level"]["Medium"],
            )
            # Sorted by high_risk_count descending
            highs = [r["high_risk_count"] for r in rows]
            self.assertEqual(highs, sorted(highs, reverse=True))
            self.assertIn(name_field, rows[0])
            self.assertIn("flagged_spend", rows[0])
            self.assertIn("flagged_rate", rows[0])

        # 10-bin score histogram sums to total_tenders
        hist = data["score_distribution"]
        self.assertEqual(len(hist), 10)
        self.assertEqual(hist[0]["bucket"], "0-10")
        self.assertEqual(hist[-1]["bucket"], "90-100")
        self.assertEqual(sum(b["count"] for b in hist), stats["total_tenders"])

        # All 4 Module 2 rule screens present
        triggers = data["rule_trigger_counts"]
        self.assertEqual(
            set(triggers.keys()),
            {
                "repeated_bidder_pairs",
                "rotating_winners",
                "cover_bid_clustering",
                "price_close_to_estimate",
            },
        )
        self.assertTrue(all(isinstance(v, int) and v >= 0 for v in triggers.values()))

    def test_tenders_pagination_sorting_and_filters(self) -> None:
        # Default paginated list sorted by risk_score desc
        resp = self.client.get("/tenders?page=1&page_size=10")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data["total"], 650)
        self.assertEqual(len(data["items"]), 10)
        scores = [item["risk_score"] for item in data["items"]]
        self.assertEqual(scores, sorted(scores, reverse=True))

        # Filter by risk_level=High
        resp_high = self.client.get("/tenders?risk_level=High&page_size=100")
        self.assertEqual(resp_high.status_code, 200)
        high_items = resp_high.json()["items"]
        self.assertGreater(len(high_items), 0)
        self.assertTrue(all(it["risk_level"] == "High" for it in high_items))

        # Filter by department + min_score / max_score
        dept = high_items[0]["department"]
        resp_dept = self.client.get(
            "/tenders",
            params={"department": dept, "min_score": 50, "max_score": 90, "page_size": 50},
        )
        self.assertEqual(resp_dept.status_code, 200)
        for it in resp_dept.json()["items"]:
            self.assertEqual(it["department"], dept)
            self.assertGreaterEqual(it["risk_score"], 50.0)
            self.assertLessEqual(it["risk_score"], 90.0)

        # Filter by vendor_id
        resp_vendor = self.client.get("/tenders?vendor_id=VND-0002&page_size=50")
        self.assertEqual(resp_vendor.status_code, 200)
        self.assertGreater(resp_vendor.json()["total"], 0)

    def test_tender_detail_evidence_panel_and_404(self) -> None:
        top_tid = self.client.get("/tenders?page=1&page_size=1").json()["items"][0]["tender_id"]
        resp = self.client.get(f"/tenders/{top_tid}")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()

        self.assertEqual(body["tender"]["tender_id"], top_tid)
        self.assertGreaterEqual(len(body["bids"]), 3)
        self.assertEqual(len(body["rule_screens"]), 4)
        self.assertIn("anomaly_score", body["anomaly"])
        self.assertIn("top_anomaly_features", body["anomaly"])
        self.assertGreater(len(body["bidder_clusters"]), 0)
        # Ensure ground-truth labels are never leaked in API payload
        self.assertNotIn("is_collusive", body["tender"])
        self.assertNotIn("pattern_type", body["tender"])

        resp_404 = self.client.get("/tenders/TND-999999")
        self.assertEqual(resp_404.status_code, 404)

    def test_vendor_detail_and_404(self) -> None:
        resp = self.client.get("/vendors/VND-0002")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["profile"]["vendor_id"], "VND-0002")
        self.assertIn("overall_win_share", body["profile"])
        self.assertIn("cluster_win_share", body["profile"])
        self.assertIn("avg_win_price_gap_vs_estimate", body["profile"])
        self.assertIsInstance(body["flagged_tenders"], list)

        resp_404 = self.client.get("/vendors/VND-999999")
        self.assertEqual(resp_404.status_code, 404)

    def test_vendors_directory_and_recent_tenders(self) -> None:
        # 1. Paginated vendor directory sorted by flagged_tenders desc
        resp = self.client.get("/vendors?page=1&page_size=10")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["total"], 120)
        self.assertEqual(len(body["items"]), 10)
        counts = [it["flagged_tenders_count"] for it in body["items"]]
        self.assertEqual(counts, sorted(counts, reverse=True))
        for it in body["items"]:
            self.assertIn("total_tenders_count", it)
            self.assertNotIn("is_collusive", it)
            self.assertNotIn("pattern_type", it)

        # 2. suspicious_only=true filter
        resp_susp = self.client.get("/vendors?suspicious_only=true&page_size=100")
        self.assertEqual(resp_susp.status_code, 200)
        susp_items = resp_susp.json()["items"]
        self.assertGreater(len(susp_items), 0)
        self.assertLess(len(susp_items), 120)
        self.assertTrue(all(it["in_suspicious_cluster"] for it in susp_items))

        # 3. Search filter by vendor_id substring
        target_vid = susp_items[0]["vendor_id"]
        resp_search = self.client.get(f"/vendors?search={target_vid}")
        self.assertEqual(resp_search.status_code, 200)
        self.assertEqual(resp_search.json()["total"], 1)
        self.assertEqual(resp_search.json()["items"][0]["vendor_id"], target_vid)

        # 4. GET /vendors/{id} includes recent_tenders sorted by risk_score desc & zero label leakage
        detail = self.client.get(f"/vendors/{target_vid}").json()
        recent = detail["recent_tenders"]
        self.assertGreater(len(recent), 0)
        scores = [t["risk_score"] for t in recent]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for t in recent:
            for field in (
                "tender_id",
                "department",
                "risk_score",
                "risk_level",
                "bid_price",
                "is_winner",
                "review_status",
            ):
                self.assertIn(field, t)
            self.assertNotIn("is_collusive", t)
            self.assertNotIn("pattern_type", t)

    def test_graph_endpoint_suspicious_and_full_modes(self) -> None:
        # Default: suspicious_only=True -> compact readable subgraph
        resp_susp = self.client.get("/graph")
        self.assertEqual(resp_susp.status_code, 200)
        g_susp = resp_susp.json()
        self.assertIn("nodes", g_susp)
        self.assertIn("links", g_susp)
        self.assertGreater(len(g_susp["nodes"]), 0)
        self.assertLess(len(g_susp["nodes"]), 120)
        self.assertTrue(all(n["is_suspicious"] for n in g_susp["nodes"]))

        # Full graph mode
        resp_full = self.client.get("/graph?suspicious_only=false")
        self.assertEqual(resp_full.status_code, 200)
        g_full = resp_full.json()
        self.assertEqual(len(g_full["nodes"]), 120)
        self.assertGreater(len(g_full["links"]), len(g_susp["links"]))

    def test_export_csv_schema_filtering_and_no_label_leakage(self) -> None:
        resp_all = self.client.get("/export")
        self.assertEqual(resp_all.status_code, 200)
        self.assertIn("text/csv", resp_all.headers.get("content-type", ""))
        self.assertIn(
            "tenderguard_audit_report.csv",
            resp_all.headers.get("content-disposition", ""),
        )
        df_all = pd.read_csv(io.StringIO(resp_all.text))
        self.assertEqual(tuple(df_all.columns), EXPORT_COLUMNS)
        self.assertEqual(len(df_all), 650)
        self.assertNotIn("is_collusive", df_all.columns)
        self.assertNotIn("pattern_type", df_all.columns)

        # Filtered export: risk_level=High
        resp_high = self.client.get("/export?risk_level=High")
        self.assertEqual(resp_high.status_code, 200)
        df_high = pd.read_csv(io.StringIO(resp_high.text))
        self.assertGreater(len(df_high), 0)
        self.assertLess(len(df_high), 650)
        self.assertTrue((df_high["risk_level"] == "High").all())

    def test_upload_happy_path_refreshes_stats_and_tenders(self) -> None:
        # Use an isolated app instance and temp DB so we don't mutate the shared class client
        with tempfile.TemporaryDirectory() as tmpdir:
            isolated_client = TestClient(
                create_app(data_dir="data/", reviews_db_path=Path(tmpdir) / "up.db")
            )
            ds = generate_dataset(n_clean=40, n_collusive=12, n_vendors=40, seed=77, out_dir=None)

            files = {
                "tenders_file": ("tenders.csv", ds.tenders.to_csv(index=False).encode("utf-8"), "text/csv"),
                "bids_file": ("bids.csv", ds.bids.to_csv(index=False).encode("utf-8"), "text/csv"),
                "vendors_file": ("vendors.csv", ds.vendors.to_csv(index=False).encode("utf-8"), "text/csv"),
            }
            resp = isolated_client.post("/upload", files=files)
            self.assertEqual(resp.status_code, 200, resp.text)
            stats = resp.json()
            self.assertEqual(stats["total_tenders"], 52)
            self.assertEqual(stats["total_vendors"], 40)
            self.assertEqual(stats["review_counts"]["Unreviewed"], 52)

            # Subsequent GET /tenders reflects the newly uploaded 52-tender dataset
            tenders_resp = isolated_client.get("/tenders?page=1&page_size=100")
            self.assertEqual(tenders_resp.status_code, 200)
            self.assertEqual(tenders_resp.json()["total"], 52)

    def test_upload_rejects_missing_columns_and_label_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            isolated_client = TestClient(
                create_app(data_dir="data/", reviews_db_path=Path(tmpdir) / "bad.db")
            )
            ds = generate_dataset(n_clean=20, n_collusive=8, n_vendors=30, seed=11, out_dir=None)

            # 1. Missing required column in tenders_file -> HTTP 400
            bad_tenders = ds.tenders.drop(columns=["estimated_cost"])
            resp_missing = isolated_client.post(
                "/upload",
                files={
                    "tenders_file": ("tenders.csv", bad_tenders.to_csv(index=False).encode("utf-8"), "text/csv"),
                    "bids_file": ("bids.csv", ds.bids.to_csv(index=False).encode("utf-8"), "text/csv"),
                    "vendors_file": ("vendors.csv", ds.vendors.to_csv(index=False).encode("utf-8"), "text/csv"),
                },
            )
            self.assertEqual(resp_missing.status_code, 400)
            self.assertIn("estimated_cost", resp_missing.json()["detail"])

            # 2. Label leakage (is_collusive included in tenders_file) -> HTTP 400
            leaked_tenders = ds.tenders.copy()
            leaked_tenders["is_collusive"] = ds.labels["is_collusive"]
            resp_leak = isolated_client.post(
                "/upload",
                files={
                    "tenders_file": ("tenders.csv", leaked_tenders.to_csv(index=False).encode("utf-8"), "text/csv"),
                    "bids_file": ("bids.csv", ds.bids.to_csv(index=False).encode("utf-8"), "text/csv"),
                    "vendors_file": ("vendors.csv", ds.vendors.to_csv(index=False).encode("utf-8"), "text/csv"),
                },
            )
            self.assertEqual(resp_leak.status_code, 400)
            self.assertIn("is_collusive", resp_leak.json()["detail"])

    def test_reviews_default_patch_persistence_validation_and_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "reviews.db"
            client = TestClient(create_app(data_dir="data/", reviews_db_path=db_path))

            # 1. Default state is Unreviewed
            top_item = client.get("/tenders?page=1&page_size=1").json()["items"][0]
            tid = top_item["tender_id"]
            self.assertEqual(top_item["review_status"], "Unreviewed")

            stats_before = client.get("/stats").json()
            self.assertEqual(stats_before["review_counts"]["Unreviewed"], 650)
            self.assertEqual(stats_before["review_counts"]["Escalated"], 0)

            # 2. PATCH happy path persists status + notes
            patch_resp = client.patch(
                f"/tenders/{tid}/review",
                json={
                    "review_status": "Escalated",
                    "auditor_notes": "Referred to vigilance cell for bid rotation.",
                },
            )
            self.assertEqual(patch_resp.status_code, 200, patch_resp.text)
            saved = patch_resp.json()
            self.assertEqual(saved["tender_id"], tid)
            self.assertEqual(saved["review_status"], "Escalated")
            self.assertIn("vigilance cell", saved["auditor_notes"])
            self.assertIsNotNone(saved["updated_at"])

            # 3. Persists across subsequent GET /tenders/{id}, GET /stats, and GET /tenders?review_status=Escalated
            detail = client.get(f"/tenders/{tid}").json()
            self.assertEqual(detail["review"]["review_status"], "Escalated")
            self.assertIn("vigilance cell", detail["review"]["auditor_notes"])

            stats_after = client.get("/stats").json()
            self.assertEqual(stats_after["review_counts"]["Escalated"], 1)
            self.assertEqual(stats_after["review_counts"]["Unreviewed"], 649)

            filtered = client.get("/tenders?review_status=Escalated").json()
            self.assertEqual(filtered["total"], 1)
            self.assertEqual(filtered["items"][0]["tender_id"], tid)

            # 4. GET /export?review_status=Escalated includes review_status & auditor_notes, zero labels
            exp = client.get("/export?review_status=Escalated")
            self.assertEqual(exp.status_code, 200)
            exp_df = pd.read_csv(io.StringIO(exp.text))
            self.assertEqual(len(exp_df), 1)
            self.assertEqual(exp_df.loc[0, "review_status"], "Escalated")
            self.assertIn("vigilance cell", str(exp_df.loc[0, "auditor_notes"]))
            self.assertNotIn("is_collusive", exp_df.columns)
            self.assertNotIn("pattern_type", exp_df.columns)

            # 5. Invalid review_status -> 422, unknown tender_id -> 404
            bad_status = client.patch(
                f"/tenders/{tid}/review",
                json={"review_status": "InvalidStatus", "auditor_notes": ""},
            )
            self.assertEqual(bad_status.status_code, 422)

            bad_tid = client.patch(
                "/tenders/TND-999999/review",
                json={"review_status": "Cleared", "auditor_notes": "No issue"},
            )
            self.assertEqual(bad_tid.status_code, 404)

    def test_tender_dossier_html_xss_escaping_404_and_no_label_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "dossier.db"
            client = TestClient(create_app(data_dir="data/", reviews_db_path=db_path))

            top_item = client.get("/tenders?page=1&page_size=1").json()["items"][0]
            tid = top_item["tender_id"]

            # Save XSS payload in auditor_notes
            xss_note = "Check bidder ties <script>alert(1)</script> immediately"
            patch_resp = client.patch(
                f"/tenders/{tid}/review",
                json={"review_status": "Escalated", "auditor_notes": xss_note},
            )
            self.assertEqual(patch_resp.status_code, 200)

            resp = client.get(f"/tenders/{tid}/dossier")
            self.assertEqual(resp.status_code, 200)
            self.assertIn("text/html", resp.headers.get("content-type", ""))
            self.assertIn(
                f'tenderguard_dossier_{tid}.html',
                resp.headers.get("content-disposition", ""),
            )

            html_text = resp.text
            self.assertIn(tid, html_text)
            self.assertIn(top_item["department"], html_text)
            self.assertIn("Escalated", html_text)
            # XSS must be HTML-escaped
            self.assertNotIn("<script>alert(1)</script>", html_text)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_text)
            # Zero label leakage
            self.assertNotIn("is_collusive", html_text)
            self.assertNotIn("pattern_type", html_text)

            # 404 for unknown tender
            resp_404 = client.get("/tenders/TND-999999/dossier")
            self.assertEqual(resp_404.status_code, 404)


if __name__ == "__main__":
    unittest.main()
