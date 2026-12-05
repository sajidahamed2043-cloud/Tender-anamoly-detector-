"""FastAPI application exposing TenderGuard's audit endpoints and review workflow."""

from __future__ import annotations

from contextlib import asynccontextmanager
import io
import os
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
import pandas as pd
from pydantic import BaseModel, Field, model_validator

from tenderguard.api.dossier import render_tender_dossier_html
from tenderguard.api.redteam import get_sandbox_presets, run_redteam_sandbox
from tenderguard.api.reviews import ReviewStore
from tenderguard.api.simulator import simulate_tender_counterfactual
from tenderguard.api.store import TenderGuardStore, validate_uploaded_dataframes
from tenderguard.api.temporal_rings import (
    build_temporal_graph,
    get_cluster_rotation_timelines,
)


class ReviewUpdateRequest(BaseModel):
    review_status: Literal["Unreviewed", "Under Review", "Escalated", "Cleared"]
    auditor_notes: str = Field(default="", max_length=4000)


class BidModification(BaseModel):
    vendor_id: str = Field(..., min_length=1)
    bid_price: float | None = Field(default=None)
    drop: bool = Field(default=False)

    @model_validator(mode="after")
    def _validate_positive_price(self) -> "BidModification":
        if not self.drop and self.bid_price is not None and self.bid_price <= 0.0:
            raise ValueError("bid_price must be strictly greater than 0.")
        return self


class SimulateTenderRequest(BaseModel):
    bids: list[BidModification] = Field(default_factory=list)


class SandboxBidInput(BaseModel):
    vendor_id: str = Field(..., min_length=1)
    bid_price: float = Field(..., gt=0.0)


class SandboxTestTenderRequest(BaseModel):
    department: str = Field(..., min_length=1)
    category: str = Field(..., min_length=1)
    district: str = Field(..., min_length=1)
    estimated_cost: float = Field(..., gt=0.0)
    bids: list[SandboxBidInput] = Field(..., min_length=2)


def create_app(
    data_dir: str | Path | None = None,
    reviews_db_path: str | Path | None = None,
) -> FastAPI:
    """Create the FastAPI app backed by ``TenderGuardStore`` and SQLite ``ReviewStore``."""
    resolved_dir = Path(data_dir or os.environ.get("TENDERGUARD_DATA_DIR", "data/"))
    resolved_db = Path(
        reviews_db_path
        or os.environ.get(
            "TENDERGUARD_REVIEWS_DB", str(resolved_dir / "audit_reviews.db")
        )
    )
    state: dict[str, Any] = {}

    def get_store() -> TenderGuardStore:
        if "store" not in state:
            state["store"] = TenderGuardStore(resolved_dir)
        return state["store"]

    def get_review_store() -> ReviewStore:
        if "reviews" not in state:
            state["reviews"] = ReviewStore(resolved_db)
        return state["reviews"]

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        get_store()
        get_review_store()
        yield

    application = FastAPI(
        title="TenderGuard Audit API",
        description=(
            "Procurement collusion audit API combining rule screens, "
            "unsupervised Isolation Forest anomaly scoring, co-bidding network clusters, "
            "and persistent human-in-the-loop audit triage reviews."
        ),
        version="0.6.0",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ],
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["*"],
    )

    @application.get("/tenders")
    def list_tenders(
        department: str | None = Query(default=None),
        risk_level: str | None = Query(default=None),
        review_status: str | None = Query(default=None),
        vendor_id: str | None = Query(default=None),
        min_score: float | None = Query(default=None, ge=0.0, le=100.0),
        max_score: float | None = Query(default=None, ge=0.0, le=100.0),
        sort_by: str = Query(default="risk_score"),
        sort_dir: str = Query(default="desc"),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=20, ge=1, le=100),
        use_feedback: bool = Query(default=False),
    ) -> dict[str, Any]:
        return get_store().query_tenders(
            department=department,
            risk_level=risk_level,
            review_status=review_status,
            vendor_id=vendor_id,
            min_score=min_score,
            max_score=max_score,
            sort_by=sort_by,
            sort_dir=sort_dir,
            page=page,
            page_size=page_size,
            reviews_map=get_review_store().get_all_reviews(),
            use_feedback=use_feedback,
        )

    @application.get("/tenders/{tender_id}")
    def tender_detail(tender_id: str) -> dict[str, Any]:
        detail = get_store().get_tender_detail(tender_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found")
        review = get_review_store().get_review(tender_id)
        detail["review"] = review
        detail["tender"]["review_status"] = review["review_status"]
        detail["tender"]["auditor_notes"] = review["auditor_notes"]
        return detail

    @application.get("/tenders/{tender_id}/dossier")
    def tender_dossier(tender_id: str) -> Response:
        """Generate a self-contained, print-ready HTML Case Dossier for a tender."""
        detail = get_store().get_tender_detail(tender_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found")
        review = get_review_store().get_review(tender_id)
        detail["review"] = review
        detail["tender"]["review_status"] = review["review_status"]
        detail["tender"]["auditor_notes"] = review["auditor_notes"]
        html_doc = render_tender_dossier_html(detail)
        safe_tid = "".join(ch for ch in tender_id if ch.isalnum() or ch in ("-", "_")) or "tender"
        return Response(
            content=html_doc,
            media_type="text/html; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="tenderguard_dossier_{safe_tid}.html"'
            },
        )

    @application.post("/tenders/{tender_id}/simulate")
    def simulate_tender(
        tender_id: str,
        payload: SimulateTenderRequest,
    ) -> dict[str, Any]:
        """Run a stateless counterfactual 'What-If' bid simulation for a tender."""
        if not get_store().has_tender(tender_id):
            raise HTTPException(
                status_code=404, detail=f"Tender '{tender_id}' not found"
            )
        try:
            return simulate_tender_counterfactual(
                get_store(),
                tender_id,
                [b.model_dump() for b in payload.bids],
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.patch("/tenders/{tender_id}/review")
    def update_tender_review(
        tender_id: str,
        payload: ReviewUpdateRequest,
    ) -> dict[str, Any]:
        """Persist an auditor's review status and notes for an existing tender."""
        if not get_store().has_tender(tender_id):
            raise HTTPException(status_code=404, detail=f"Tender '{tender_id}' not found")
        try:
            return get_review_store().upsert_review(
                tender_id=tender_id,
                review_status=payload.review_status,
                auditor_notes=payload.auditor_notes,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.get("/vendors")
    def list_vendors(
        suspicious_only: bool = Query(default=False),
        search: str | None = Query(default=None),
        sort_by: str = Query(default="flagged_tenders"),
        order: str = Query(default="desc"),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=25, ge=1, le=100),
    ) -> dict[str, Any]:
        return get_store().query_vendors(
            suspicious_only=suspicious_only,
            search=search,
            sort_by=sort_by,
            order=order,
            page=page,
            page_size=page_size,
        )

    @application.get("/vendors/{vendor_id}")
    def vendor_detail(vendor_id: str) -> dict[str, Any]:
        detail = get_store().get_vendor_detail(
            vendor_id, reviews_map=get_review_store().get_all_reviews()
        )
        if detail is None:
            raise HTTPException(status_code=404, detail=f"Vendor '{vendor_id}' not found")
        return detail

    @application.get("/graph")
    def cobidding_graph(
        suspicious_only: bool = Query(
            default=True,
            description="Return only suspicious cluster subgraph (default true for readability).",
        ),
        min_weight: int | None = Query(
            default=None,
            ge=1,
            description="Optional minimum shared-tender edge weight filter.",
        ),
        up_to_period: str | None = Query(
            default=None,
            description="Optional cumulative quarter filter (e.g. '2024-Q2') for temporal replay.",
        ),
    ) -> dict[str, Any]:
        return build_temporal_graph(
            get_store(),
            up_to_period=up_to_period,
            suspicious_only=suspicious_only,
            min_weight=min_weight,
        )

    @application.get("/rings/timeline")
    def rings_timeline() -> dict[str, Any]:
        """Return chronological win-rotation timelines for every detected suspicious cluster."""
        return get_cluster_rotation_timelines(get_store())

    @application.get("/sandbox/presets")
    def sandbox_presets() -> dict[str, Any]:
        """Return 4 data-grounded Red-Team sandbox presets and valid store metadata."""
        return get_sandbox_presets(get_store())

    @application.post("/sandbox/test-tender")
    def sandbox_test_tender(payload: SandboxTestTenderRequest) -> dict[str, Any]:
        """Run a synthetic test tender through the real 3-layer pipeline without mutating state."""
        try:
            return run_redteam_sandbox(get_store(), payload.model_dump())
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @application.get("/stats")
    def summary_stats() -> dict[str, Any]:
        return get_store().get_stats(reviews_map=get_review_store().get_all_reviews())

    @application.get("/analytics")
    def macro_analytics() -> dict[str, Any]:
        """Return macro-level risk breakdowns by department, category, district, score, and rules."""
        return get_store().get_analytics()

    @application.post("/upload")
    async def upload_dataset(
        tenders_file: UploadFile = File(...),
        bids_file: UploadFile = File(...),
        vendors_file: UploadFile = File(...),
    ) -> dict[str, Any]:
        """Upload replacement tenders/bids/vendors CSVs and recompute Modules 2-4.

        Resets stored audit reviews cleanly on dataset replacement so notes from
        a previous dataset cannot bleed onto unrelated tender IDs.
        """
        try:
            tenders_bytes = await tenders_file.read()
            bids_bytes = await bids_file.read()
            vendors_bytes = await vendors_file.read()
            tenders_df = pd.read_csv(io.BytesIO(tenders_bytes))
            bids_df = pd.read_csv(io.BytesIO(bids_bytes))
            vendors_df = pd.read_csv(io.BytesIO(vendors_bytes))
        except Exception as exc:
            raise HTTPException(
                status_code=400, detail=f"Failed to parse uploaded CSV files: {exc}"
            ) from exc

        try:
            validate_uploaded_dataframes(tenders_df, bids_df, vendors_df)
            new_store = TenderGuardStore.from_dataframes(
                tenders_df, bids_df, vendors_df
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Failed to run TenderGuard pipeline on uploaded data: {exc}",
            ) from exc

        # Atomic in-memory swap + reset stale reviews from prior dataset
        state["store"] = new_store
        get_review_store().clear_all()
        return new_store.get_stats(reviews_map=get_review_store().get_all_reviews())

    @application.get("/export")
    def export_audit_report(
        risk_level: str | None = Query(
            default=None,
            description="Optional risk level filter (High, Medium, Low).",
        ),
        review_status: str | None = Query(
            default=None,
            description="Optional review status filter (Unreviewed, Under Review, Escalated, Cleared).",
        ),
    ) -> StreamingResponse:
        """Stream a downloadable CSV audit report with review status/notes and zero labels."""
        csv_text = get_store().export_audit_csv(
            risk_level=risk_level,
            review_status=review_status,
            reviews_map=get_review_store().get_all_reviews(),
        )
        return StreamingResponse(
            io.BytesIO(csv_text.encode("utf-8")),
            media_type="text/csv",
            headers={
                "Content-Disposition": 'attachment; filename="tenderguard_audit_report.csv"'
            },
        )

    return application


app = create_app()
