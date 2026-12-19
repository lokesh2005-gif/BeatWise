"""SQLite connection, migrations, environment settings, and time helpers."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

from src.domain.config import DEFAULT_CONFIG

IST_TZ = ZoneInfo("Asia/Kolkata")


def get_db_path(override: str | Path | None = None) -> Path:
    if override is not None:
        return Path(override)
    return Path(os.environ.get("BEATWISE_DB", "data/processed/app.db"))


def get_as_of_date() -> str:
    return os.environ.get("BEATWISE_AS_OF", DEFAULT_CONFIG.as_of_date)


def get_checkin_radius_m() -> float:
    return float(os.environ.get("BEATWISE_CHECKIN_RADIUS_M", "150"))


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_iso_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def to_ist_iso(utc_iso: str | None) -> str | None:
    """Convert an ISO UTC timestamp string to Asia/Kolkata (+05:30) ISO string."""
    if not utc_iso:
        return None
    s = utc_iso.replace("Z", "+00:00")
    dt = datetime.fromisoformat(s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IST_TZ).isoformat()


def open_connection(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def run_migrations(conn: sqlite3.Connection) -> None:
    """Create app_visits and app_checklist_responses tables if they do not exist."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS app_visits (
            id TEXT PRIMARY KEY,
            bdm_code TEXT NOT NULL,
            outlet_code TEXT NOT NULL,
            checkin_at TEXT NOT NULL,
            client_time TEXT,
            checkin_lat REAL,
            checkin_lon REAL,
            checkin_accuracy_m REAL,
            distance_to_outlet_m REAL,
            outlet_has_gps INTEGER NOT NULL,
            gps_status TEXT NOT NULL,
            neighbour_confirmed INTEGER NOT NULL DEFAULT 0,
            confirmed_outlet_code TEXT,
            completed_at TEXT,
            duration_seconds INTEGER,
            outcome TEXT,
            is_attempt INTEGER NOT NULL DEFAULT 0,
            next_order_value INTEGER,
            next_order_units INTEGER,
            follow_up_date TEXT,
            notes TEXT,
            source TEXT NOT NULL DEFAULT 'app',
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS app_checklist_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            visit_id TEXT NOT NULL,
            item_id TEXT NOT NULL,
            response_json TEXT NOT NULL,
            answered_at TEXT NOT NULL,
            UNIQUE(visit_id, item_id),
            FOREIGN KEY (visit_id) REFERENCES app_visits(id)
        );

        CREATE INDEX IF NOT EXISTS idx_app_visits_bdm_checkin
            ON app_visits(bdm_code, checkin_at);
        CREATE INDEX IF NOT EXISTS idx_app_visits_outlet
            ON app_visits(outlet_code);

        CREATE TABLE IF NOT EXISTS visit_trust (
            visit_id TEXT PRIMARY KEY,
            effective_outlet_code TEXT NOT NULL,
            location_status TEXT NOT NULL,
            conversation_status TEXT NOT NULL,
            trust_score INTEGER NOT NULL,
            headline TEXT NOT NULL,
            computed_at TEXT NOT NULL,
            FOREIGN KEY (visit_id) REFERENCES app_visits(id)
        );

        CREATE TABLE IF NOT EXISTS visit_flags (
            visit_id TEXT NOT NULL,
            code TEXT NOT NULL,
            severity TEXT NOT NULL,
            message TEXT NOT NULL,
            evidence_json TEXT NOT NULL,
            bdm_reason TEXT,
            reason_added_at TEXT,
            PRIMARY KEY (visit_id, code),
            FOREIGN KEY (visit_id) REFERENCES app_visits(id)
        );

        CREATE INDEX IF NOT EXISTS idx_visit_flags_code
            ON visit_flags(code);
        """
    )

    existing_cols = {r[1] for r in conn.execute("PRAGMA table_info(app_visits)").fetchall()}
    for col_name, col_type in (
        ("complete_lat", "REAL"),
        ("complete_lon", "REAL"),
        ("complete_accuracy_m", "REAL"),
        ("distance_moved_during_visit_m", "REAL"),
    ):
        if col_name not in existing_cols:
            conn.execute(f"ALTER TABLE app_visits ADD COLUMN {col_name} {col_type}")

    conn.commit()


ClockFn = Callable[[], datetime]
