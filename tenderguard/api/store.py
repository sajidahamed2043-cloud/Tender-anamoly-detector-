"""In-memory read-only data store uniting TenderGuard Modules 1-4 at startup."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import networkx as nx
import pandas as pd

from tenderguard.anomaly_detection import (
    FEATURE_COLUMNS,
    combine_risk_score,
    score_anomalies,
)
from tenderguard.api.benford import compute_benford_analysis
from tenderguard.api.explainer import build_plain_english_summary
from tenderguard.api.feedback_ranker import (
    compute_feedback_scores,
    summarize_feedback_reviews,
)
from tenderguard.api.fiscal_impact import estimate_fiscal_impact
from tenderguard.network_graph import (
    build_all_vendor_profiles,
    build_cobidding_graph,
    detect_clusters,
    export_graph_json,
)
from tenderguard.rule_screens import (
    SCREEN_NAMES,
    combine_screens,
    cover_bid_clustering,
    price_close_to_estimate,
    repeated_bidder_pairs,
    rotating_winners,
)


FORBIDDEN_LABEL_COLUMNS: frozenset[str] = frozenset({"is_collusive", "pattern_type"})

REQUIRED_TENDERS_COLUMNS: frozenset[str] = frozenset(
    {
        "tender_id",
        "department",
        "category",
        "estimated_cost",
        "published_date",
        "closing_date",
        "district",
    }
)
REQUIRED_BIDS_COLUMNS: frozenset[str] = frozenset(
    {"tender_id", "bidder_id", "quoted_price", "rank", "is_winner"}
)
REQUIRED_VENDORS_COLUMNS: frozenset[str] = frozenset(
    {"vendor_id", "name", "registration_class", "district", "participation_count"}
)

EXPORT_COLUMNS: tuple[str, ...] = (
    "tender_id",
    "department",
    "category",
    "district",
    "estimated_cost",
    "estimated_overcharge",
    "risk_score",
    "risk_level",
    "flags_triggered",
    "combined_reason",
    "review_status",
    "auditor_notes",
)


def validate_uploaded_dataframes(
    tenders_df: pd.DataFrame,
    bids_df: pd.DataFrame,
    vendors_df: pd.DataFrame,
) -> None:
    """Validate uploaded CSV DataFrames for required schema and zero label leakage."""
    checks = (
        ("tenders_file", tenders_df, REQUIRED_TENDERS_COLUMNS),
        ("bids_file", bids_df, REQUIRED_BIDS_COLUMNS),
        ("vendors_file", vendors_df, REQUIRED_VENDORS_COLUMNS),
    )
    for fname, df, required in checks:
        cols = set(df.columns)
        leaked = FORBIDDEN_LABEL_COLUMNS & cols
        if leaked:
            raise ValueError(
                f"Label leakage rejected in '{fname}': forbidden column(s) "
                f"{sorted(leaked)} must not be uploaded."
            )
        missing = required - cols
        if missing:
            raise ValueError(
                f"Invalid schema in '{fname}': missing required column(s) "
                f"{sorted(missing)}."
            )
        if len(df) == 0:
            raise ValueError(f"Uploaded '{fname}' is empty.")


class TenderGuardStore:
    """Stateless, read-only cache built from visible CSVs (never reads labels.csv)."""

    def __init__(
        self,
        data_dir: str | Path = "data/",
        *,
        tenders_df: pd.DataFrame | None = None,
        bids_df: pd.DataFrame | None = None,
        vendors_df: pd.DataFrame | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.tenders_df: pd.DataFrame = pd.DataFrame()
        self.bids_df: pd.DataFrame = pd.DataFrame()
        self.vendors_df: pd.DataFrame = pd.DataFrame()

        self.screen_results: dict[str, pd.DataFrame] = {}
        self.rule_df: pd.DataFrame = pd.DataFrame()
        self.anomaly_df: pd.DataFrame = pd.DataFrame()
        self.feature_df: pd.DataFrame = pd.DataFrame()
        self.risk_df: pd.DataFrame = pd.DataFrame()
        self.fiscal_df: pd.DataFrame = pd.DataFrame()
        self.benford_audit: dict[str, Any] = {}

        self.graph: nx.Graph = nx.Graph()
        self.clusters_df: pd.DataFrame = pd.DataFrame()
        self.node_to_cluster: dict[str, int] = {}
        self.vendor_profiles_df: pd.DataFrame = pd.DataFrame()
        self.graph_json: dict[str, Any] = {}

        # Primary cached per-tender table
        self.merged_tenders_df: pd.DataFrame = pd.DataFrame()
        self._tender_bidders: dict[str, set[str]] = {}
        self._vendor_meta: dict[str, dict[str, Any]] = {}
        self._profiles_by_vendor: dict[str, dict[str, Any]] = {}
        self._clusters_by_id: dict[int, dict[str, Any]] = {}
        self._vendor_directory_df: pd.DataFrame = pd.DataFrame()

        if tenders_df is not None and bids_df is not None and vendors_df is not None:
            validate_uploaded_dataframes(tenders_df, bids_df, vendors_df)
            self._compute_from_dataframes(
                tenders_df.copy(), bids_df.copy(), vendors_df.copy()
            )
        else:
            self._load_and_compute()

    @classmethod
    def from_dataframes(
        cls,
        tenders_df: pd.DataFrame,
        bids_df: pd.DataFrame,
        vendors_df: pd.DataFrame,
    ) -> "TenderGuardStore":
        """Build a validated store directly from uploaded in-memory DataFrames."""
        return cls(
            tenders_df=tenders_df,
            bids_df=bids_df,
            vendors_df=vendors_df,
        )

    def _load_and_compute(self) -> None:
        # Load ONLY visible procurement tables (never labels.csv)
        tenders_df = pd.read_csv(self.data_dir / "tenders.csv")
        bids_df = pd.read_csv(self.data_dir / "bids.csv")
        vendors_df = pd.read_csv(self.data_dir / "vendors.csv")
        validate_uploaded_dataframes(tenders_df, bids_df, vendors_df)
        self._compute_from_dataframes(tenders_df, bids_df, vendors_df)

    def _compute_from_dataframes(
        self,
        tenders_df: pd.DataFrame,
        bids_df: pd.DataFrame,
        vendors_df: pd.DataFrame,
    ) -> None:
        self.tenders_df = tenders_df
        self.bids_df = bids_df
        self.vendors_df = vendors_df

        self.tenders_df["tender_id"] = self.tenders_df["tender_id"].astype(str)
        self.bids_df["tender_id"] = self.bids_df["tender_id"].astype(str)
        self.bids_df["bidder_id"] = self.bids_df["bidder_id"].astype(str)
        self.vendors_df["vendor_id"] = self.vendors_df["vendor_id"].astype(str)

        # Module 2: Run all 4 rule screens individually and combine
        self.screen_results = {
            "repeated_bidder_pairs": repeated_bidder_pairs(
                self.tenders_df, self.bids_df, self.vendors_df
            ),
            "rotating_winners": rotating_winners(
                self.tenders_df, self.bids_df, self.vendors_df
            ),
            "cover_bid_clustering": cover_bid_clustering(
                self.tenders_df, self.bids_df, self.vendors_df
            ),
            "price_close_to_estimate": price_close_to_estimate(
                self.tenders_df, self.bids_df, self.vendors_df
            ),
        }
        self.rule_df = combine_screens(
            self.tenders_df,
            self.bids_df,
            self.vendors_df,
            screen_results=self.screen_results,
        )

        # Module 3: Unsupervised Isolation Forest + combined risk score
        self.anomaly_df, self.feature_df = score_anomalies(
            self.tenders_df,
            self.bids_df,
            self.vendors_df,
            verbose=False,
        )
        self.risk_df = combine_risk_score(self.rule_df, self.anomaly_df)
        self.fiscal_df = estimate_fiscal_impact(
            self.tenders_df, self.bids_df, self.risk_df
        )
        self.benford_audit = compute_benford_analysis(self.bids_df, self.risk_df)

        # Module 4: Co-bidding graph, clusters, vendor profiles, node-link JSON
        self.graph = build_cobidding_graph(self.bids_df, self.vendors_df)
        self.clusters_df, self.node_to_cluster = detect_clusters(self.graph)
        self.vendor_profiles_df = build_all_vendor_profiles(
            self.graph, self.clusters_df, self.tenders_df, self.bids_df
        )
        self.graph_json = export_graph_json(self.graph, self.clusters_df)

        # Fast lookup maps
        self._vendor_meta = {
            str(r.vendor_id): {
                "vendor_id": str(r.vendor_id),
                "name": str(r.name),
                "registration_class": str(r.registration_class),
                "district": str(r.district),
                "participation_count": int(r.participation_count),
            }
            for r in self.vendors_df.itertuples(index=False)
        }
        self._profiles_by_vendor = {
            str(rec["vendor_id"]): rec
            for rec in self.vendor_profiles_df.to_dict(orient="records")
        }
        self._clusters_by_id = {
            int(rec["cluster_id"]): rec
            for rec in self.clusters_df.to_dict(orient="records")
        }

        suspicious_cluster_ids = {
            cid for cid, rec in self._clusters_by_id.items() if rec["is_suspicious"]
        }

        # Map each tender -> set of bidder_ids & suspicious_cluster_id (if any)
        tender_susp_cluster: dict[str, int | None] = {}
        for tid, group in self.bids_df.groupby("tender_id", sort=False):
            tid_str = str(tid)
            bidders = set(group["bidder_id"].tolist())
            self._tender_bidders[tid_str] = bidders
            # Pick the suspicious cluster with the most bidders in this tender
            counts: dict[int, int] = {}
            for vid in bidders:
                cid = self.node_to_cluster.get(vid, -1)
                if cid in suspicious_cluster_ids:
                    counts[cid] = counts.get(cid, 0) + 1
            if counts:
                best_cid = sorted(counts.items(), key=lambda x: (-x[1], x[0]))[0][0]
                tender_susp_cluster[tid_str] = int(best_cid)
            else:
                tender_susp_cluster[tid_str] = None

        # Merge cached per-tender table
        merged = (
            self.tenders_df.merge(
                self.rule_df[["tender_id", "flags_triggered", "combined_rule_score"]],
                on="tender_id",
                how="left",
            )
            .merge(
                self.anomaly_df[
                    [
                        "tender_id",
                        "anomaly_score",
                        "anomaly_percentile",
                        "is_anomaly",
                        "top_anomaly_features",
                    ]
                ],
                on="tender_id",
                how="left",
            )
            .merge(
                self.risk_df[
                    ["tender_id", "risk_score", "risk_level", "combined_reason"]
                ],
                on="tender_id",
                how="left",
            )
            .merge(
                self.fiscal_df,
                on="tender_id",
                how="left",
            )
        )
        merged["suspicious_cluster_id"] = merged["tender_id"].map(tender_susp_cluster)
        self.merged_tenders_df = merged

        # Build cached vendor directory table with flagged/total tender counts
        risk_by_tid = dict(
            zip(
                self.merged_tenders_df["tender_id"].astype(str),
                self.merged_tenders_df["risk_level"].astype(str),
            )
        )
        flagged_counts: dict[str, int] = {}
        total_counts: dict[str, int] = {}
        for tid, bidders in self._tender_bidders.items():
            is_flagged = risk_by_tid.get(tid, "Low") != "Low"
            for vid in bidders:
                total_counts[vid] = total_counts.get(vid, 0) + 1
                if is_flagged:
                    flagged_counts[vid] = flagged_counts.get(vid, 0) + 1

        vdir = self.vendor_profiles_df.copy()
        vdir["flagged_tenders_count"] = (
            vdir["vendor_id"].astype(str).map(flagged_counts).fillna(0).astype(int)
        )
        vdir["total_tenders_count"] = (
            vdir["vendor_id"].astype(str).map(total_counts).fillna(0).astype(int)
        )
        vdir["registration_class"] = vdir["vendor_id"].astype(str).map(
            lambda vid: self._vendor_meta.get(vid, {}).get("registration_class", "")
        )
        vdir["district"] = vdir["vendor_id"].astype(str).map(
            lambda vid: self._vendor_meta.get(vid, {}).get("district", "")
        )
        self._vendor_directory_df = vdir

    def query_tenders(
        self,
        *,
        department: str | None = None,
        risk_level: str | None = None,
        review_status: str | None = None,
        vendor_id: str | None = None,
        min_score: float | None = None,
        max_score: float | None = None,
        sort_by: str = "risk_score",
        sort_dir: str = "desc",
        page: int = 1,
        page_size: int = 20,
        reviews_map: dict[str, dict[str, Any]] | None = None,
        use_feedback: bool = False,
    ) -> dict[str, Any]:
        df = self.merged_tenders_df.copy()
        rmap = reviews_map or {}
        valid_tids = set(df["tender_id"].astype(str))
        feedback_summary = summarize_feedback_reviews(rmap, valid_tids)
        has_feedback = (
            feedback_summary["escalated_count"] > 0
            or feedback_summary["cleared_count"] > 0
        )
        feedback_active = bool(use_feedback and has_feedback)

        df["review_status"] = df["tender_id"].map(
            lambda tid: rmap.get(str(tid), {}).get("review_status", "Unreviewed")
        )
        df["auditor_notes"] = df["tender_id"].map(
            lambda tid: rmap.get(str(tid), {}).get("auditor_notes", "")
        )

        if use_feedback:
            base_scores = dict(
                zip(
                    df["tender_id"].astype(str),
                    df["risk_score"].astype(float),
                )
            )
            fb_df = compute_feedback_scores(self.feature_df, base_scores, rmap)
            df = df.merge(fb_df, on="tender_id", how="left")
            df["adjusted_risk_score"] = (
                df["adjusted_risk_score"].fillna(df["risk_score"]).astype(float)
            )
            df["feedback_delta"] = df["feedback_delta"].fillna(0.0).astype(float)
            df["feedback_reason"] = df["feedback_reason"].fillna("").astype(str)
        else:
            df["adjusted_risk_score"] = df["risk_score"].astype(float)
            df["feedback_delta"] = 0.0
            df["feedback_reason"] = ""

        score_col = "adjusted_risk_score" if use_feedback else "risk_score"

        if department:
            df = df[df["department"].str.lower() == department.strip().lower()]
        if risk_level:
            df = df[df["risk_level"].str.lower() == risk_level.strip().lower()]
        if review_status:
            df = df[df["review_status"].str.lower() == review_status.strip().lower()]
        if vendor_id:
            vid = vendor_id.strip().upper()
            matching_tids = {
                tid
                for tid, bidders in self._tender_bidders.items()
                if vid in {b.upper() for b in bidders}
            }
            df = df[df["tender_id"].isin(matching_tids)]
        if min_score is not None:
            df = df[df[score_col] >= float(min_score)]
        if max_score is not None:
            df = df[df[score_col] <= float(max_score)]

        allowed_sorts = {
            "risk_score",
            "estimated_cost",
            "estimated_overcharge",
            "published_date",
            "tender_id",
        }
        sort_col = sort_by if sort_by in allowed_sorts else "risk_score"
        ascending = sort_dir.lower() == "asc"
        if sort_col == "risk_score" and use_feedback:
            df = df.sort_values(
                ["adjusted_risk_score", "risk_score", "tender_id"],
                ascending=[ascending, ascending, True],
            )
        else:
            df = df.sort_values([sort_col, "tender_id"], ascending=[ascending, True])

        total = int(len(df))
        total_pages = max(1, (total + page_size - 1) // page_size)
        start = (page - 1) * page_size
        page_df = df.iloc[start : start + page_size]

        items: list[dict[str, Any]] = []
        for r in page_df.itertuples(index=False):
            flags = list(r.flags_triggered) if isinstance(r.flags_triggered, list) else []
            susp_cid = (
                int(r.suspicious_cluster_id)
                if pd.notna(r.suspicious_cluster_id)
                else None
            )
            flags_summary = ", ".join(flags) if flags else (
                "isolation_forest" if bool(r.is_anomaly) else "None"
            )
            items.append(
                {
                    "tender_id": str(r.tender_id),
                    "department": str(r.department),
                    "category": str(r.category),
                    "district": str(r.district),
                    "estimated_cost": float(r.estimated_cost),
                    "estimated_overcharge": float(r.estimated_overcharge),
                    "overcharge_pct": float(r.overcharge_pct),
                    "published_date": str(r.published_date),
                    "closing_date": str(r.closing_date),
                    "risk_score": float(r.risk_score),
                    "adjusted_risk_score": float(r.adjusted_risk_score),
                    "feedback_delta": float(r.feedback_delta),
                    "feedback_reason": str(r.feedback_reason),
                    "risk_level": str(r.risk_level),
                    "flags_triggered": flags,
                    "flags_summary": flags_summary,
                    "is_anomaly": bool(r.is_anomaly),
                    "suspicious_cluster_id": susp_cid,
                    "review_status": str(r.review_status),
                    "auditor_notes": str(r.auditor_notes),
                }
            )

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "feedback_active": feedback_active,
            "feedback_summary": feedback_summary,
            "items": items,
        }

    def get_tender_detail(self, tender_id: str) -> dict[str, Any] | None:
        tid = tender_id.strip()
        row_df = self.merged_tenders_df[self.merged_tenders_df["tender_id"] == tid]
        if row_df.empty:
            return None

        r = row_df.iloc[0]
        susp_cid = (
            int(r["suspicious_cluster_id"])
            if pd.notna(r["suspicious_cluster_id"])
            else None
        )
        tender_info = {
            "tender_id": tid,
            "department": str(r["department"]),
            "category": str(r["category"]),
            "district": str(r["district"]),
            "estimated_cost": float(r["estimated_cost"]),
            "published_date": str(r["published_date"]),
            "closing_date": str(r["closing_date"]),
            "risk_score": float(r["risk_score"]),
            "risk_level": str(r["risk_level"]),
            "combined_rule_score": float(r["combined_rule_score"]),
            "flags_triggered": list(r["flags_triggered"]),
            "combined_reason": str(r["combined_reason"]),
            "suspicious_cluster_id": susp_cid,
        }

        # Bids enriched with vendor info and cluster membership
        t_bids = self.bids_df[self.bids_df["tender_id"] == tid].sort_values("rank")
        bids_list: list[dict[str, Any]] = []
        cluster_bidders_map: dict[int, list[str]] = {}
        for b in t_bids.itertuples(index=False):
            vid = str(b.bidder_id)
            vmeta = self._vendor_meta.get(vid, {})
            cid = int(self.node_to_cluster.get(vid, -1))
            c_rec = self._clusters_by_id.get(cid)
            in_susp = bool(c_rec["is_suspicious"]) if c_rec else False
            cluster_bidders_map.setdefault(cid, []).append(vid)
            bids_list.append(
                {
                    "bidder_id": vid,
                    "vendor_name": vmeta.get("name", vid),
                    "registration_class": vmeta.get("registration_class", ""),
                    "district": vmeta.get("district", ""),
                    "participation_count": vmeta.get("participation_count", 0),
                    "quoted_price": float(b.quoted_price),
                    "rank": int(b.rank),
                    "is_winner": bool(b.is_winner),
                    "cluster_id": cid,
                    "in_suspicious_cluster": in_susp,
                }
            )

        # Individual rule screen results
        rule_screens_list: list[dict[str, Any]] = []
        for name in SCREEN_NAMES:
            sdf = self.screen_results[name]
            srow = sdf[sdf["tender_id"] == tid].iloc[0]
            rule_screens_list.append(
                {
                    "screen": name,
                    "flagged": bool(srow["flagged"]),
                    "score": float(srow["score"]),
                    "reason": str(srow["reason"]),
                }
            )

        # Anomaly info + engineered features
        frow = self.feature_df[self.feature_df["tender_id"] == tid].iloc[0]
        feature_dict = {col: round(float(frow[col]), 6) for col in FEATURE_COLUMNS}
        anomaly_info = {
            "anomaly_score": float(r["anomaly_score"]),
            "anomaly_percentile": float(r["anomaly_percentile"]),
            "is_anomaly": bool(r["is_anomaly"]),
            "top_anomaly_features": str(r["top_anomaly_features"]),
            "features": feature_dict,
        }

        # Mini summary of bidder cluster memberships
        bidder_clusters: list[dict[str, Any]] = []
        for cid, vids in sorted(
            cluster_bidders_map.items(),
            key=lambda kv: (
                not (self._clusters_by_id.get(kv[0], {}).get("is_suspicious", False)),
                -len(kv[1]),
                kv[0],
            ),
        ):
            c_rec = self._clusters_by_id.get(cid, {})
            bidder_clusters.append(
                {
                    "cluster_id": cid,
                    "is_suspicious": bool(c_rec.get("is_suspicious", False)),
                    "cluster_size": int(c_rec.get("size", len(vids))),
                    "avg_edge_weight": float(c_rec.get("avg_edge_weight", 0.0)),
                    "internal_density": float(c_rec.get("internal_density", 0.0)),
                    "bidders_in_tender": vids,
                }
            )

        fiscal_impact = {
            "win_price": float(r["win_price"]),
            "expected_win_price": float(r["expected_win_price"]),
            "estimated_overcharge": float(r["estimated_overcharge"]),
            "overcharge_pct": float(r["overcharge_pct"]),
            "baseline_ratio": float(r["baseline_ratio"]),
            "baseline_scope": str(r["baseline_scope"]),
        }

        detail_payload = {
            "tender": tender_info,
            "bids": bids_list,
            "rule_screens": rule_screens_list,
            "anomaly": anomaly_info,
            "bidder_clusters": bidder_clusters,
            "fiscal_impact": fiscal_impact,
        }
        detail_payload["plain_english_summary"] = build_plain_english_summary(
            detail_payload
        )
        return detail_payload

    def query_vendors(
        self,
        *,
        suspicious_only: bool = False,
        search: str | None = None,
        sort_by: str = "flagged_tenders",
        order: str = "desc",
        page: int = 1,
        page_size: int = 25,
    ) -> dict[str, Any]:
        df = self._vendor_directory_df.copy()

        if suspicious_only:
            df = df[df["in_suspicious_cluster"].astype(bool)]
        if search:
            q = search.strip().lower()
            mask = df["vendor_id"].astype(str).str.lower().str.contains(
                q, regex=False
            ) | df["name"].astype(str).str.lower().str.contains(q, regex=False)
            df = df[mask]

        sort_map = {
            "flagged_tenders": "flagged_tenders_count",
            "win_share": "overall_win_share",
            "degree": "degree",
            "avg_price_gap": "avg_win_price_gap_vs_estimate",
            "vendor_id": "vendor_id",
        }
        sort_col = sort_map.get(sort_by, "flagged_tenders_count")
        ascending = order.lower() == "asc"
        df = df.sort_values([sort_col, "vendor_id"], ascending=[ascending, True])

        total = int(len(df))
        total_pages = max(1, (total + page_size - 1) // page_size)
        start = (page - 1) * page_size
        page_df = df.iloc[start : start + page_size]

        items = [
            {
                "vendor_id": str(r.vendor_id),
                "name": str(r.name),
                "registration_class": str(r.registration_class),
                "district": str(r.district),
                "cluster_id": int(r.cluster_id),
                "cluster_size": int(r.cluster_size),
                "in_suspicious_cluster": bool(r.in_suspicious_cluster),
                "flagged_tenders_count": int(r.flagged_tenders_count),
                "total_tenders_count": int(r.total_tenders_count),
                "overall_win_share": float(r.overall_win_share),
                "cluster_win_share": float(r.cluster_win_share),
                "avg_win_price_gap_vs_estimate": float(r.avg_win_price_gap_vs_estimate),
                "degree": int(r.degree),
                "strength": float(r.strength),
            }
            for r in page_df.itertuples(index=False)
        ]

        return {
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages,
            "items": items,
        }

    def get_vendor_detail(
        self,
        vendor_id: str,
        *,
        reviews_map: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        vid = vendor_id.strip()
        profile = self._profiles_by_vendor.get(vid)
        if profile is None:
            return None

        rmap = reviews_map or {}
        v_bids = self.bids_df[self.bids_df["bidder_id"] == vid][
            ["tender_id", "quoted_price", "is_winner", "rank"]
        ].copy()
        v_joined = v_bids.merge(
            self.merged_tenders_df[
                [
                    "tender_id",
                    "department",
                    "category",
                    "published_date",
                    "estimated_cost",
                    "risk_score",
                    "risk_level",
                    "flags_triggered",
                    "combined_reason",
                ]
            ],
            on="tender_id",
            how="inner",
        ).sort_values(["risk_score", "tender_id"], ascending=[False, True])

        recent_tenders = [
            {
                "tender_id": str(r.tender_id),
                "department": str(r.department),
                "category": str(r.category),
                "published_date": str(r.published_date),
                "estimated_cost": float(r.estimated_cost),
                "bid_price": float(r.quoted_price),
                "is_winner": bool(r.is_winner),
                "rank": int(r.rank),
                "risk_score": float(r.risk_score),
                "risk_level": str(r.risk_level),
                "review_status": str(
                    rmap.get(str(r.tender_id), {}).get("review_status", "Unreviewed")
                ),
            }
            for r in v_joined.itertuples(index=False)
        ]

        flagged_df = v_joined[v_joined["risk_level"] != "Low"]
        flagged_tenders = [
            {
                "tender_id": str(r.tender_id),
                "department": str(r.department),
                "category": str(r.category),
                "published_date": str(r.published_date),
                "estimated_cost": float(r.estimated_cost),
                "risk_score": float(r.risk_score),
                "risk_level": str(r.risk_level),
                "flags_triggered": list(r.flags_triggered),
                "combined_reason": str(r.combined_reason),
            }
            for r in flagged_df.itertuples(index=False)
        ]

        return {
            "profile": profile,
            "vendor_meta": self._vendor_meta.get(vid, {}),
            "flagged_tenders": flagged_tenders,
            "recent_tenders": recent_tenders,
        }

    def get_graph_payload(
        self,
        *,
        suspicious_only: bool = True,
        min_weight: int | None = None,
    ) -> dict[str, Any]:
        """Return node-link graph JSON, optionally filtered for readable rendering.

        Defaults to ``suspicious_only=True`` because the full 120-node / 4,434-edge
        co-bidding graph is too dense to inspect visually; suspicious-cluster
        filtering yields a clean ring subgraph while ``suspicious_only=False``
        (optionally paired with ``min_weight``) exposes the full graph.
        """
        if not suspicious_only and (min_weight is None or min_weight <= 1):
            return self.graph_json

        if suspicious_only:
            keep_nodes = {
                n
                for n, data in self.graph.nodes(data=True)
                if bool(data.get("is_suspicious", False))
            }
            sub = self.graph.subgraph(keep_nodes).copy()
        else:
            sub = self.graph.copy()

        if min_weight is not None and min_weight > 1:
            drop_edges = [
                (u, v)
                for u, v, d in sub.edges(data=True)
                if int(d.get("weight", 0)) < min_weight
            ]
            sub.remove_edges_from(drop_edges)

        susp_clusters = (
            self.clusters_df[self.clusters_df["is_suspicious"]]
            if suspicious_only
            else self.clusters_df
        )
        return export_graph_json(sub, susp_clusters)

    def has_tender(self, tender_id: str) -> bool:
        return tender_id.strip() in self._tender_bidders

    def get_stats(
        self,
        *,
        reviews_map: dict[str, dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        df = self.merged_tenders_df
        level_counts = df["risk_level"].value_counts().to_dict()
        flagged_by_level = {
            "High": int(level_counts.get("High", 0)),
            "Medium": int(level_counts.get("Medium", 0)),
            "Low": int(level_counts.get("Low", 0)),
        }

        rmap = reviews_map or {}
        review_counts = {
            "Unreviewed": 0,
            "Under Review": 0,
            "Escalated": 0,
            "Cleared": 0,
        }
        for tid in df["tender_id"].astype(str):
            st = str(rmap.get(tid, {}).get("review_status", "Unreviewed"))
            if st in review_counts:
                review_counts[st] += 1
            else:
                review_counts["Unreviewed"] += 1

        dept_rows: list[dict[str, Any]] = []
        for dept, grp in df.groupby("department"):
            dept_rows.append(
                {
                    "department": str(dept),
                    "total_tenders": int(len(grp)),
                    "high_risk_count": int((grp["risk_level"] == "High").sum()),
                    "medium_risk_count": int((grp["risk_level"] == "Medium").sum()),
                    "avg_risk_score": round(float(grp["risk_score"].mean()), 2),
                }
            )
        dept_rows.sort(
            key=lambda d: (-d["high_risk_count"], -d["avg_risk_score"], d["department"])
        )

        susp_clusters = int(self.clusters_df["is_suspicious"].astype(bool).sum())
        susp_vendors = int(
            self.vendor_profiles_df["in_suspicious_cluster"].astype(bool).sum()
        )
        flagged_mask = df["risk_level"].isin(["High", "Medium"])
        high_mask = df["risk_level"] == "High"
        total_flagged_overcharge = round(
            float(df.loc[flagged_mask, "estimated_overcharge"].sum()), 2
        )
        high_risk_overcharge = round(
            float(df.loc[high_mask, "estimated_overcharge"].sum()), 2
        )

        return {
            "total_tenders": int(len(df)),
            "total_vendors": int(len(self.vendors_df)),
            "flagged_by_level": flagged_by_level,
            "review_counts": review_counts,
            "suspicious_clusters_count": susp_clusters,
            "suspicious_vendors_count": susp_vendors,
            "total_flagged_overcharge": total_flagged_overcharge,
            "high_risk_overcharge": high_risk_overcharge,
            "risk_cutoffs": {
                "medium": self.risk_df.attrs.get("medium_cutoff"),
                "high": self.risk_df.attrs.get("high_cutoff"),
            },
            "departments": sorted(df["department"].unique().tolist()),
            "top_departments_by_risk": dept_rows,
        }

    def export_audit_csv(
        self,
        *,
        risk_level: str | None = None,
        review_status: str | None = None,
        reviews_map: dict[str, dict[str, Any]] | None = None,
    ) -> str:
        """Build downloadable audit report CSV string (zero label columns)."""
        df = self.merged_tenders_df.copy()
        rmap = reviews_map or {}
        df["review_status"] = df["tender_id"].map(
            lambda tid: rmap.get(str(tid), {}).get("review_status", "Unreviewed")
        )
        df["auditor_notes"] = df["tender_id"].map(
            lambda tid: rmap.get(str(tid), {}).get("auditor_notes", "")
        )
        if risk_level:
            df = df[df["risk_level"].str.lower() == risk_level.strip().lower()]
        if review_status:
            df = df[df["review_status"].str.lower() == review_status.strip().lower()]
        df = df.sort_values(["risk_score", "tender_id"], ascending=[False, True])
        df["flags_triggered"] = df["flags_triggered"].apply(
            lambda flags: ", ".join(flags) if isinstance(flags, list) else str(flags or "")
        )
        export_df = df[list(EXPORT_COLUMNS)]
        return export_df.to_csv(index=False)

    def get_analytics(self) -> dict[str, Any]:
        """Compute macro-level audit analytics across department, category, district, score, and rules."""
        df = self.merged_tenders_df

        def _aggregate_by(col: str) -> list[dict[str, Any]]:
            rows: list[dict[str, Any]] = []
            for key, grp in df.groupby(col):
                total = int(len(grp))
                high_cnt = int((grp["risk_level"] == "High").sum())
                med_cnt = int((grp["risk_level"] == "Medium").sum())
                flagged_mask = grp["risk_level"].isin(["High", "Medium"])
                flagged_rate = round(float(flagged_mask.mean()), 4) if total > 0 else 0.0
                flagged_spend = round(
                    float(grp.loc[flagged_mask, "estimated_cost"].sum()), 2
                )
                est_overcharge = round(
                    float(grp.loc[flagged_mask, "estimated_overcharge"].sum()), 2
                )
                avg_score = round(float(grp["risk_score"].mean()), 2) if total > 0 else 0.0
                rows.append(
                    {
                        col: str(key),
                        "total_tenders": total,
                        "high_risk_count": high_cnt,
                        "medium_risk_count": med_cnt,
                        "flagged_rate": flagged_rate,
                        "flagged_spend": flagged_spend,
                        "estimated_overcharge": est_overcharge,
                        "avg_risk_score": avg_score,
                    }
                )
            rows.sort(
                key=lambda r: (
                    -r["high_risk_count"],
                    -r["medium_risk_count"],
                    -r["avg_risk_score"],
                    r[col],
                )
            )
            return rows

        # 10-bin histogram: [0,10), [10,20), ..., [80,90), [90,100]
        scores = df["risk_score"].to_numpy(dtype=float)
        score_distribution: list[dict[str, Any]] = []
        for idx in range(10):
            lo = idx * 10
            hi = (idx + 1) * 10
            if idx < 9:
                cnt = int(((scores >= lo) & (scores < hi)).sum())
            else:
                cnt = int(((scores >= lo) & (scores <= hi)).sum())
            score_distribution.append({"bucket": f"{lo}-{hi}", "count": cnt})

        # Rule screen trigger counts across all 4 Module 2 screens
        rule_trigger_counts: dict[str, int] = {name: 0 for name in SCREEN_NAMES}
        for flags in df["flags_triggered"]:
            if isinstance(flags, list):
                for name in flags:
                    if name in rule_trigger_counts:
                        rule_trigger_counts[name] += 1

        return {
            "by_department": _aggregate_by("department"),
            "by_category": _aggregate_by("category"),
            "by_district": _aggregate_by("district"),
            "score_distribution": score_distribution,
            "rule_trigger_counts": rule_trigger_counts,
            "benford_audit": self.benford_audit,
        }
