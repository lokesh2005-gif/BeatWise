"""Read-only manager analytics endpoints."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Query

from src.api.deps import ApiError, get_conn
from src.domain.trust import (
    manager_master_data_fixes,
    manager_neighbour_clusters,
    manager_time_allocation,
    manager_trust_summary,
)

router = APIRouter(prefix="/api/manager", tags=["manager"])


@router.get("/trust-summary")
def get_trust_summary(
    start: str | None = Query(default=None, description="Start date YYYY-MM-DD"),
    end: str | None = Query(default=None, description="End date YYYY-MM-DD"),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    return manager_trust_summary(conn, start_date=start, end_date=end)


@router.get("/time-allocation")
def get_time_allocation(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return manager_time_allocation(conn)


@router.get("/neighbour-clusters")
def get_neighbour_clusters(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return {"clusters": manager_neighbour_clusters(conn)}


@router.get("/master-data-fixes")
def get_master_data_fixes(conn: sqlite3.Connection = Depends(get_conn)) -> dict[str, Any]:
    return manager_master_data_fixes(conn)


@router.get("/bdms/{bdm_code}/visits")
def get_manager_bdm_visits(
    bdm_code: str,
    start: str | None = Query(default=None),
    end: str | None = Query(default=None),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    bdm = conn.execute("SELECT bdm_code, name, territory FROM bdms WHERE bdm_code = ?", (bdm_code,)).fetchone()
    if bdm is None:
        raise ApiError(404, "bdm_not_found", f"Unknown BDM code: {bdm_code}")

    where = ["v.bdm_code = ?"]
    params: list[Any] = [bdm_code]
    if start:
        where.append("substr(v.checkin_at, 1, 10) >= ?")
        params.append(start)
    if end:
        where.append("substr(v.checkin_at, 1, 10) <= ?")
        params.append(end)

    rows = conn.execute(
        f"""
        SELECT v.id, v.outlet_code, v.confirmed_outlet_code, v.checkin_at, v.duration_seconds,
               v.outcome, v.source, o.outlet_name,
               t.effective_outlet_code, t.location_status, t.conversation_status, t.trust_score, t.headline
        FROM app_visits v
        JOIN outlets o ON o.outlet_code = COALESCE(v.confirmed_outlet_code, v.outlet_code)
        LEFT JOIN visit_trust t ON t.visit_id = v.id
        WHERE {" AND ".join(where)}
        ORDER BY v.checkin_at DESC
        LIMIT 100
        """,
        params,
    ).fetchall()

    visits_out = []
    for r in rows:
        flags = conn.execute(
            "SELECT code, severity, message, evidence_json, bdm_reason, reason_added_at FROM visit_flags WHERE visit_id = ?",
            (r["id"],),
        ).fetchall()
        visits_out.append(
            {
                "id": r["id"],
                "outlet_code": r["effective_outlet_code"] or r["outlet_code"],
                "outlet_name": r["outlet_name"],
                "checkin_at": r["checkin_at"],
                "duration_seconds": r["duration_seconds"],
                "outcome": r["outcome"],
                "source": r["source"],
                "location_status": r["location_status"],
                "conversation_status": r["conversation_status"],
                "trust_score": r["trust_score"],
                "headline": r["headline"],
                "flags": [
                    {
                        "code": f["code"],
                        "severity": f["severity"],
                        "message": f["message"],
                        "evidence": json.loads(f["evidence_json"]),
                        "bdm_reason": f["bdm_reason"],
                        "reason_added_at": f["reason_added_at"],
                    }
                    for f in flags
                ],
            }
        )
    return {"bdm": dict(bdm), "visits": visits_out}
