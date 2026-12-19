"""Outlet snapshot builder for the BeatWise outlet card."""

from __future__ import annotations

import sqlite3
from typing import Any

from src.domain.config import BeatConfig, DEFAULT_CONFIG
from src.domain.visits import (
    days_since_effective_visit,
    last_effective_visit,
    recent_failed_attempts,
    visits_in_window,
)


def _calc_asp(value: int, units: int) -> float | None:
    if units <= 0:
        return None
    return round(float(value) / float(units), 2)


def outlet_snapshot(
    conn: sqlite3.Connection,
    outlet_code: str,
    as_of: str | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
) -> dict[str, Any]:
    """Return a structured snapshot dict for the outlet card."""
    ref_date = as_of or config.as_of_date
    conn.row_factory = sqlite3.Row

    row = conn.execute(
        """
        SELECT o.*, m.as_of_month, m.last_month_value, m.prev_month_value,
               m.last_month_units, m.prev_month_units, m.mom_change_pct,
               m.avg_3m_value, m.months_billed_of_6, m.months_since_last_bill,
               m.billing_state, m.total_6m_value, m.value_rank_pct
        FROM outlets o
        JOIN outlet_metrics m ON m.outlet_code = o.outlet_code
        WHERE o.outlet_code = ?
        """,
        (outlet_code,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown outlet_code: {outlet_code!r}")
    data = dict(row)

    # Status conflict check
    rec_status = data["recorded_status"]
    b_state = data["billing_state"]
    status_conflict = (
        (rec_status in ("Inactive", "Dormant", "Hold") and b_state == "Active")
        or (rec_status == "Active" and b_state in ("Never billed", "Dormant"))
    )

    # 6-month sparkline
    billing_rows = conn.execute(
        "SELECT month, units, value, billed FROM billing WHERE outlet_code = ? ORDER BY month",
        (outlet_code,),
    ).fetchall()
    by_month = {r["month"]: dict(r) for r in billing_rows}
    all_months = [
        r[0] for r in conn.execute("SELECT DISTINCT month FROM billing ORDER BY month").fetchall()
    ]
    sparkline = [
        by_month.get(m, {"month": m, "units": 0, "value": 0, "billed": 0})
        for m in all_months
    ]

    last_val = int(data["last_month_value"] or 0)
    prev_val = int(data["prev_month_value"] or 0)
    last_units = int(data["last_month_units"] or 0)
    prev_units = int(data["prev_month_units"] or 0)

    asp_last = _calc_asp(last_val, last_units)
    asp_prev = _calc_asp(prev_val, prev_units)
    asp_change_pct = (
        round(((asp_last - asp_prev) / asp_prev) * 100.0, 2)
        if asp_last is not None and asp_prev is not None and asp_prev > 0
        else None
    )

    # Relationship
    last_eff = last_effective_visit(conn, outlet_code, ref_date, config)
    days_since_eff = days_since_effective_visit(conn, outlet_code, ref_date, config)
    v30 = visits_in_window(conn, outlet_code, days=30, as_of=ref_date, config=config)
    v90 = visits_in_window(conn, outlet_code, days=90, as_of=ref_date, config=config)
    failed = recent_failed_attempts(conn, outlet_code, days=30, as_of=ref_date, config=config)

    last_commitment = None
    if last_eff and (last_eff.get("remarks") or "").strip():
        last_commitment = last_eff["remarks"].strip()

    # Neighbours
    nb_rows = conn.execute(
        """
        SELECT n.outlet_code, n.neighbour_code, n.distance_m, n.reason,
               o1.outlet_name AS name_1, o2.outlet_name AS name_2
        FROM outlet_neighbours n
        JOIN outlets o1 ON o1.outlet_code = n.outlet_code
        JOIN outlets o2 ON o2.outlet_code = n.neighbour_code
        WHERE n.outlet_code = ? OR n.neighbour_code = ?
        ORDER BY COALESCE(n.distance_m, 999999)
        """,
        (outlet_code, outlet_code),
    ).fetchall()
    neighbours = []
    for nr in nb_rows:
        if nr["outlet_code"] == outlet_code:
            neighbours.append(
                {
                    "outlet_code": nr["neighbour_code"],
                    "name": nr["name_2"],
                    "distance_m": nr["distance_m"],
                    "reason": nr["reason"],
                }
            )
        else:
            neighbours.append(
                {
                    "outlet_code": nr["outlet_code"],
                    "name": nr["name_1"],
                    "distance_m": nr["distance_m"],
                    "reason": nr["reason"],
                }
            )

    warnings: list[str] = []
    if not data["has_gps"]:
        warnings.append("no_gps")
    if not data["phone_valid"]:
        warnings.append("missing_or_invalid_phone")
    if data["is_blank_name"]:
        warnings.append("missing_name_fallback")
    if status_conflict:
        warnings.append(f"status_conflict: recorded={rec_status} vs billing={b_state}")

    return {
        "identity": {
            "outlet_code": data["outlet_code"],
            "name": data["outlet_name"],
            "type": data["outlet_type"],
            "town": data["town"],
            "owner": data["owner_name"],
            "phone": data["phone"],
            "credit_days": data["credit_days"],
            "is_cod": bool(data["is_cod"]),
            "onboarded_date": data["onboarded_date"],
            "recorded_status": rec_status,
            "billing_state": b_state,
            "status_conflict": status_conflict,
        },
        "performance": {
            "as_of_month": data["as_of_month"],
            "last_month_units": last_units,
            "last_month_value": last_val,
            "prev_month_units": prev_units,
            "prev_month_value": prev_val,
            "mom_change_pct": data["mom_change_pct"],
            "avg_3m_value": data["avg_3m_value"],
            "months_billed_of_6": data["months_billed_of_6"],
            "total_6m_value": data["total_6m_value"],
            "sparkline": sparkline,
            "asp_last_month": asp_last,
            "asp_prev_month": asp_prev,
            "asp_change_pct": asp_change_pct,
        },
        "relationship": {
            "last_effective_visit": (
                {
                    "visit_id": last_eff["visit_id"],
                    "visit_date": last_eff["visit_date"],
                    "purpose": last_eff["purpose"],
                    "remarks": last_eff["remarks"],
                }
                if last_eff
                else None
            ),
            "days_since_effective_visit": days_since_eff,
            "visits_last_30d": len(v30),
            "visits_last_90d": len(v90),
            "recent_failed_attempts": [
                {
                    "visit_id": f["visit_id"],
                    "visit_date": f["visit_date"],
                    "remarks": f["remarks"],
                }
                for f in failed
            ],
            "last_commitment_text": last_commitment,
        },
        "context": {
            "neighbours": neighbours,
            "data_warnings": warnings,
        },
    }
