"""BDM endpoints: list BDMs, daily beat, and day summary."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query

from src.api.db import get_as_of_date, to_ist_iso
from src.api.deps import ApiError, get_conn
from src.domain.beat import plan_beat
from src.domain.config import DEFAULT_CONFIG

router = APIRouter(prefix="/api/bdms", tags=["bdms"])


@router.get("")
def list_bdms(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    """List all 12 BDMs with their canonical territory and outlet counts."""
    rows = conn.execute(
        """
        SELECT b.bdm_code, b.name, b.territory,
               CASE WHEN b.phone_valid = 1 THEN b.phone ELSE NULL END AS phone,
               b.joined_date,
               COUNT(o.outlet_code) AS outlet_count
        FROM bdms b
        LEFT JOIN outlets o ON o.town = b.territory
        GROUP BY b.bdm_code, b.name, b.territory, b.phone, b.phone_valid, b.joined_date
        ORDER BY b.bdm_code
        """
    ).fetchall()
    return {
        "bdms": [
            {
                "code": r["bdm_code"],
                "name": r["name"],
                "territory": r["territory"],
                "phone": r["phone"],
                "joined_date": r["joined_date"],
                "outlet_count": r["outlet_count"],
            }
            for r in rows
        ]
    }


def _validate_date(date_str: str) -> str:
    try:
        datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError as exc:
        raise ApiError(422, "invalid_date", f"Invalid date format {date_str!r}; expected YYYY-MM-DD.") from exc
    return date_str


@router.get("/{bdm_code}/beat")
def get_bdm_beat(
    bdm_code: str,
    date: str | None = Query(default=None, description="Planning date YYYY-MM-DD"),
    size: int = Query(default=DEFAULT_CONFIG.default_beat_size, ge=1, le=20),
    lat: float | None = Query(default=None, ge=-90.0, le=90.0),
    lon: float | None = Query(default=None, ge=-180.0, le=180.0),
    explain: bool = Query(default=False),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Return today's prioritized, routed beat for a BDM plus today's app progress."""
    bdm = conn.execute(
        "SELECT bdm_code, name, territory FROM bdms WHERE bdm_code = ?",
        (bdm_code,),
    ).fetchone()
    if bdm is None:
        raise ApiError(404, "bdm_not_found", f"Unknown BDM code: {bdm_code}")

    ref_date = _validate_date(date) if date else get_as_of_date()

    # Fetch today's app visits for this BDM (completed or open)
    app_rows = conn.execute(
        """
        SELECT id, outlet_code, checkin_at, completed_at, outcome, is_attempt
        FROM app_visits
        WHERE bdm_code = ? AND substr(checkin_at, 1, 10) = ?
        ORDER BY checkin_at ASC
        """,
        (bdm_code, ref_date),
    ).fetchall()

    completed_today = [
        {
            "visit_id": r["id"],
            "outlet_code": r["outlet_code"],
            "checkin_at": r["checkin_at"],
            "completed_at": r["completed_at"],
            "outcome": r["outcome"],
            "is_attempt": bool(r["is_attempt"]),
        }
        for r in app_rows
        if r["completed_at"] is not None
    ]
    open_visits = [r["id"] for r in app_rows if r["completed_at"] is None]
    completed_codes = {r["outlet_code"] for r in completed_today}

    cfg = DEFAULT_CONFIG.with_overrides(as_of_date=ref_date, default_beat_size=size)
    beat_result = plan_beat(
        conn,
        bdm_code=bdm_code,
        date=ref_date,
        size=size,
        start_lat=lat,
        start_lon=lon,
        explain=explain,
        config=cfg,
        exclude_outlet_codes=completed_codes,
    )

    progress = {
        "completed_count": len(completed_today),
        "completed_outlet_codes": sorted(completed_codes),
        "completed_visits": completed_today,
        "open_visit_id": open_visits[0] if open_visits else None,
    }

    if explain:
        assert isinstance(beat_result, dict)
        return {
            "bdm_code": bdm["bdm_code"],
            "bdm_name": bdm["name"],
            "territory": bdm["territory"],
            "date": ref_date,
            "stops": beat_result["stops"],
            "candidates": beat_result["candidates"],
            "today_progress": progress,
        }

    return {
        "bdm_code": bdm["bdm_code"],
        "bdm_name": bdm["name"],
        "territory": bdm["territory"],
        "date": ref_date,
        "stops": beat_result,
        "today_progress": progress,
    }


@router.get("/{bdm_code}/day-summary")
def get_bdm_day_summary(
    bdm_code: str,
    date: str | None = Query(default=None, description="Date YYYY-MM-DD (defaults to BEATWISE_AS_OF)"),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Return end-of-day visit, attempt, order, and field-time summary for a BDM."""
    bdm = conn.execute(
        "SELECT bdm_code, name, territory FROM bdms WHERE bdm_code = ?",
        (bdm_code,),
    ).fetchone()
    if bdm is None:
        raise ApiError(404, "bdm_not_found", f"Unknown BDM code: {bdm_code}")

    ref_date = _validate_date(date) if date else get_as_of_date()

    rows = conn.execute(
        """
        SELECT id, outlet_code, checkin_at, completed_at, duration_seconds,
               outcome, is_attempt, next_order_units, next_order_value
        FROM app_visits
        WHERE bdm_code = ? AND substr(checkin_at, 1, 10) = ?
        ORDER BY checkin_at ASC
        """,
        (bdm_code, ref_date),
    ).fetchall()

    completed = [r for r in rows if r["completed_at"] is not None]
    attempts = sum(1 for r in completed if int(r["is_attempt"] or 0) == 1)
    conversations = len(completed) - attempts
    order_units = sum(int(r["next_order_units"] or 0) for r in completed)
    order_value = sum(int(r["next_order_value"] or 0) for r in completed)

    field_seconds = 0
    first_checkin = rows[0]["checkin_at"] if rows else None
    last_completed = max((r["completed_at"] for r in completed), default=None)
    if first_checkin and last_completed:
        dt1 = datetime.fromisoformat(first_checkin.replace("Z", "+00:00"))
        dt2 = datetime.fromisoformat(last_completed.replace("Z", "+00:00"))
        field_seconds = max(0, int((dt2 - dt1).total_seconds()))

    return {
        "bdm_code": bdm["bdm_code"],
        "bdm_name": bdm["name"],
        "territory": bdm["territory"],
        "date": ref_date,
        "planned_stops": DEFAULT_CONFIG.default_beat_size,
        "visited": len(rows),
        "completed": len(completed),
        "attempts": attempts,
        "completed_with_conversation": conversations,
        "orders_captured": {
            "units": order_units,
            "value": order_value,
        },
        "time_in_field_seconds": field_seconds,
        "first_checkin_utc": first_checkin,
        "first_checkin_ist": to_ist_iso(first_checkin),
        "last_completed_utc": last_completed,
        "last_completed_ist": to_ist_iso(last_completed),
    }
