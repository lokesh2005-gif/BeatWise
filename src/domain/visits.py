"""Visit history queries and effective-visit classification."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from typing import Any

from src.domain.config import BeatConfig, DEFAULT_CONFIG


def is_effective_visit(visit_row: dict[str, Any], config: BeatConfig = DEFAULT_CONFIG) -> bool:
    """Return True if a visit plausibly involved a real conversation with the outlet."""
    remark = (visit_row.get("remarks") or "").strip().lower()
    if remark in {r.lower() for r in config.failed_visit_remarks}:
        return False
    if config.exclude_odd_hour_from_effective and int(visit_row.get("odd_hour") or 0) == 1:
        return False
    return True


def _fetch_outlet_visits(
    conn: sqlite3.Connection,
    outlet_code: str,
    as_of: str,
) -> list[dict[str, Any]]:
    """Fetch all visits for an outlet on or before `as_of`, newest first."""
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT *
        FROM visits
        WHERE outlet_code = ? AND visit_date <= ?
        ORDER BY visit_date DESC, COALESCE(check_in, '00:00') DESC, visit_id DESC
        """,
        (outlet_code, as_of),
    ).fetchall()
    return [dict(r) for r in rows]


def last_visit(
    conn: sqlite3.Connection,
    outlet_code: str,
    as_of: str | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
) -> dict[str, Any] | None:
    """Return the most recent visit row (effective or failed) on or before `as_of`."""
    ref_date = as_of or config.as_of_date
    rows = _fetch_outlet_visits(conn, outlet_code, ref_date)
    return rows[0] if rows else None


def last_effective_visit(
    conn: sqlite3.Connection,
    outlet_code: str,
    as_of: str | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
) -> dict[str, Any] | None:
    """Return the most recent effective visit row on or before `as_of`."""
    ref_date = as_of or config.as_of_date
    for row in _fetch_outlet_visits(conn, outlet_code, ref_date):
        if is_effective_visit(row, config):
            return row
    return None


def days_since_effective_visit(
    conn: sqlite3.Connection,
    outlet_code: str,
    as_of: str | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
) -> int | None:
    """Return integer days since last effective visit, or None if never effectively visited."""
    ref_date = as_of or config.as_of_date
    eff = last_effective_visit(conn, outlet_code, ref_date, config)
    if eff is None:
        return None
    d_ref = datetime.strptime(ref_date, "%Y-%m-%d").date()
    d_vis = datetime.strptime(eff["visit_date"], "%Y-%m-%d").date()
    return (d_ref - d_vis).days


def visits_in_window(
    conn: sqlite3.Connection,
    outlet_code: str,
    days: int,
    as_of: str | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
) -> list[dict[str, Any]]:
    """Return all visits for an outlet within `[as_of - days, as_of]`."""
    ref_date = as_of or config.as_of_date
    d_ref = datetime.strptime(ref_date, "%Y-%m-%d").date()
    start_date = (d_ref - timedelta(days=days)).strftime("%Y-%m-%d")
    rows = _fetch_outlet_visits(conn, outlet_code, ref_date)
    return [r for r in rows if r["visit_date"] >= start_date]


def recent_failed_attempts(
    conn: sqlite3.Connection,
    outlet_code: str,
    days: int = 30,
    as_of: str | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
) -> list[dict[str, Any]]:
    """Return failed visits (closed / owner not available / odd hour) in the last `days`."""
    window = visits_in_window(conn, outlet_code, days=days, as_of=as_of, config=config)
    return [r for r in window if not is_effective_visit(r, config)]
