"""SQLite persistence layer for PR review history and analytics."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "audit_history.db"


def _connect(db_path: Path = DEFAULT_DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create the audit_reviews table if it does not already exist."""
    with _connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                source_type TEXT NOT NULL,
                source_label TEXT NOT NULL,
                verdict TEXT NOT NULL,
                critical_count INTEGER NOT NULL DEFAULT 0,
                high_count INTEGER NOT NULL DEFAULT 0,
                medium_count INTEGER NOT NULL DEFAULT 0,
                low_count INTEGER NOT NULL DEFAULT 0,
                full_report_md TEXT NOT NULL,
                report_json TEXT NOT NULL
            )
            """
        )
        conn.commit()


def save_review(
    source_type: str,
    source_label: str,
    verdict: str,
    counts: dict[str, int],
    full_report_md: str,
    report_payload: dict[str, Any],
    db_path: Path = DEFAULT_DB_PATH,
) -> int:
    """Persist a completed PR review and return its row ID."""
    init_db(db_path)
    timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO audit_reviews (
                timestamp, source_type, source_label, verdict,
                critical_count, high_count, medium_count, low_count,
                full_report_md, report_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                timestamp,
                source_type,
                source_label,
                verdict,
                int(counts.get("critical", 0)),
                int(counts.get("high", 0)),
                int(counts.get("medium", 0)),
                int(counts.get("low", 0)),
                full_report_md,
                json.dumps(report_payload, indent=2),
            ),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_all_reviews(db_path: Path = DEFAULT_DB_PATH) -> list[dict[str, Any]]:
    """Return all stored PR reviews ordered from newest to oldest."""
    init_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM audit_reviews ORDER BY id DESC"
        ).fetchall()
    return [dict(row) for row in rows]


def get_analytics_summary(db_path: Path = DEFAULT_DB_PATH) -> dict[str, int]:
    """Compute aggregate review counts and severity totals."""
    init_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_reviews,
                COALESCE(SUM(CASE WHEN verdict = 'APPROVE' THEN 1 ELSE 0 END), 0) AS approved_count,
                COALESCE(SUM(CASE WHEN verdict = 'REQUEST_CHANGES' THEN 1 ELSE 0 END), 0) AS changes_count,
                COALESCE(SUM(CASE WHEN verdict = 'BLOCK' THEN 1 ELSE 0 END), 0) AS blocked_count,
                COALESCE(SUM(critical_count), 0) AS total_critical,
                COALESCE(SUM(high_count), 0) AS total_high,
                COALESCE(SUM(medium_count), 0) AS total_medium,
                COALESCE(SUM(low_count), 0) AS total_low
            FROM audit_reviews
            """
        ).fetchone()
    return dict(row) if row else {}
