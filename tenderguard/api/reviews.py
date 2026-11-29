"""Lightweight SQLite persistence for human-in-the-loop audit review decisions."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from typing import Any

ALLOWED_REVIEW_STATUSES: tuple[str, ...] = (
    "Unreviewed",
    "Under Review",
    "Escalated",
    "Cleared",
)
DEFAULT_REVIEW_STATUS: str = "Unreviewed"


class ReviewStore:
    """SQLite-backed store for per-tender auditor review status and notes.

    Completely decoupled from TenderGuard detection modules (Modules 1-4, 6).
    """

    def __init__(self, db_path: str | Path = "data/audit_reviews.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_reviews (
                    tender_id TEXT PRIMARY KEY,
                    review_status TEXT NOT NULL DEFAULT 'Unreviewed',
                    auditor_notes TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def get_review(self, tender_id: str) -> dict[str, Any]:
        """Return the saved review for ``tender_id`` or the default Unreviewed record."""
        tid = tender_id.strip()
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT tender_id, review_status, auditor_notes, updated_at "
                "FROM audit_reviews WHERE tender_id = ?",
                (tid,),
            ).fetchone()
        if row is None:
            return {
                "tender_id": tid,
                "review_status": DEFAULT_REVIEW_STATUS,
                "auditor_notes": "",
                "updated_at": None,
            }
        return dict(row)

    def get_all_reviews(self) -> dict[str, dict[str, Any]]:
        """Return all persisted review records keyed by ``tender_id``."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT tender_id, review_status, auditor_notes, updated_at FROM audit_reviews"
            ).fetchall()
        return {str(r["tender_id"]): dict(r) for r in rows}

    def upsert_review(
        self,
        tender_id: str,
        review_status: str,
        auditor_notes: str = "",
    ) -> dict[str, Any]:
        """Validate and persist an auditor's review decision for ``tender_id``."""
        tid = tender_id.strip()
        if review_status not in ALLOWED_REVIEW_STATUSES:
            raise ValueError(
                f"Invalid review_status {review_status!r}. "
                f"Allowed: {list(ALLOWED_REVIEW_STATUSES)}"
            )
        notes = str(auditor_notes or "")
        updated_at = datetime.now(timezone.utc).isoformat()
        with closing(self._connect()) as conn:
            conn.execute(
                """
                INSERT INTO audit_reviews (tender_id, review_status, auditor_notes, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(tender_id) DO UPDATE SET
                    review_status = excluded.review_status,
                    auditor_notes = excluded.auditor_notes,
                    updated_at = excluded.updated_at
                """,
                (tid, review_status, notes, updated_at),
            )
            conn.commit()
        return {
            "tender_id": tid,
            "review_status": review_status,
            "auditor_notes": notes,
            "updated_at": updated_at,
        }

    def clear_all(self) -> None:
        """Remove all stored reviews (used when replacing the active dataset via /upload)."""
        with closing(self._connect()) as conn:
            conn.execute("DELETE FROM audit_reviews")
            conn.commit()
