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

    def test_feedback_reranking_active_learning_and_no_label_leakage(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "feedback.db"
            client = TestClient(create_app(data_dir="data/", reviews_db_path=db_path))

            # 1. use_feedback=true with no reviews -> feedback_delta == 0.0 everywhere
            empty_fb = client.get("/tenders?use_feedback=true&page=1&page_size=25").json()
            self.assertFalse(empty_fb["feedback_active"])
            self.assertEqual(
                empty_fb["feedback_summary"],
                {"escalated_count": 0, "cleared_count": 0},
            )
            for item in empty_fb["items"]:
                self.assertEqual(item["feedback_delta"], 0.0)
                self.assertEqual(item["adjusted_risk_score"], item["risk_score"])
                self.assertEqual(item["feedback_reason"], "")
                self.assertNotIn("is_collusive", item)
                self.assertNotIn("pattern_type", item)

            # 2. Mark top High-risk tender as Escalated -> boosts feature-similar unreviewed tenders
            top_tid = empty_fb["items"][0]["tender_id"]
            esc_resp = client.patch(
                f"/tenders/{top_tid}/review",
                json={"review_status": "Escalated", "auditor_notes": "Confirmed pattern"},
            )
            self.assertEqual(esc_resp.status_code, 200)

            after_esc = client.get("/tenders?use_feedback=true&page=1&page_size=100").json()
            self.assertTrue(after_esc["feedback_active"])
            self.assertEqual(
                after_esc["feedback_summary"],
                {"escalated_count": 1, "cleared_count": 0},
            )
            # Sorted by adjusted_risk_score descending
            adj_scores = [it["adjusted_risk_score"] for it in after_esc["items"]]
            self.assertEqual(adj_scores, sorted(adj_scores, reverse=True))

            boosted_unreviewed = [
                it
                for it in after_esc["items"]
                if it["tender_id"] != top_tid
                and it["review_status"] == "Unreviewed"
                and it["feedback_delta"] > 0.0
            ]
            self.assertGreater(len(boosted_unreviewed), 0)
            self.assertIn("Escalated", boosted_unreviewed[0]["feedback_reason"])
            self.assertIn("cosine=", boosted_unreviewed[0]["feedback_reason"])
            for it in after_esc["items"]:
                self.assertGreaterEqual(it["feedback_delta"], -15.0)
                self.assertLessEqual(it["feedback_delta"], 15.0)
                self.assertGreaterEqual(it["adjusted_risk_score"], 0.0)
                self.assertLessEqual(it["adjusted_risk_score"], 100.0)
                self.assertNotIn("is_collusive", it)
                self.assertNotIn("pattern_type", it)

            # 3. Reset top_tid to Cleared (so only Cleared feedback exists) -> suppresses similar unreviewed tenders
            clr_resp = client.patch(
                f"/tenders/{top_tid}/review",
                json={"review_status": "Cleared", "auditor_notes": "Benign framework bid"},
            )
            self.assertEqual(clr_resp.status_code, 200)

            after_clr = client.get("/tenders?use_feedback=true&page=1&page_size=100").json()
            self.assertTrue(after_clr["feedback_active"])
            self.assertEqual(
                after_clr["feedback_summary"],
                {"escalated_count": 0, "cleared_count": 1},
            )
            suppressed_unreviewed = [
                it
                for it in after_clr["items"]
                if it["tender_id"] != top_tid
                and it["review_status"] == "Unreviewed"
                and it["feedback_delta"] < 0.0
            ]
            self.assertGreater(len(suppressed_unreviewed), 0)
            self.assertIn("Cleared", suppressed_unreviewed[0]["feedback_reason"])
            self.assertIn("cosine=", suppressed_unreviewed[0]["feedback_reason"])

    def test_counterfactual_simulator_immutability_validation_and_no_label_leakage(
        self,
    ) -> None:
        # Pick a High-risk tender with >= 3 bids so we can drop 1 and modify another
        high_items = self.client.get(
            "/tenders?risk_level=High&page=1&page_size=20"
        ).json()["items"]
        target_detail = None
        for item in high_items:
            d = self.client.get(f"/tenders/{item['tender_id']}").json()
            if len(d["bids"]) >= 3:
                target_detail = d
                break
        self.assertIsNotNone(target_detail)
        tid = target_detail["tender"]["tender_id"]
        orig_bids = target_detail["bids"]
        orig_score = target_detail["tender"]["risk_score"]

        # 1. Happy path: drop 1 losing bidder and adjust another bid price
        mods = [
            {
                "vendor_id": orig_bids[0]["bidder_id"],
                "bid_price": round(orig_bids[0]["quoted_price"] * 0.88, 2),
                "drop": False,
            },
            {
                "vendor_id": orig_bids[-1]["bidder_id"],
                "bid_price": orig_bids[-1]["quoted_price"],
                "drop": True,
            },
        ]
        sim_resp = self.client.post(f"/tenders/{tid}/simulate", json={"bids": mods})
        self.assertEqual(sim_resp.status_code, 200, sim_resp.text)
        body = sim_resp.json()

        self.assertEqual(body["tender_id"], tid)
        for section in ("original", "simulated"):
            self.assertIn(section, body)
            for key in (
                "risk_score",
                "risk_level",
                "anomaly_score",
                "flags_triggered",
                "combined_reason",
            ):
                self.assertIn(key, body[section])
            self.assertNotIn("is_collusive", body[section])
            self.assertNotIn("pattern_type", body[section])

        for key in ("risk_score_delta", "level_changed", "flags_removed", "flags_added"):
            self.assertIn(key, body["delta"])
        self.assertAlmostEqual(
            body["delta"]["risk_score_delta"],
            round(body["simulated"]["risk_score"] - body["original"]["risk_score"], 2),
            places=2,
        )
        self.assertIsInstance(body["summary"], str)
        self.assertGreater(len(body["summary"]), 10)
        self.assertNotIn("is_collusive", str(body))
        self.assertNotIn("pattern_type", str(body))

        # 2. Store immutability: live GET /tenders/{tid} is completely unchanged
        after_detail = self.client.get(f"/tenders/{tid}").json()
        self.assertEqual(after_detail["tender"]["risk_score"], orig_score)
        self.assertEqual(len(after_detail["bids"]), len(orig_bids))
        self.assertEqual(
            [b["quoted_price"] for b in after_detail["bids"]],
            [b["quoted_price"] for b in orig_bids],
        )

        # 3. Validation: 404 unknown tender
        resp_404 = self.client.post(
            "/tenders/TND-999999/simulate", json={"bids": []}
        )
        self.assertEqual(resp_404.status_code, 404)

        # 4. Validation: dropping too many bids (<2 remaining) -> 400
        drop_all_but_one = [
            {"vendor_id": b["bidder_id"], "bid_price": b["quoted_price"], "drop": True}
            for b in orig_bids[1:]
        ]
        resp_too_few = self.client.post(
            f"/tenders/{tid}/simulate", json={"bids": drop_all_but_one}
        )
        self.assertEqual(resp_too_few.status_code, 400)

        # 5. Validation: non-positive bid_price -> 422
        resp_bad_price = self.client.post(
            f"/tenders/{tid}/simulate",
            json={
                "bids": [
                    {
                        "vendor_id": orig_bids[0]["bidder_id"],
                        "bid_price": -500.0,
                        "drop": False,
                    }
                ]
            },
        )
        self.assertEqual(resp_bad_price.status_code, 422)

    def test_fiscal_impact_stats_sorting_analytics_export_dossier_and_no_label_leakage(
        self,
    ) -> None:
        stats = self.client.get("/stats").json()
        self.assertIn("total_flagged_overcharge", stats)
        self.assertIn("high_risk_overcharge", stats)
        self.assertGreaterEqual(stats["total_flagged_overcharge"], 0.0)
        self.assertGreaterEqual(
            stats["total_flagged_overcharge"], stats["high_risk_overcharge"]
        )

        # Fetch all Medium and High tenders via /tenders and reconcile exact overcharge sums
        flagged_sum = 0.0
        high_sum = 0.0
        for lvl in ("High", "Medium"):
            page = 1
            while True:
                body = self.client.get(
                    f"/tenders?risk_level={lvl}&page={page}&page_size=100"
                ).json()
                for it in body["items"]:
                    self.assertIn("estimated_overcharge", it)
                    self.assertIn("overcharge_pct", it)
                    self.assertGreaterEqual(it["estimated_overcharge"], 0.0)
                    self.assertGreaterEqual(it["overcharge_pct"], 0.0)
                    flagged_sum += it["estimated_overcharge"]
                    if lvl == "High":
                        high_sum += it["estimated_overcharge"]
                if page >= body["total_pages"]:
                    break
                page += 1

        self.assertAlmostEqual(
            stats["total_flagged_overcharge"], round(flagged_sum, 2), places=2
        )
        self.assertAlmostEqual(
            stats["high_risk_overcharge"], round(high_sum, 2), places=2
        )

        # Sorting by estimated_overcharge descending works
        sorted_resp = self.client.get(
            "/tenders?sort_by=estimated_overcharge&sort_dir=desc&page=1&page_size=30"
        ).json()
        ov_vals = [it["estimated_overcharge"] for it in sorted_resp["items"]]
        self.assertEqual(ov_vals, sorted(ov_vals, reverse=True))
        top_ov_tid = sorted_resp["items"][0]["tender_id"]

        # GET /tenders/{id} exposes fiscal_impact object with zero label leakage
        detail = self.client.get(f"/tenders/{top_ov_tid}").json()
        self.assertIn("fiscal_impact", detail)
        fi = detail["fiscal_impact"]
        for key in (
            "win_price",
            "expected_win_price",
            "estimated_overcharge",
            "overcharge_pct",
            "baseline_ratio",
            "baseline_scope",
        ):
            self.assertIn(key, fi)
        self.assertIn(fi["baseline_scope"], ("category+district", "category", "global"))
        self.assertGreaterEqual(fi["estimated_overcharge"], 0.0)
        self.assertNotIn("is_collusive", fi)
        self.assertNotIn("pattern_type", fi)

        # GET /analytics includes estimated_overcharge in by_department, by_category, by_district
        analytics = self.client.get("/analytics").json()
        for key in ("by_department", "by_category", "by_district"):
            rows = analytics[key]
            self.assertGreater(len(rows), 0)
            for row in rows:
                self.assertIn("estimated_overcharge", row)
                self.assertGreaterEqual(row["estimated_overcharge"], 0.0)
            self.assertAlmostEqual(
                sum(r["estimated_overcharge"] for r in rows),
                stats["total_flagged_overcharge"],
                places=1,
            )

        # GET /export includes estimated_overcharge and zero label columns
        exp_resp = self.client.get("/export")
        self.assertEqual(exp_resp.status_code, 200)
        exp_df = pd.read_csv(io.StringIO(exp_resp.text))
        self.assertIn("estimated_overcharge", exp_df.columns)
        self.assertNotIn("is_collusive", exp_df.columns)
        self.assertNotIn("pattern_type", exp_df.columns)

        # GET /tenders/{id}/dossier includes Fiscal Impact section and zero label leakage
        dossier_resp = self.client.get(f"/tenders/{top_ov_tid}/dossier")
        self.assertEqual(dossier_resp.status_code, 200)
        self.assertIn("Estimated Public Overcharge", dossier_resp.text)
        self.assertIn("Competitive Baseline", dossier_resp.text)
        self.assertNotIn("is_collusive", dossier_resp.text)
        self.assertNotIn("pattern_type", dossier_resp.text)

    def test_temporal_graph_replay_and_rings_timeline_no_label_leakage(self) -> None:
        # 1. Default /graph returns available_periods (sorted) and period_summary
        full_graph = self.client.get("/graph").json()
        self.assertIn("available_periods", full_graph)
        self.assertIn("period_summary", full_graph)
        periods = full_graph["available_periods"]
        self.assertGreaterEqual(len(periods), 2)
        self.assertEqual(periods, sorted(periods))
        self.assertIsNone(full_graph["period_summary"]["up_to_period"])

        # 2. Cumulative /graph?up_to_period=... shows monotonic tender & edge growth
        prev_tenders = -1
        prev_edges = -1
        for p in periods:
            g_p = self.client.get(f"/graph?up_to_period={p}").json()
            summary = g_p["period_summary"]
            self.assertEqual(summary["up_to_period"], p)
            self.assertGreaterEqual(summary["tenders_count"], prev_tenders)
            self.assertGreaterEqual(summary["active_edges"], prev_edges)
            prev_tenders = summary["tenders_count"]
            prev_edges = summary["active_edges"]
            self.assertNotIn("is_collusive", str(g_p))
            self.assertNotIn("pattern_type", str(g_p))

        self.assertEqual(prev_tenders, full_graph["period_summary"]["tenders_count"])

        # 3. GET /rings/timeline returns non-empty suspicious clusters with chronological events
        tl_resp = self.client.get("/rings/timeline")
        self.assertEqual(tl_resp.status_code, 200)
        tl = tl_resp.json()
        self.assertEqual(tl["available_periods"], periods)
        self.assertGreater(len(tl["clusters"]), 0)

        for cluster in tl["clusters"]:
            for key in (
                "cluster_id",
                "member_count",
                "members",
                "total_ring_tenders",
                "total_estimated_overcharge",
                "events",
            ):
                self.assertIn(key, cluster)
            self.assertGreater(cluster["member_count"], 0)
            self.assertEqual(cluster["total_ring_tenders"], len(cluster["events"]))
            dates = [ev["published_date"] for ev in cluster["events"]]
            self.assertEqual(dates, sorted(dates))
            for ev in cluster["events"]:
                self.assertGreaterEqual(ev["ring_bidders_count"], 2)
                self.assertNotIn("is_collusive", ev)
                self.assertNotIn("pattern_type", ev)

        self.assertNotIn("is_collusive", str(tl))
        self.assertNotIn("pattern_type", str(tl))

    def test_plain_english_summary_in_detail_dossier_and_no_label_leakage(self) -> None:
        # Check High-risk and Low-risk tenders
        for lvl in ("High", "Low"):
            items = self.client.get(
                f"/tenders?risk_level={lvl}&page=1&page_size=1"
            ).json()["items"]
            self.assertGreater(len(items), 0)
            tid = items[0]["tender_id"]

            detail = self.client.get(f"/tenders/{tid}").json()
            self.assertIn("plain_english_summary", detail)
            pes = detail["plain_english_summary"]
            self.assertIsInstance(pes["headline"], str)
            self.assertGreater(len(pes["headline"]), 10)
            self.assertIn(f"{lvl} risk", pes["headline"])
            self.assertIsInstance(pes["why_flagged"], list)
            self.assertGreaterEqual(len(pes["why_flagged"]), 1)
            self.assertLessEqual(len(pes["why_flagged"]), 3)
            self.assertIsInstance(pes["recommended_action"], str)
            self.assertGreater(len(pes["recommended_action"]), 10)
            self.assertNotIn("is_collusive", str(pes))
            self.assertNotIn("pattern_type", str(pes))

            dossier_resp = self.client.get(f"/tenders/{tid}/dossier")
            self.assertEqual(dossier_resp.status_code, 200)
            self.assertIn("In Plain English", dossier_resp.text)
            self.assertIn("Recommended Next Step:", dossier_resp.text)
            self.assertNotIn("is_collusive", dossier_resp.text)
            self.assertNotIn("pattern_type", dossier_resp.text)

    def test_benford_and_round_number_audit_in_analytics_and_no_label_leakage(
        self,
    ) -> None:
        resp = self.client.get("/analytics")
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn("benford_audit", body)
        ba = body["benford_audit"]

        valid_conformity = {
            "Close Conformity",
            "Acceptable Conformity",
            "Marginally Acceptable",
            "Nonconformity",
        }
        for cohort_key in ("all_bids", "flagged_bids", "low_risk_bids"):
            self.assertIn(cohort_key, ba)
            cohort = ba[cohort_key]
            self.assertGreater(cohort["total_bids"], 0)
            self.assertGreaterEqual(cohort["mad"], 0.0)
            self.assertGreaterEqual(cohort["chi_square"], 0.0)
            self.assertIn(cohort["conformity"], valid_conformity)
            digits = cohort["digits"]
            self.assertEqual([d["digit"] for d in digits], list(range(1, 10)))
            obs_sum = sum(d["observed_pct"] for d in digits)
            self.assertAlmostEqual(obs_sum, 100.0, delta=0.5)

        rna = ba["round_number_audit"]
        for div_key in ("divisible_by_1000", "divisible_by_10000"):
            self.assertIn(div_key, rna)
            self.assertGreaterEqual(rna[div_key]["flagged_pct"], 0.0)
            self.assertGreaterEqual(rna[div_key]["low_risk_pct"], 0.0)

        self.assertIsInstance(ba["plain_english_interpretation"], str)
        self.assertGreater(len(ba["plain_english_interpretation"]), 20)
        self.assertNotIn("is_collusive", str(ba))
        self.assertNotIn("pattern_type", str(ba))

    def test_redteam_sandbox_presets_verdicts_immutability_validation_and_no_label_leakage(
        self,
    ) -> None:
        stats_before = self.client.get("/stats").json()

        # 1. GET /sandbox/presets returns 4 presets with valid bid arrays
        presets_resp = self.client.get("/sandbox/presets")
        self.assertEqual(presets_resp.status_code, 200)
        presets_body = presets_resp.json()
        self.assertEqual(len(presets_body["presets"]), 4)
        presets_by_id = {p["id"]: p for p in presets_body["presets"]}
        for pid in (
            "clean_competitive",
            "cover_bidding",
            "identical_pricing",
            "ring_takeover",
        ):
            self.assertIn(pid, presets_by_id)
            self.assertGreaterEqual(len(presets_by_id[pid]["bids"]), 2)
        self.assertNotIn("is_collusive", str(presets_body))
        self.assertNotIn("pattern_type", str(presets_body))

        # 2. Run clean_competitive vs ring_takeover presets
        clean_p = presets_by_id["clean_competitive"]
        clean_resp = self.client.post(
            "/sandbox/test-tender",
            json={
                "department": clean_p["department"],
                "category": clean_p["category"],
                "district": clean_p["district"],
                "estimated_cost": clean_p["estimated_cost"],
                "bids": clean_p["bids"],
            },
        )
        self.assertEqual(clean_resp.status_code, 200, clean_resp.text)
        clean_res = clean_resp.json()
        self.assertEqual(clean_res["tender_id"], "TND-SANDBOX")
        for key in (
            "risk_score",
            "risk_level",
            "rules_score",
            "anomaly_score",
            "flags_triggered",
            "rule_details",
            "top_anomaly_drivers",
            "fiscal_impact",
            "plain_english_summary",
            "layer_verdicts",
            "bids",
        ):
            self.assertIn(key, clean_res)
        self.assertNotIn("is_collusive", str(clean_res))
        self.assertNotIn("pattern_type", str(clean_res))

        ring_p = presets_by_id["ring_takeover"]
        ring_resp = self.client.post(
            "/sandbox/test-tender",
            json={
                "department": ring_p["department"],
                "category": ring_p["category"],
                "district": ring_p["district"],
                "estimated_cost": ring_p["estimated_cost"],
                "bids": ring_p["bids"],
            },
        )
        self.assertEqual(ring_resp.status_code, 200, ring_resp.text)
        ring_res = ring_resp.json()
        self.assertGreater(ring_res["risk_score"], clean_res["risk_score"])
        self.assertGreater(ring_res["layer_verdicts"]["suspicious_ring_members"], 0)
        self.assertTrue(
            ring_res["layer_verdicts"]["rules_triggered"]
            or ring_res["layer_verdicts"]["ml_outlier"]
        )
        self.assertNotIn("is_collusive", str(ring_res))
        self.assertNotIn("pattern_type", str(ring_res))

        # 3. Store immutability: total_tenders unchanged & TND-SANDBOX returns 404
        stats_after = self.client.get("/stats").json()
        self.assertEqual(stats_after["total_tenders"], stats_before["total_tenders"])
        self.assertEqual(self.client.get("/tenders/TND-SANDBOX").status_code, 404)

        # 4. Validation: < 2 bids or non-positive price -> 422
        bad_few = self.client.post(
            "/sandbox/test-tender",
            json={
                "department": clean_p["department"],
                "category": clean_p["category"],
                "district": clean_p["district"],
                "estimated_cost": clean_p["estimated_cost"],
                "bids": [clean_p["bids"][0]],
            },
        )
        self.assertEqual(bad_few.status_code, 422)

        bad_price = self.client.post(
            "/sandbox/test-tender",
            json={
                "department": clean_p["department"],
                "category": clean_p["category"],
                "district": clean_p["district"],
                "estimated_cost": clean_p["estimated_cost"],
                "bids": [
                    {"vendor_id": "VND-0001", "bid_price": -100.0},
                    {"vendor_id": "VND-0002", "bid_price": 100000.0},
                ],
            },
        )
        self.assertEqual(bad_price.status_code, 422)


if __name__ == "__main__":
    unittest.main()
