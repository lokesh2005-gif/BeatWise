"""Outlet endpoints: search, nearby GPS lookup, and full outlet card detail."""

from __future__ import annotations

import sqlite3
from typing import Any

from fastapi import APIRouter, Depends, Query

from src.api.db import get_as_of_date
from src.api.deps import ApiError, get_conn
from src.cleaning import haversine_m
from src.domain.checklists import checklist_for
from src.domain.config import DEFAULT_CONFIG
from src.domain.snapshot import outlet_snapshot

router = APIRouter(prefix="/api/outlets", tags=["outlets"])


@router.get("/search")
def search_outlets(
    q: str = Query(default="", description="Case-insensitive search by name, owner, or code"),
    bdm_code: str | None = Query(default=None, description="Optional BDM code to filter by territory"),
    limit: int = Query(default=20, ge=1, le=50),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Search outlets for unplanned visits."""
    territory: str | None = None
    if bdm_code:
        bdm = conn.execute(
            "SELECT territory FROM bdms WHERE bdm_code = ?",
            (bdm_code,),
        ).fetchone()
        if bdm is None:
            raise ApiError(404, "bdm_not_found", f"Unknown BDM code: {bdm_code}")
        territory = str(bdm["territory"])

    pattern = f"%{q.strip().lower()}%"
    sql = """
        SELECT o.outlet_code, o.outlet_name, o.outlet_type, o.town, o.owner_name,
               o.has_gps, m.billing_state, m.total_6m_value
        FROM outlets o
        JOIN outlet_metrics m ON m.outlet_code = o.outlet_code
        WHERE (
            lower(o.outlet_name) LIKE ?
            OR lower(o.owner_name) LIKE ?
            OR lower(o.outlet_code) LIKE ?
        )
    """
    params: list[Any] = [pattern, pattern, pattern]
    if territory is not None:
        sql += " AND o.town = ?"
        params.append(territory)
    sql += " ORDER BY m.total_6m_value DESC, o.outlet_code ASC LIMIT ?"
    params.append(limit)

    rows = conn.execute(sql, params).fetchall()
    return {
        "query": q,
        "bdm_code": bdm_code,
        "results": [
            {
                "outlet_code": r["outlet_code"],
                "name": r["outlet_name"],
                "type": r["outlet_type"],
                "town": r["town"],
                "owner": r["owner_name"],
                "has_gps": bool(r["has_gps"]),
                "billing_state": r["billing_state"],
                "in_territory": True if territory is None else (r["town"] == territory),
            }
            for r in rows
        ],
    }


@router.get("/nearby")
def nearby_outlets(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    radius_m: float = Query(default=100.0, ge=1.0, le=50000.0),
    limit: int = Query(default=5, ge=1, le=50),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Return GPS-enabled outlets within `radius_m` sorted by haversine distance."""
    rows = conn.execute(
        """
        SELECT outlet_code, outlet_name, outlet_type, owner_name, town, latitude, longitude
        FROM outlets
        WHERE has_gps = 1
        """
    ).fetchall()

    matches = []
    for r in rows:
        d = haversine_m(lat, lon, float(r["latitude"]), float(r["longitude"]))
        if d <= radius_m:
            matches.append(
                {
                    "outlet_code": r["outlet_code"],
                    "name": r["outlet_name"],
                    "type": r["outlet_type"],
                    "owner": r["owner_name"],
                    "town": r["town"],
                    "distance_m": round(d, 2),
                }
            )
    matches.sort(key=lambda x: (x["distance_m"], x["outlet_code"]))
    return {
        "lat": lat,
        "lon": lon,
        "radius_m": radius_m,
        "outlets": matches[:limit],
    }


@router.get("/{outlet_code}")
def get_outlet_detail(
    outlet_code: str,
    date: str | None = Query(default=None, description="Reference date YYYY-MM-DD"),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Return full outlet snapshot, dynamic 5-item checklist, and neighbours."""
    ref_date = date or get_as_of_date()
    cfg = DEFAULT_CONFIG.with_overrides(as_of_date=ref_date)
    try:
        snap = outlet_snapshot(conn, outlet_code, as_of=ref_date, config=cfg)
        cl = checklist_for(conn, outlet_code, as_of=ref_date, config=cfg)
    except ValueError as exc:
        raise ApiError(404, "outlet_not_found", str(exc)) from exc

    return {
        "snapshot": snap,
        "checklist": cl,
        "neighbours": snap["context"]["neighbours"],
    }
