"""Visit check-in, completion, and history endpoints."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query

from src.api.db import get_as_of_date, get_checkin_radius_m, to_iso_utc, to_ist_iso
from src.api.deps import ApiError, get_clock, get_conn
from src.api.schemas import CheckinRequest, CompleteVisitRequest, ConfirmOutletRequest, FlagReasonRequest, VisitOutcome
from src.cleaning import haversine_m
from src.domain.checklists import load_checklist_templates
from src.domain.trust import evaluate_visit_trust, persist_visit_trust

router = APIRouter(prefix="/api/visits", tags=["visits"])


def _get_nearby_candidates(
    conn: sqlite3.Connection,
    outlet_code: str,
    lat: float | None,
    lon: float | None,
    radius_m: float = 100.0,
) -> list[dict[str, Any]]:
    """Combine known outlet_neighbours with live GPS nearby outlets for ambiguity checks."""
    seen: dict[str, dict[str, Any]] = {}

    nb_rows = conn.execute(
        """
        SELECT n.outlet_code, n.neighbour_code, n.distance_m, n.reason,
               o1.outlet_name AS name_1, o2.outlet_name AS name_2
        FROM outlet_neighbours n
        JOIN outlets o1 ON o1.outlet_code = n.outlet_code
        JOIN outlets o2 ON o2.outlet_code = n.neighbour_code
        WHERE n.outlet_code = ? OR n.neighbour_code = ?
        """,
        (outlet_code, outlet_code),
    ).fetchall()
    for r in nb_rows:
        if r["outlet_code"] == outlet_code:
            code, name = r["neighbour_code"], r["name_2"]
        else:
            code, name = r["outlet_code"], r["name_1"]
        seen[code] = {
            "outlet_code": code,
            "name": name,
            "distance_m": r["distance_m"],
            "source": f"neighbour:{r['reason']}",
        }

    if lat is not None and lon is not None:
        gps_rows = conn.execute(
            "SELECT outlet_code, outlet_name, latitude, longitude FROM outlets WHERE has_gps = 1"
        ).fetchall()
        for r in gps_rows:
            if r["outlet_code"] == outlet_code:
                continue
            d = haversine_m(lat, lon, float(r["latitude"]), float(r["longitude"]))
            if d <= radius_m and r["outlet_code"] not in seen:
                seen[r["outlet_code"]] = {
                    "outlet_code": r["outlet_code"],
                    "name": r["outlet_name"],
                    "distance_m": round(d, 2),
                    "source": "live_nearby",
                }

    return sorted(
        seen.values(),
        key=lambda x: (x["distance_m"] if x["distance_m"] is not None else 999999.0, x["outlet_code"]),
    )


def _serialize_visit(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "bdm_code": row["bdm_code"],
        "outlet_code": row["outlet_code"],
        "checkin_at": row["checkin_at"],
        "checkin_at_ist": to_ist_iso(row["checkin_at"]),
        "client_time": row["client_time"],
        "checkin_lat": row["checkin_lat"],
        "checkin_lon": row["checkin_lon"],
        "checkin_accuracy_m": row["checkin_accuracy_m"],
        "distance_to_outlet_m": row["distance_to_outlet_m"],
        "outlet_has_gps": bool(row["outlet_has_gps"]),
        "gps_status": row["gps_status"],
        "neighbour_confirmed": bool(row["neighbour_confirmed"]),
        "confirmed_outlet_code": row["confirmed_outlet_code"],
        "completed_at": row["completed_at"],
        "completed_at_ist": to_ist_iso(row["completed_at"]),
        "duration_seconds": row["duration_seconds"],
        "outcome": row["outcome"],
        "is_attempt": bool(row["is_attempt"]),
        "next_order_units": row["next_order_units"],
        "next_order_value": row["next_order_value"],
        "follow_up_date": row["follow_up_date"],
        "notes": row["notes"],
        "source": row["source"],
        "status": "completed" if row["completed_at"] else "open",
    }


@router.post("/checkin")
def checkin_visit(
    body: CheckinRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    now: datetime = Depends(get_clock),
) -> dict[str, Any]:
    """Start an outlet visit with idempotent UUID and GPS status recording."""
    existing = conn.execute(
        "SELECT * FROM app_visits WHERE id = ?",
        (body.id,),
    ).fetchone()
    if existing is not None:
        resp = _serialize_visit(existing)
        resp["idempotent_replay"] = True
        resp["nearby_neighbours"] = _get_nearby_candidates(
            conn, existing["outlet_code"], existing["checkin_lat"], existing["checkin_lon"]
        )
        return resp

    bdm = conn.execute("SELECT bdm_code FROM bdms WHERE bdm_code = ?", (body.bdm_code,)).fetchone()
    if bdm is None:
        raise ApiError(404, "bdm_not_found", f"Unknown BDM code: {body.bdm_code}")

    outlet = conn.execute(
        "SELECT outlet_code, latitude, longitude, has_gps FROM outlets WHERE outlet_code = ?",
        (body.outlet_code,),
    ).fetchone()
    if outlet is None:
        raise ApiError(404, "outlet_not_found", f"Unknown outlet code: {body.outlet_code}")

    if body.confirmed_outlet_code is not None:
        conf = conn.execute(
            "SELECT outlet_code FROM outlets WHERE outlet_code = ?",
            (body.confirmed_outlet_code,),
        ).fetchone()
        if conf is None:
            raise ApiError(
                404,
                "confirmed_outlet_not_found",
                f"Unknown confirmed_outlet_code: {body.confirmed_outlet_code}",
            )

    # Prevent a second open visit for the same BDM
    open_visit = conn.execute(
        "SELECT id FROM app_visits WHERE bdm_code = ? AND completed_at IS NULL",
        (body.bdm_code,),
    ).fetchone()
    if open_visit is not None:
        raise ApiError(
            409,
            "open_visit_exists",
            f"BDM {body.bdm_code} already has an open visit: {open_visit['id']}",
        )

    outlet_has_gps = bool(outlet["has_gps"])
    has_client_gps = body.lat is not None and body.lon is not None
    radius_m = get_checkin_radius_m()

    distance_m: float | None = None
    if not has_client_gps:
        gps_status = "not_provided"
    elif not outlet_has_gps:
        gps_status = "outlet_has_no_gps"
    else:
        distance_m = round(
            haversine_m(
                float(body.lat),
                float(body.lon),
                float(outlet["latitude"]),
                float(outlet["longitude"]),
            ),
            2,
        )
        if body.accuracy_m is not None and body.accuracy_m > 100.0:
            gps_status = "low_accuracy"
        elif distance_m > radius_m:
            gps_status = "far"
        else:
            gps_status = "ok"

    now_iso = to_iso_utc(now)
    confirmed_code = body.confirmed_outlet_code or body.outlet_code
    neighbour_confirmed = int(body.confirmed_outlet_code is not None)

    conn.execute(
        """
        INSERT INTO app_visits (
            id, bdm_code, outlet_code, checkin_at, client_time,
            checkin_lat, checkin_lon, checkin_accuracy_m, distance_to_outlet_m,
            outlet_has_gps, gps_status, neighbour_confirmed, confirmed_outlet_code,
            source, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'app', ?)
        """,
        (
            body.id,
            body.bdm_code,
            body.outlet_code,
            now_iso,
            body.client_time,
            body.lat if has_client_gps else None,
            body.lon if has_client_gps else None,
            body.accuracy_m,
            distance_m,
            int(outlet_has_gps),
            gps_status,
            neighbour_confirmed,
            confirmed_code,
            now_iso,
        ),
    )
    conn.commit()

    created = conn.execute("SELECT * FROM app_visits WHERE id = ?", (body.id,)).fetchone()
    trust_res = evaluate_visit_trust(conn, body.id, now_utc=now, radius_m=radius_m)
    persist_visit_trust(conn, trust_res)

    resp = _serialize_visit(created)
    resp["idempotent_replay"] = False
    resp["nearby_neighbours"] = _get_nearby_candidates(
        conn, body.outlet_code, body.lat if has_client_gps else None, body.lon if has_client_gps else None
    )
    resp["trust"] = trust_res
    return resp


@router.post("/{visit_id}/complete")
def complete_visit(
    visit_id: str,
    body: CompleteVisitRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    now: datetime = Depends(get_clock),
) -> dict[str, Any]:
    """Complete an open visit with outcome, optional order/follow-up, and checklist answers."""
    visit = conn.execute("SELECT * FROM app_visits WHERE id = ?", (visit_id,)).fetchone()
    if visit is None:
        raise ApiError(404, "visit_not_found", f"Unknown visit_id: {visit_id}")

    outlet = conn.execute(
        "SELECT outlet_type FROM outlets WHERE outlet_code = ?",
        (visit["outlet_code"],),
    ).fetchone()
    templates = load_checklist_templates()
    valid_items = {it["id"] for it in templates[outlet["outlet_type"]]["items"]}

    for ans in body.responses:
        if ans.item_id not in valid_items:
            raise ApiError(
                422,
                "invalid_checklist_item",
                f"Item {ans.item_id!r} does not belong to {outlet['outlet_type']} checklist.",
            )

    incoming_answers = {ans.item_id: json.dumps(ans.value, sort_keys=True) for ans in body.responses}

    # Idempotency check if already completed
    if visit["completed_at"] is not None:
        existing_rows = conn.execute(
            "SELECT item_id, response_json FROM app_checklist_responses WHERE visit_id = ?",
            (visit_id,),
        ).fetchall()
        existing_answers = {r["item_id"]: r["response_json"] for r in existing_rows}

        same_payload = (
            visit["outcome"] == body.outcome.value
            and visit["next_order_units"] == body.next_order_units
            and visit["next_order_value"] == body.next_order_value
            and visit["follow_up_date"] == body.follow_up_date
            and visit["notes"] == body.notes
            and existing_answers == incoming_answers
        )
        if not same_payload:
            raise ApiError(
                409,
                "visit_already_completed",
                f"Visit {visit_id} was already completed with a different payload.",
            )
        resp = _serialize_visit(visit)
        resp["idempotent_replay"] = True
        resp["responses"] = [
            {"item_id": k, "value": json.loads(v)} for k, v in sorted(existing_answers.items())
        ]
        return resp

    now_iso = to_iso_utc(now)
    checkin_dt = datetime.fromisoformat(visit["checkin_at"].replace("Z", "+00:00"))
    completed_dt = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
    duration_sec = max(0, int((completed_dt - checkin_dt).total_seconds()))

    is_attempt = int(body.outcome in (VisitOutcome.shop_closed, VisitOutcome.owner_unavailable))

    moved_m: float | None = None
    if (
        body.lat is not None
        and body.lon is not None
        and visit["checkin_lat"] is not None
        and visit["checkin_lon"] is not None
    ):
        moved_m = round(
            haversine_m(
                float(visit["checkin_lat"]),
                float(visit["checkin_lon"]),
                float(body.lat),
                float(body.lon),
            ),
            2,
        )

    conn.execute(
        """
        UPDATE app_visits
        SET completed_at = ?, duration_seconds = ?, outcome = ?, is_attempt = ?,
            next_order_units = ?, next_order_value = ?, follow_up_date = ?, notes = ?,
            complete_lat = ?, complete_lon = ?, complete_accuracy_m = ?,
            distance_moved_during_visit_m = ?
        WHERE id = ?
        """,
        (
            now_iso,
            duration_sec,
            body.outcome.value,
            is_attempt,
            body.next_order_units,
            body.next_order_value,
            body.follow_up_date,
            body.notes,
            body.lat,
            body.lon,
            body.accuracy_m,
            moved_m,
            visit_id,
        ),
    )

    for ans in body.responses:
        conn.execute(
            """
            INSERT INTO app_checklist_responses (visit_id, item_id, response_json, answered_at)
            VALUES (?, ?, ?, ?)
            """,
            (visit_id, ans.item_id, json.dumps(ans.value, sort_keys=True), now_iso),
        )
    conn.commit()

    trust_res = evaluate_visit_trust(conn, visit_id, now_utc=now, radius_m=get_checkin_radius_m())
    persist_visit_trust(conn, trust_res)

    updated = conn.execute("SELECT * FROM app_visits WHERE id = ?", (visit_id,)).fetchone()
    resp = _serialize_visit(updated)
    resp["idempotent_replay"] = False
    resp["distance_moved_during_visit_m"] = moved_m
    resp["responses"] = [{"item_id": ans.item_id, "value": ans.value} for ans in body.responses]
    resp["trust"] = trust_res
    return resp


@router.get("")
def list_visits(
    bdm_code: str = Query(..., min_length=1),
    date: str | None = Query(default=None, description="Date YYYY-MM-DD (defaults to BEATWISE_AS_OF)"),
    limit: int = Query(default=50, ge=1, le=200),
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """List app_visits for a BDM on a given date."""
    ref_date = date or get_as_of_date()
    rows = conn.execute(
        """
        SELECT v.*, o.outlet_name, t.location_status, t.conversation_status, t.trust_score, t.headline
        FROM app_visits v
        JOIN outlets o ON o.outlet_code = v.outlet_code
        LEFT JOIN visit_trust t ON t.visit_id = v.id
        WHERE v.bdm_code = ? AND substr(v.checkin_at, 1, 10) = ?
        ORDER BY v.checkin_at DESC
        LIMIT ?
        """,
        (bdm_code, ref_date, limit),
    ).fetchall()

    visits_out = []
    for r in rows:
        item = _serialize_visit(r)
        item["outlet_name"] = r["outlet_name"]
        item["location_status"] = r["location_status"]
        item["conversation_status"] = r["conversation_status"]
        item["trust_score"] = r["trust_score"]
        item["headline"] = r["headline"]
        needs_reason = conn.execute(
            "SELECT COUNT(*) FROM visit_flags WHERE visit_id = ? AND severity IN ('warn', 'high') AND bdm_reason IS NULL",
            (r["id"],),
        ).fetchone()[0]
        item["needs_reason_count"] = int(needs_reason)
        visits_out.append(item)

    return {"bdm_code": bdm_code, "date": ref_date, "visits": visits_out}


@router.get("/{visit_id}/trust")
def get_visit_trust(
    visit_id: str,
    conn: sqlite3.Connection = Depends(get_conn),
    now: datetime = Depends(get_clock),
) -> dict[str, Any]:
    """Return persisted trust verdict and flags for a visit."""
    v = conn.execute("SELECT id FROM app_visits WHERE id = ?", (visit_id,)).fetchone()
    if v is None:
        raise ApiError(404, "visit_not_found", f"Unknown visit_id: {visit_id}")

    t = conn.execute("SELECT * FROM visit_trust WHERE visit_id = ?", (visit_id,)).fetchone()
    if t is None:
        res = evaluate_visit_trust(conn, visit_id, now_utc=now, radius_m=get_checkin_radius_m())
        persist_visit_trust(conn, res)
        return res

    flag_rows = conn.execute(
        "SELECT * FROM visit_flags WHERE visit_id = ? ORDER BY code",
        (visit_id,),
    ).fetchall()
    return {
        "visit_id": visit_id,
        "effective_outlet_code": t["effective_outlet_code"],
        "location_status": t["location_status"],
        "conversation_status": t["conversation_status"],
        "trust_score": t["trust_score"],
        "headline": t["headline"],
        "computed_at": t["computed_at"],
        "flags": [
            {
                "code": fr["code"],
                "severity": fr["severity"],
                "message": fr["message"],
                "evidence": json.loads(fr["evidence_json"]),
                "bdm_reason": fr["bdm_reason"],
                "reason_added_at": fr["reason_added_at"],
            }
            for fr in flag_rows
        ],
    }


@router.post("/{visit_id}/flags/{code}/reason")
def add_flag_reason(
    visit_id: str,
    code: str,
    body: FlagReasonRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    now: datetime = Depends(get_clock),
) -> dict[str, Any]:
    """Allow a BDM to attach a short explanation (max 200 chars) to a visit flag."""
    flag = conn.execute(
        "SELECT * FROM visit_flags WHERE visit_id = ? AND code = ?",
        (visit_id, code),
    ).fetchone()
    if flag is None:
        raise ApiError(404, "flag_not_found", f"Flag {code!r} not found on visit {visit_id!r}.")

    now_iso = to_iso_utc(now)
    reason_clean = body.reason.strip()
    conn.execute(
        "UPDATE visit_flags SET bdm_reason = ?, reason_added_at = ? WHERE visit_id = ? AND code = ?",
        (reason_clean, now_iso, visit_id, code),
    )
    conn.commit()
    return {
        "visit_id": visit_id,
        "code": code,
        "bdm_reason": reason_clean,
        "reason_added_at": now_iso,
    }


@router.post("/{visit_id}/confirm-outlet")
def confirm_visit_outlet(
    visit_id: str,
    body: ConfirmOutletRequest,
    conn: sqlite3.Connection = Depends(get_conn),
    now: datetime = Depends(get_clock),
) -> dict[str, Any]:
    """Confirm which shop the BDM is standing in for an ambiguous/neighbour check-in."""
    visit = conn.execute("SELECT * FROM app_visits WHERE id = ?", (visit_id,)).fetchone()
    if visit is None:
        raise ApiError(404, "visit_not_found", f"Unknown visit_id: {visit_id}")

    outlet = conn.execute(
        "SELECT outlet_code, latitude, longitude, has_gps FROM outlets WHERE outlet_code = ?",
        (body.confirmed_outlet_code,),
    ).fetchone()
    if outlet is None:
        raise ApiError(404, "outlet_not_found", f"Unknown outlet_code: {body.confirmed_outlet_code}")

    dist_m = visit["distance_to_outlet_m"]
    if visit["checkin_lat"] is not None and visit["checkin_lon"] is not None and outlet["has_gps"]:
        dist_m = round(
            haversine_m(
                float(visit["checkin_lat"]),
                float(visit["checkin_lon"]),
                float(outlet["latitude"]),
                float(outlet["longitude"]),
            ),
            2,
        )

    conn.execute(
        """
        UPDATE app_visits
        SET confirmed_outlet_code = ?, neighbour_confirmed = 1, distance_to_outlet_m = ?
        WHERE id = ?
        """,
        (body.confirmed_outlet_code, dist_m, visit_id),
    )
    conn.commit()

    trust_res = evaluate_visit_trust(conn, visit_id, now_utc=now, radius_m=get_checkin_radius_m())
    persist_visit_trust(conn, trust_res)
    updated = conn.execute("SELECT * FROM app_visits WHERE id = ?", (visit_id,)).fetchone()
    resp = _serialize_visit(updated)
    resp["trust"] = trust_res
    return resp


@router.get("/{visit_id}")
def get_visit_detail(
    visit_id: str,
    conn: sqlite3.Connection = Depends(get_conn),
) -> dict[str, Any]:
    """Return full detail for a single app visit including checklist responses."""
    row = conn.execute(
        """
        SELECT v.*, o.outlet_name
        FROM app_visits v
        JOIN outlets o ON o.outlet_code = v.outlet_code
        WHERE v.id = ?
        """,
        (visit_id,),
    ).fetchone()
    if row is None:
        raise ApiError(404, "visit_not_found", f"Unknown visit_id: {visit_id}")

    resp_rows = conn.execute(
        "SELECT item_id, response_json, answered_at FROM app_checklist_responses WHERE visit_id = ? ORDER BY id",
        (visit_id,),
    ).fetchall()

    detail = _serialize_visit(row)
    detail["outlet_name"] = row["outlet_name"]
    detail["responses"] = [
        {
            "item_id": rr["item_id"],
            "value": json.loads(rr["response_json"]),
            "answered_at": rr["answered_at"],
        }
        for rr in resp_rows
    ]
    return detail
