"""Standalone end-to-end verification script for TenderGuard's 4 forensic novelties.

Exercises:
  1. Human-in-the-Loop Active Learning Re-Ranking (GET /tenders?use_feedback=true)
  2. Counterfactual "What-If" Bid Simulator (POST /tenders/{id}/simulate)
  3. Estimated Public Overcharge / Fiscal Impact Estimator (GET /stats, /tenders/{id})
  4. Temporal Ring Replay & Win-Rotation Timeline (GET /graph?up_to_period=..., /rings/timeline)

Uses an isolated temporary SQLite reviews DB so data/audit_reviews.db is never mutated.
"""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
from typing import Any

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tenderguard.api import create_app

FORBIDDEN_LABEL_KEYS = {"is_collusive", "pattern_type"}
VALID_BASELINE_SCOPES = {"category+district", "category", "global"}


def _assert_no_label_leakage(obj: Any, path: str = "root") -> None:
    if isinstance(obj, dict):
        leaked = FORBIDDEN_LABEL_KEYS & set(obj.keys())
        assert not leaked, f"Label leakage at {path}: {sorted(leaked)}"
        for k, v in obj.items():
            _assert_no_label_leakage(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_label_leakage(item, f"{path}[{idx}]")


def main() -> int:
    data_dir = REPO_ROOT / "data"

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_db = Path(tmpdir) / "verify_novelties_reviews.db"
        client = TestClient(create_app(data_dir=data_dir, reviews_db_path=tmp_db))

        # Fetch top High-risk tenders to drive Novelty 1–3 checks
        high_resp = client.get(
            "/tenders", params={"risk_level": "High", "page": 1, "page_size": 20}
        )
        assert high_resp.status_code == 200, f"/tenders failed: {high_resp.status_code}"
        high_body = high_resp.json()
        _assert_no_label_leakage(high_body, "/tenders?risk_level=High")
        assert high_body["total"] > 0 and len(high_body["items"]) > 0

        top_tid = str(high_body["items"][0]["tender_id"])

        # ------------------------------------------------------------------
        # 1. Novelty 1: Active Learning Re-Ranking
        # ------------------------------------------------------------------
        patch_resp = client.patch(
            f"/tenders/{top_tid}/review",
            json={
                "review_status": "Escalated",
                "auditor_notes": "Verification script escalation",
            },
        )
        assert patch_resp.status_code == 200, f"PATCH review failed: {patch_resp.text}"
        _assert_no_label_leakage(patch_resp.json(), f"PATCH /tenders/{top_tid}/review")

        fb_resp = client.get(
            "/tenders", params={"use_feedback": "true", "page": 1, "page_size": 100}
        )
        assert fb_resp.status_code == 200, f"/tenders?use_feedback=true failed"
        fb_body = fb_resp.json()
        _assert_no_label_leakage(fb_body, "/tenders?use_feedback=true")

        assert fb_body["feedback_active"] is True
        assert fb_body["feedback_summary"] == {"escalated_count": 1, "cleared_count": 0}
        boosted = [
            it
            for it in fb_body["items"]
            if it["tender_id"] != top_tid
            and it["feedback_delta"] > 0.0
            and bool(it["feedback_reason"])
        ]
        assert len(boosted) > 0, "Expected at least one feature-similar tender boosted"
        top_boost = max(boosted, key=lambda it: it["feedback_delta"])

        print("=== 1. Active Learning Re-Ranking (use_feedback=true) ===")
        print(f"  escalated_tender : {top_tid}")
        print(f"  feedback_summary : {fb_body['feedback_summary']}")
        print(
            f"  boosted_tenders  : {len(boosted)} in top 100 | "
            f"max boost={top_boost['tender_id']} (+{top_boost['feedback_delta']:.2f}) "
            f"-> {top_boost['feedback_reason']} [PASS]"
        )

        # ------------------------------------------------------------------
        # 2. Novelty 2: Counterfactual "What-If" Bid Simulator
        # ------------------------------------------------------------------
        sim_target_detail = None
        for item in high_body["items"]:
            d_resp = client.get(f"/tenders/{item['tender_id']}")
            assert d_resp.status_code == 200
            d = d_resp.json()
            if len(d["bids"]) >= 3:
                sim_target_detail = d
                break
        assert sim_target_detail is not None, "No High-risk tender with >= 3 bids found"
        sim_tid = str(sim_target_detail["tender"]["tender_id"])
        orig_score = float(sim_target_detail["tender"]["risk_score"])
        non_winners = [b for b in sim_target_detail["bids"] if not b["is_winner"]]
        assert len(non_winners) > 0, "No non-winning bidder found to drop"
        dropped_vid = str(non_winners[-1]["bidder_id"])

        sim_resp = client.post(
            f"/tenders/{sim_tid}/simulate",
            json={"bids": [{"vendor_id": dropped_vid, "drop": True}]},
        )
        assert sim_resp.status_code == 200, f"POST /simulate failed: {sim_resp.text}"
        sim_body = sim_resp.json()
        _assert_no_label_leakage(sim_body, f"/tenders/{sim_tid}/simulate")

        for key in ("original", "simulated", "delta", "summary"):
            assert key in sim_body, f"Missing '{key}' in /simulate response"
        assert isinstance(sim_body["summary"], str) and len(sim_body["summary"]) > 0

        # Confirm live store immutability
        after_sim_detail = client.get(f"/tenders/{sim_tid}").json()
        assert float(after_sim_detail["tender"]["risk_score"]) == orig_score
        assert len(after_sim_detail["bids"]) == len(sim_target_detail["bids"])

        print("\n=== 2. Counterfactual What-If Bid Simulator ===")
        print(f"  target_tender    : {sim_tid} (dropped non-winner {dropped_vid})")
        print(
            f"  before -> after  : {sim_body['original']['risk_score']:.2f} "
            f"({sim_body['original']['risk_level']}) -> "
            f"{sim_body['simulated']['risk_score']:.2f} "
            f"({sim_body['simulated']['risk_level']}) "
            f"[delta={sim_body['delta']['risk_score_delta']:+.2f}]"
        )
        print(f"  summary          : {sim_body['summary']}")
        print(f"  store_immutable  : live score still {orig_score:.2f} [PASS]")

        # ------------------------------------------------------------------
        # 3. Novelty 3: Estimated Public Overcharge (Fiscal Impact Estimator)
        # ------------------------------------------------------------------
        stats_resp = client.get("/stats")
        assert stats_resp.status_code == 200
        stats = stats_resp.json()
        _assert_no_label_leakage(stats, "/stats")

        tot_ov = float(stats["total_flagged_overcharge"])
        high_ov = float(stats["high_risk_overcharge"])
        assert tot_ov >= high_ov >= 0.0, (
            f"Invalid overcharge invariant: total={tot_ov}, high={high_ov}"
        )

        fi = after_sim_detail["fiscal_impact"]
        _assert_no_label_leakage(fi, f"/tenders/{sim_tid}.fiscal_impact")
        assert fi["baseline_scope"] in VALID_BASELINE_SCOPES
        assert float(fi["estimated_overcharge"]) >= 0.0

        print("\n=== 3. Fiscal Impact Overcharge Estimator ===")
        print(f"  total_flagged_overcharge : {tot_ov:,.2f}")
        print(f"  high_risk_overcharge     : {high_ov:,.2f} (total >= high >= 0) [PASS]")
        print(
            f"  sample ({sim_tid})       : win={fi['win_price']:,.2f} | "
            f"baseline={fi['expected_win_price']:,.2f} ({fi['baseline_scope']}) | "
            f"overcharge={fi['estimated_overcharge']:,.2f} (+{fi['overcharge_pct']:.1f}%) [PASS]"
        )

        # ------------------------------------------------------------------
        # 4. Novelty 4: Temporal Ring Replay & Win-Rotation Timeline
        # ------------------------------------------------------------------
        full_graph = client.get("/graph").json()
        _assert_no_label_leakage(full_graph, "/graph")
        periods = full_graph["available_periods"]
        assert len(periods) >= 2 and periods == sorted(periods)

        prev_tenders = -1
        prev_edges = -1
        for p in periods:
            gp = client.get("/graph", params={"up_to_period": p}).json()
            _assert_no_label_leakage(gp, f"/graph?up_to_period={p}")
            ps = gp["period_summary"]
            assert ps["up_to_period"] == p
            assert ps["tenders_count"] >= prev_tenders
            assert ps["active_edges"] >= prev_edges
            prev_tenders = ps["tenders_count"]
            prev_edges = ps["active_edges"]

        tl_resp = client.get("/rings/timeline")
        assert tl_resp.status_code == 200
        tl = tl_resp.json()
        _assert_no_label_leakage(tl, "/rings/timeline")
        assert len(tl["clusters"]) > 0
        for c in tl["clusters"]:
            dates = [ev["published_date"] for ev in c["events"]]
            assert dates == sorted(dates), f"Cluster C{c['cluster_id']} events not chronological"

        print("\n=== 4. Temporal Ring Replay & Win-Rotation Timeline ===")
        print(f"  available_periods  : {periods[0]} .. {periods[-1]} ({len(periods)} quarters)")
        print(
            f"  monotonic_growth   : tenders={prev_tenders}, edges={prev_edges} "
            f"(non-decreasing across all quarters) [PASS]"
        )
        print(
            f"  suspicious_rings   : {len(tl['clusters'])} clusters, "
            f"all win-rotation events strictly chronological [PASS]"
        )

        print("\n=== 5. Zero Label Leakage ===")
        print("  is_collusive & pattern_type absent across all 4 novelty endpoints [PASS]")
        print("\nALL END-TO-END FORENSIC NOVELTY VERIFICATIONS PASSED.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
