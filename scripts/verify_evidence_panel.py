"""Standalone end-to-end verification script for TenderGuard Module 5 API & evidence panel."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any

import pandas as pd
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tenderguard.api import create_app

FORBIDDEN_LABEL_KEYS = {"is_collusive", "pattern_type"}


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
    tenders_csv = pd.read_csv(data_dir / "tenders.csv")
    bids_csv = pd.read_csv(data_dir / "bids.csv")
    vendors_csv = pd.read_csv(data_dir / "vendors.csv")

    client = TestClient(create_app(data_dir=data_dir))

    # 1. Verify /stats against raw CSV counts
    stats_resp = client.get("/stats")
    assert stats_resp.status_code == 200, f"/stats failed: {stats_resp.status_code}"
    stats = stats_resp.json()
    _assert_no_label_leakage(stats, "/stats")
    assert stats["total_tenders"] == len(tenders_csv)
    assert stats["total_vendors"] == len(vendors_csv)
    print("=== 1. /stats vs Raw CSV Counts ===")
    print(f"  total_tenders : API={stats['total_tenders']} | CSV={len(tenders_csv)} [MATCH]")
    print(f"  total_vendors : API={stats['total_vendors']} | CSV={len(vendors_csv)} [MATCH]")
    print(f"  flagged_by_level : {stats['flagged_by_level']}")
    print(f"  suspicious_clusters_count : {stats['suspicious_clusters_count']}")

    # 2. Query GET /tenders?risk_level=High and pick top High-risk tender
    high_resp = client.get("/tenders", params={"risk_level": "High", "page": 1, "page_size": 10})
    assert high_resp.status_code == 200, f"/tenders?risk_level=High failed: {high_resp.status_code}"
    high_body = high_resp.json()
    _assert_no_label_leakage(high_body, "/tenders?risk_level=High")
    assert high_body["total"] > 0 and len(high_body["items"]) > 0, "No High-risk tenders returned"

    top_item = high_body["items"][0]
    top_tid = str(top_item["tender_id"])
    print(f"\n=== 2. Top High-Risk Tender: {top_tid} (score={top_item['risk_score']}, level={top_item['risk_level']}) ===")

    # 3. Fetch GET /tenders/{id} and cross-check against raw CSVs
    detail_resp = client.get(f"/tenders/{top_tid}")
    assert detail_resp.status_code == 200, f"/tenders/{top_tid} failed: {detail_resp.status_code}"
    detail = detail_resp.json()
    _assert_no_label_leakage(detail, f"/tenders/{top_tid}")

    api_tender = detail["tender"]
    csv_tender = tenders_csv.loc[tenders_csv["tender_id"].astype(str) == top_tid].iloc[0]

    print("\n--- Tender Metadata (API vs tenders.csv) ---")
    for field in ("tender_id", "department", "category", "district", "estimated_cost", "published_date", "closing_date"):
        api_val = api_tender[field]
        csv_val = float(csv_tender[field]) if field == "estimated_cost" else str(csv_tender[field])
        assert api_val == csv_val, f"Mismatch on {field}: API={api_val!r} vs CSV={csv_val!r}"
        print(f"  {field:15s}: API={api_val} | CSV={csv_val} [MATCH]")

    # Cross-check bids and enriched vendor metadata
    csv_bids = (
        bids_csv.loc[bids_csv["tender_id"].astype(str) == top_tid]
        .sort_values("rank")
        .reset_index(drop=True)
    )
    vendors_idx = vendors_csv.set_index(vendors_csv["vendor_id"].astype(str))
    api_bids = detail["bids"]
    assert len(api_bids) == len(csv_bids), f"Bid count mismatch: API={len(api_bids)} vs CSV={len(csv_bids)}"

    print(f"\n--- Bids & Vendor Info ({len(api_bids)} bids: API vs bids.csv + vendors.csv) ---")
    for idx, api_b in enumerate(api_bids):
        csv_b = csv_bids.iloc[idx]
        vid = str(csv_b["bidder_id"])
        csv_v = vendors_idx.loc[vid]

        assert api_b["bidder_id"] == vid
        assert abs(float(api_b["quoted_price"]) - float(csv_b["quoted_price"])) < 1e-6
        assert int(api_b["rank"]) == int(csv_b["rank"])
        assert bool(api_b["is_winner"]) == bool(csv_b["is_winner"])
        assert api_b["vendor_name"] == str(csv_v["name"])
        assert api_b["registration_class"] == str(csv_v["registration_class"])
        assert api_b["district"] == str(csv_v["district"])
        assert int(api_b["participation_count"]) == int(csv_v["participation_count"])

        print(
            f"  Rank {api_b['rank']} | {vid} ({api_b['vendor_name']}) | "
            f"API price={api_b['quoted_price']:,.2f} == CSV price={float(csv_b['quoted_price']):,.2f} | "
            f"winner={api_b['is_winner']} | cluster=C{api_b['cluster_id']} [MATCH]"
        )

    # 4. Verify GET /graph (default suspicious_only=true)
    graph_resp = client.get("/graph")
    assert graph_resp.status_code == 200, f"/graph failed: {graph_resp.status_code}"
    graph_data = graph_resp.json()
    _assert_no_label_leakage(graph_data, "/graph")

    nodes = graph_data.get("nodes", [])
    links = graph_data.get("links", [])
    assert len(nodes) > 0, "/graph returned 0 nodes"
    assert len(links) > 0, "/graph returned 0 links"

    node_ids = set()
    cluster_ids = set()
    for n in nodes:
        assert "id" in n and "cluster_id" in n and "is_suspicious" in n
        assert bool(n["is_suspicious"]) is True, f"Non-suspicious node returned under default suspicious_only=true: {n['id']}"
        node_ids.add(str(n["id"]))
        cluster_ids.add(int(n["cluster_id"]))

    for e in links:
        assert str(e["source"]) in node_ids, f"Link source {e['source']} missing from nodes"
        assert str(e["target"]) in node_ids, f"Link target {e['target']} missing from nodes"
        assert int(e["weight"]) >= 1

    print("\n=== 3. /graph (default suspicious_only=true) ===")
    print(f"  nodes       : {len(nodes)} (all is_suspicious=True)")
    print(f"  links       : {len(links)} (all endpoints valid, weight >= 1)")
    print(f"  cluster_ids : {sorted(cluster_ids)}")
    print("  label_leakage : NONE (is_collusive & pattern_type absent everywhere)")
    print("\nALL END-TO-END EVIDENCE PANEL & GRAPH VERIFICATIONS PASSED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
