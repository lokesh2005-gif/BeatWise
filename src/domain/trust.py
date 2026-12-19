"""Pure visit-trust evaluation, flag generation, and manager analytics."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from src.cleaning import haversine_m
from src.domain.beat import plan_beat
from src.domain.config import BeatConfig, DEFAULT_CONFIG
from src.domain.priority import assign_tier

IST_TZ = ZoneInfo("Asia/Kolkata")


def _parse_utc(iso_str: str) -> datetime:
    dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _to_ist(iso_str: str) -> datetime:
    return _parse_utc(iso_str).astimezone(IST_TZ)


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _get_50m_neighbours(conn: sqlite3.Connection, outlet_code: str, radius_m: float) -> list[dict[str, Any]]:
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT n.outlet_code, n.neighbour_code, n.distance_m, n.reason,
               o1.outlet_name AS name_1, o2.outlet_name AS name_2
        FROM outlet_neighbours n
        JOIN outlets o1 ON o1.outlet_code = n.outlet_code
        JOIN outlets o2 ON o2.outlet_code = n.neighbour_code
        WHERE (n.outlet_code = ? OR n.neighbour_code = ?)
          AND n.distance_m IS NOT NULL AND n.distance_m <= ?
        ORDER BY n.distance_m ASC
        """,
        (outlet_code, outlet_code, radius_m),
    ).fetchall()
    out = []
    for r in rows:
        if r["outlet_code"] == outlet_code:
            out.append({"outlet_code": r["neighbour_code"], "name": r["name_2"], "distance_m": r["distance_m"]})
        else:
            out.append({"outlet_code": r["outlet_code"], "name": r["name_1"], "distance_m": r["distance_m"]})
    return out


def evaluate_visit_trust(
    conn: sqlite3.Connection,
    visit_id: str,
    now_utc: datetime | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
    radius_m: float | None = None,
) -> dict[str, Any]:
    """Evaluate location_status, conversation_status, flags, and trust_score for an app_visit."""
    conn.row_factory = sqlite3.Row
    v = conn.execute("SELECT * FROM app_visits WHERE id = ?", (visit_id,)).fetchone()
    if v is None:
        raise ValueError(f"Unknown visit_id: {visit_id!r}")

    eff_radius = config.checkin_radius_m if radius_m is None else float(radius_m)
    planned_code = v["outlet_code"]
    effective_code = v["confirmed_outlet_code"] or planned_code
    reattributed = effective_code != planned_code

    outlet = conn.execute(
        """
        SELECT o.*, m.billing_state, m.total_6m_value
        FROM outlets o
        JOIN outlet_metrics m ON m.outlet_code = o.outlet_code
        WHERE o.outlet_code = ?
        """,
        (effective_code,),
    ).fetchone()
    if outlet is None:
        raise ValueError(f"Unknown effective outlet_code: {effective_code!r}")

    bdm = conn.execute("SELECT territory FROM bdms WHERE bdm_code = ?", (v["bdm_code"],)).fetchone()
    bdm_territory = bdm["territory"] if bdm else None

    # Recompute distance to effective outlet (handles reattributed confirmed_outlet_code cleanly)
    has_client_gps = v["checkin_lat"] is not None and v["checkin_lon"] is not None
    outlet_has_gps = bool(outlet["has_gps"])
    eff_dist_m: float | None = None
    if has_client_gps and outlet_has_gps:
        eff_dist_m = round(
            haversine_m(
                float(v["checkin_lat"]),
                float(v["checkin_lon"]),
                float(outlet["latitude"]),
                float(outlet["longitude"]),
            ),
            2,
        )

    nb_50m = _get_50m_neighbours(conn, effective_code, config.neighbour_ambiguity_radius_m)
    acc = v["checkin_accuracy_m"]

    # 1. Location status
    if not outlet_has_gps:
        location_status = "unverified_no_gps_on_file"
    elif not has_client_gps or (acc is not None and float(acc) > config.max_gps_accuracy_m):
        location_status = "unverified_no_signal"
    elif eff_dist_m is not None and eff_dist_m > eff_radius:
        location_status = "unverified_far"
    elif nb_50m and not bool(v["neighbour_confirmed"]):
        location_status = "verified_ambiguous"
    else:
        location_status = "verified"

    # 2. Conversation status
    ans_count = conn.execute(
        "SELECT COUNT(*) FROM app_checklist_responses WHERE visit_id = ?",
        (visit_id,),
    ).fetchone()[0]
    dur = v["duration_seconds"]
    outcome = v["outcome"]

    if v["completed_at"] is None:
        conversation_status = "open"
    elif outcome in ("shop_closed", "owner_unavailable"):
        conversation_status = "attempt"
    elif (
        dur is not None
        and int(dur) >= config.min_conversation_seconds
        and (ans_count > 0 or outcome in ("ordered", "collected_payment"))
    ):
        conversation_status = "conversation"
    else:
        conversation_status = "too_short"

    # 3. Flags
    flags: list[dict[str, Any]] = []

    def add_flag(code: str, severity: str, message: str, evidence: dict[str, Any]) -> None:
        flags.append(
            {
                "code": code,
                "severity": severity,
                "message": message,
                "evidence": evidence,
            }
        )

    if reattributed:
        add_flag(
            "planned_vs_confirmed",
            "info",
            f"Planned {planned_code}, confirmed at {effective_code}.",
            {"planned_outlet_code": planned_code, "confirmed_outlet_code": effective_code},
        )

    if location_status == "verified_ambiguous":
        nb_names = ", ".join(f"{n['name']} ({n['outlet_code']}, {round(n['distance_m'])}m)" for n in nb_50m)
        add_flag(
            "neighbour_unconfirmed",
            "warn",
            f"Shop shares location within {int(config.neighbour_ambiguity_radius_m)}m with {nb_names}; confirm which shop you were in.",
            {"neighbours": nb_50m, "distance_m": eff_dist_m},
        )
    elif location_status == "unverified_far":
        add_flag(
            "location_far",
            "warn",
            f"Check-in was {round(eff_dist_m or 0)} m from the outlet (threshold {int(eff_radius)} m).",
            {"distance_m": eff_dist_m, "radius_m": eff_radius},
        )
    elif location_status == "unverified_no_gps_on_file":
        add_flag(
            "outlet_missing_gps",
            "info",
            "This outlet has no GPS coordinates on file yet — our master data gap, not a rep issue.",
            {"outlet_code": effective_code},
        )
    elif location_status == "unverified_no_signal":
        add_flag(
            "no_gps_signal",
            "info",
            "Device did not provide accurate GPS (missing signal or accuracy > 100 m).",
            {"accuracy_m": acc, "has_client_gps": has_client_gps},
        )

    # Very short conversation
    if (
        v["completed_at"] is not None
        and outcome not in ("shop_closed", "owner_unavailable")
        and (ans_count > 0 or outcome == "ordered")
        and dur is not None
        and int(dur) < config.very_short_conversation_seconds
    ):
        add_flag(
            "very_short_conversation",
            "high",
            f"Checklist/order logged in {int(dur)}s (under {config.very_short_conversation_seconds}s).",
            {"duration_seconds": int(dur), "answers": ans_count, "outcome": outcome},
        )

    # Odd hour & Sunday in Asia/Kolkata
    ist_dt = _to_ist(v["checkin_at"])
    if ist_dt.hour < config.odd_hour_start or ist_dt.hour >= config.odd_hour_end:
        add_flag(
            "odd_hour",
            "warn",
            f"Checked in at {ist_dt.strftime('%H:%M')} IST (outside {config.odd_hour_start:02d}:00–{config.odd_hour_end:02d}:00).",
            {"checkin_ist": ist_dt.isoformat(), "hour_ist": ist_dt.hour},
        )
    if ist_dt.weekday() == 6:
        add_flag(
            "sunday_visit",
            "info",
            "Visit logged on a Sunday.",
            {"checkin_ist": ist_dt.isoformat()},
        )

    # Out of territory
    if bdm_territory and outlet["town"] != bdm_territory:
        add_flag(
            "out_of_territory",
            "info",
            f"Outlet is in {outlet['town']} while BDM territory is {bdm_territory} (e.g. colleague cover).",
            {"outlet_town": outlet["town"], "bdm_territory": bdm_territory},
        )

    # Time on dead outlet
    if outlet["billing_state"] == "Never billed":
        add_flag(
            "time_on_dead_outlet",
            "info",
            "Outlet has never billed in the last 6 months.",
            {"outlet_code": effective_code, "billing_state": outlet["billing_state"]},
        )

    # Open visit left > 4 hours
    ref_now = now_utc or datetime.now(timezone.utc)
    if v["completed_at"] is None:
        elapsed_h = (ref_now - _parse_utc(v["checkin_at"])).total_seconds() / 3600.0
        if elapsed_h > config.open_visit_stale_hours:
            add_flag(
                "checkin_without_complete",
                "warn",
                f"Visit left open for {elapsed_h:.1f} hours (likely forgot to tap Finish).",
                {"elapsed_hours": round(elapsed_h, 2)},
            )

    # Left outlet before completing
    moved_m = v["distance_moved_during_visit_m"] if "distance_moved_during_visit_m" in v.keys() else None
    if moved_m is not None and float(moved_m) > eff_radius:
        add_flag(
            "left_outlet_before_complete",
            "info",
            f"Completed {round(float(moved_m))} m away from check-in point.",
            {"distance_moved_m": float(moved_m)},
        )

    # Attempt pattern: >=3 failed attempts at same effective outlet within 30 days
    checkin_date_ist = ist_dt.date()
    win_start = (checkin_date_ist - timedelta(days=config.attempt_pattern_days)).strftime("%Y-%m-%d")
    win_end = checkin_date_ist.strftime("%Y-%m-%d")

    app_attempts = conn.execute(
        """
        SELECT COUNT(*) FROM app_visits
        WHERE COALESCE(confirmed_outlet_code, outlet_code) = ?
          AND is_attempt = 1
          AND substr(checkin_at, 1, 10) BETWEEN ? AND ?
        """,
        (effective_code, win_start, win_end),
    ).fetchone()[0]
    hist_attempts = conn.execute(
        """
        SELECT COUNT(*) FROM visits
        WHERE outlet_code = ?
          AND lower(trim(remarks)) IN ('shop closed', 'owner not available')
          AND visit_date BETWEEN ? AND ?
        """,
        (effective_code, win_start, win_end),
    ).fetchone()[0]
    total_attempts = int(app_attempts) + int(hist_attempts)
    if total_attempts >= config.attempt_pattern_count:
        add_flag(
            "attempt_pattern",
            "warn",
            f"{total_attempts} failed attempts at this shop in {config.attempt_pattern_days} days — consider calling ahead or checking opening hours.",
            {"attempts_30d": total_attempts},
        )

    # Same-BDM same-day checks: impossible_travel & repeated_coordinates
    if has_client_gps:
        day_str_ist = ist_dt.strftime("%Y-%m-%d")
        other_rows = conn.execute(
            """
            SELECT id, COALESCE(confirmed_outlet_code, outlet_code) AS eff_code,
                   checkin_at, checkin_lat, checkin_lon
            FROM app_visits
            WHERE bdm_code = ? AND id != ?
              AND checkin_lat IS NOT NULL AND checkin_lon IS NOT NULL
            ORDER BY checkin_at ASC
            """,
            (v["bdm_code"], visit_id),
        ).fetchall()

        this_lat, this_lon = float(v["checkin_lat"]), float(v["checkin_lon"])
        this_dt = _parse_utc(v["checkin_at"])

        # Filter to same IST day
        same_day = [r for r in other_rows if _to_ist(r["checkin_at"]).strftime("%Y-%m-%d") == day_str_ist]
        # Check immediate predecessor/successor for impossible travel
        all_day = sorted(
            same_day
            + [
                {
                    "id": visit_id,
                    "eff_code": effective_code,
                    "checkin_at": v["checkin_at"],
                    "checkin_lat": this_lat,
                    "checkin_lon": this_lon,
                }
            ],
            key=lambda x: (x["checkin_at"], x["id"]),
        )
        idx = next(i for i, x in enumerate(all_day) if x["id"] == visit_id)
        for adj_idx in (idx - 1, idx + 1):
            if 0 <= adj_idx < len(all_day):
                other = all_day[adj_idx]
                if other["eff_code"] == effective_code:
                    continue
                d_m = haversine_m(this_lat, this_lon, float(other["checkin_lat"]), float(other["checkin_lon"]))
                dt_s = abs((this_dt - _parse_utc(other["checkin_at"])).total_seconds())
                speed_kmh = (d_m / 1000.0) / (dt_s / 3600.0) if dt_s > 0 else (9999.0 if d_m > 0 else 0.0)
                quick_jump = dt_s < config.impossible_jump_minutes * 60 and d_m > config.impossible_jump_meters
                if speed_kmh > config.max_travel_speed_kmh or quick_jump:
                    add_flag(
                        "impossible_travel",
                        "high",
                        f"Moved {round(d_m)} m from {other['eff_code']} in {int(round(dt_s / 60))} min ({round(speed_kmh)} km/h).",
                        {
                            "other_visit_id": other["id"],
                            "other_outlet": other["eff_code"],
                            "distance_m": round(d_m, 1),
                            "elapsed_s": int(dt_s),
                            "speed_kmh": round(speed_kmh, 1),
                        },
                    )
                    break

        # Repeated exact coordinates (5 decimals) at two outlets > 200 m apart
        r_lat, r_lon = round(this_lat, 5), round(this_lon, 5)
        for r in other_rows:
            if r["eff_code"] == effective_code:
                continue
            if round(float(r["checkin_lat"]), 5) == r_lat and round(float(r["checkin_lon"]), 5) == r_lon:
                o2 = conn.execute(
                    "SELECT latitude, longitude, has_gps FROM outlets WHERE outlet_code = ?",
                    (r["eff_code"],),
                ).fetchone()
                if outlet_has_gps and o2 and o2["has_gps"]:
                    outlet_sep = haversine_m(
                        float(outlet["latitude"]),
                        float(outlet["longitude"]),
                        float(o2["latitude"]),
                        float(o2["longitude"]),
                    )
                    if outlet_sep > config.repeated_coords_min_distance_m:
                        add_flag(
                            "repeated_coordinates",
                            "high",
                            f"Exact same GPS ({r_lat}, {r_lon}) reported at {r['eff_code']} ({round(outlet_sep)} m away).",
                            {
                                "other_visit_id": r["id"],
                                "other_outlet": r["eff_code"],
                                "outlet_separation_m": round(outlet_sep, 1),
                            },
                        )
                        break

    # 4. Transparent trust_score (0-100 summary of flags)
    deductions = {"high": 30, "warn": 15, "info": 0}
    score = 100 - sum(deductions.get(f["severity"], 0) for f in flags)
    score = max(0, min(100, score))

    # 5. Human headline
    loc_label = {
        "verified": "Location verified",
        "verified_ambiguous": "Location near neighbour (unconfirmed)",
        "unverified_far": f"Location far ({round(eff_dist_m or 0)} m)",
        "unverified_no_gps_on_file": "No GPS on file for outlet",
        "unverified_no_signal": "No GPS signal",
    }[location_status]

    if conversation_status == "conversation":
        mins = max(1, int(round(int(dur or 0) / 60)))
        headline = f"{loc_label}, real conversation ({mins} min)"
    elif conversation_status == "too_short":
        mins = max(1, int(round(int(dur or 0) / 60)))
        headline = f"{loc_label}, short visit ({mins} min)"
    elif conversation_status == "attempt":
        headline = f"{loc_label}, failed attempt ({outcome})"
    else:
        headline = f"{loc_label}, visit open"

    return {
        "visit_id": visit_id,
        "planned_outlet_code": planned_code,
        "effective_outlet_code": effective_code,
        "reattributed": reattributed,
        "location_status": location_status,
        "conversation_status": conversation_status,
        "trust_score": score,
        "headline": headline,
        "flags": flags,
        "computed_at": _iso_utc(ref_now),
    }


def persist_visit_trust(conn: sqlite3.Connection, result: dict[str, Any]) -> None:
    """Idempotently persist visit_trust and visit_flags, preserving any existing bdm_reason."""
    existing_reasons = {
        r["code"]: (r["bdm_reason"], r["reason_added_at"])
        for r in conn.execute(
            "SELECT code, bdm_reason, reason_added_at FROM visit_flags WHERE visit_id = ?",
            (result["visit_id"],),
        ).fetchall()
    }

    conn.execute(
        """
        INSERT INTO visit_trust (
            visit_id, effective_outlet_code, location_status,
            conversation_status, trust_score, headline, computed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(visit_id) DO UPDATE SET
            effective_outlet_code = excluded.effective_outlet_code,
            location_status = excluded.location_status,
            conversation_status = excluded.conversation_status,
            trust_score = excluded.trust_score,
            headline = excluded.headline,
            computed_at = excluded.computed_at
        """,
        (
            result["visit_id"],
            result["effective_outlet_code"],
            result["location_status"],
            result["conversation_status"],
            result["trust_score"],
            result["headline"],
            result["computed_at"],
        ),
    )

    conn.execute("DELETE FROM visit_flags WHERE visit_id = ?", (result["visit_id"],))
    for f in result["flags"]:
        bdm_reason, reason_at = existing_reasons.get(f["code"], (None, None))
        f["bdm_reason"] = bdm_reason
        f["reason_added_at"] = reason_at
        conn.execute(
            """
            INSERT INTO visit_flags (
                visit_id, code, severity, message, evidence_json, bdm_reason, reason_added_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                result["visit_id"],
                f["code"],
                f["severity"],
                f["message"],
                json.dumps(f["evidence"], sort_keys=True),
                bdm_reason,
                reason_at,
            ),
        )
    conn.commit()


def recompute_all_trust(
    conn: sqlite3.Connection,
    now_utc: datetime | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
    radius_m: float | None = None,
) -> int:
    """Recompute and persist trust verdicts for all rows in app_visits."""
    ids = [r[0] for r in conn.execute("SELECT id FROM app_visits ORDER BY checkin_at, id").fetchall()]
    for vid in ids:
        res = evaluate_visit_trust(conn, vid, now_utc=now_utc, config=config, radius_m=radius_m)
        persist_visit_trust(conn, res)
    return len(ids)


# --- Manager Read-Only Analytics ---


def manager_trust_summary(
    conn: sqlite3.Connection,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Per-BDM trust summary and demo-data indicator for manager view."""
    conn.row_factory = sqlite3.Row
    where = []
    params: list[Any] = []
    if start_date:
        where.append("substr(v.checkin_at, 1, 10) >= ?")
        params.append(start_date)
    if end_date:
        where.append("substr(v.checkin_at, 1, 10) <= ?")
        params.append(end_date)
    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    demo_count = conn.execute(
        f"SELECT COUNT(*) FROM app_visits v {where_sql}" + (" AND " if where else " WHERE ") + "v.source = 'demo_seed'",
        params,
    ).fetchone()[0]

    bdms = conn.execute("SELECT bdm_code, name, territory FROM bdms ORDER BY bdm_code").fetchall()
    rows_out = []
    for b in bdms:
        b_params = [b["bdm_code"]] + params
        b_where = "WHERE v.bdm_code = ?" + ((" AND " + " AND ".join(where)) if where else "")
        visits = conn.execute(
            f"""
            SELECT v.id, v.is_attempt, t.location_status, t.conversation_status
            FROM app_visits v
            LEFT JOIN visit_trust t ON t.visit_id = v.id
            {b_where}
            """,
            b_params,
        ).fetchall()
        n = len(visits)
        verified = sum(1 for r in visits if r["location_status"] == "verified")
        convs = sum(1 for r in visits if r["conversation_status"] == "conversation")
        attempts = sum(1 for r in visits if int(r["is_attempt"] or 0) == 1)

        flag_counts = {"high": 0, "warn": 0, "info": 0}
        if n > 0:
            f_rows = conn.execute(
                f"""
                SELECT f.severity, COUNT(*) AS cnt
                FROM visit_flags f
                JOIN app_visits v ON v.id = f.visit_id
                {b_where}
                GROUP BY f.severity
                """,
                b_params,
            ).fetchall()
            for fr in f_rows:
                if fr["severity"] in flag_counts:
                    flag_counts[fr["severity"]] = int(fr["cnt"])

        rows_out.append(
            {
                "bdm_code": b["bdm_code"],
                "name": b["name"],
                "territory": b["territory"],
                "visits": n,
                "verified_count": verified,
                "verified_pct": round((verified / n) * 100.0, 1) if n else None,
                "conversation_count": convs,
                "conversation_pct": round((convs / n) * 100.0, 1) if n else None,
                "attempts": attempts,
                "flags": flag_counts,
            }
        )

    return {
        "has_demo_data": demo_count > 0,
        "demo_visit_count": int(demo_count),
        "bdms": rows_out,
    }


_TIME_ALLOC_STATIC_CACHE: dict[tuple[Any, ...], dict[str, Any]] = {}


def manager_time_allocation(
    conn: sqlite3.Connection,
    config: BeatConfig = DEFAULT_CONFIG,
) -> dict[str, Any]:
    """Compare tier A/B/C/D visit share across old log (May-Jul), new app_visits, and planner."""
    conn.row_factory = sqlite3.Row
    outlet_tiers: dict[str, str] = {}
    outlet_vals: dict[str, int] = {}
    for r in conn.execute(
        "SELECT outlet_code, total_6m_value, value_rank_pct, billing_state FROM outlet_metrics"
    ).fetchall():
        outlet_tiers[r["outlet_code"]] = assign_tier(
            int(r["total_6m_value"] or 0),
            float(r["value_rank_pct"] or 0.0),
            r["billing_state"],
            config,
        )
        outlet_vals[r["outlet_code"]] = int(r["total_6m_value"] or 0)

    def _tier_dist(codes: list[str]) -> dict[str, Any]:
        n = len(codes)
        counts = {"A": 0, "B": 0, "C": 0, "D": 0}
        for c in codes:
            t = outlet_tiers.get(c, "D")
            counts[t] += 1
        enough = n >= config.min_sample_for_pct
        pcts = {k: (round((v / n) * 100.0, 1) if enough and n > 0 else None) for k, v in counts.items()}
        return {"n": n, "enough_data": enough, "counts": counts, "pcts": pcts}

    def _corr(visit_codes: list[str]) -> float | None:
        if len(visit_codes) < config.min_sample_for_pct:
            return None
        v_map = {oc: 0 for oc in outlet_vals}
        for c in visit_codes:
            if c in v_map:
                v_map[c] += 1
        xs = [v_map[oc] for oc in outlet_vals]
        ys = [outlet_vals[oc] for oc in outlet_vals]
        mx = sum(xs) / len(xs)
        my = sum(ys) / len(ys)
        num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        den_x = sum((x - mx) ** 2 for x in xs) ** 0.5
        den_y = sum((y - my) ** 2 for y in ys) ** 0.5
        return round(num / (den_x * den_y), 4) if den_x > 0 and den_y > 0 else None

    hist_visits_cnt = conn.execute("SELECT COUNT(*) FROM visits").fetchone()[0]
    db_file = conn.execute("PRAGMA database_list").fetchone()[2] or ""
    cache_key = (
        db_file,
        config.as_of_date,
        config.default_beat_size,
        config.tier_a_min_pct,
        config.tier_b_min_pct,
        config.reactivation_slots,
        len(outlet_tiers),
        int(hist_visits_cnt),
    )
    cached = _TIME_ALLOC_STATIC_CACHE.get(cache_key) if db_file else None
    if cached is None:
        old_monthly = {}
        for m in ("2026-05", "2026-06", "2026-07"):
            codes = [
                r[0]
                for r in conn.execute(
                    "SELECT outlet_code FROM visits WHERE substr(visit_date, 1, 7) = ?", (m,)
                ).fetchall()
            ]
            old_monthly[m] = _tier_dist(codes)

        planner_codes: list[str] = []
        for r in conn.execute("SELECT bdm_code FROM bdms ORDER BY bdm_code").fetchall():
            stops = plan_beat(conn, r[0], date=config.as_of_date, size=config.default_beat_size, config=config)
            planner_codes.extend(s["outlet_code"] for s in stops)
        planner_dist = _tier_dist(planner_codes)
        old_all = [r[0] for r in conn.execute("SELECT outlet_code FROM visits").fetchall()]
        cached = {
            "old_log_monthly": old_monthly,
            "planner_mix": planner_dist,
            "old_corr": _corr(old_all),
        }
        if db_file:
            _TIME_ALLOC_STATIC_CACHE[cache_key] = cached

    app_codes = [
        r[0] for r in conn.execute("SELECT COALESCE(confirmed_outlet_code, outlet_code) FROM app_visits").fetchall()
    ]
    app_dist = _tier_dist(app_codes)

    return {
        "min_sample": config.min_sample_for_pct,
        "old_log_monthly": cached["old_log_monthly"],
        "app_visits": app_dist,
        "planner_mix": cached["planner_mix"],
        "correlations": {
            "old_log": cached["old_corr"],
            "app_visits": _corr(app_codes),
        },
    }


def manager_neighbour_clusters(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Return physical neighbour clusters (<=50m) with app visit and confirmation counts."""
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT n.outlet_code, n.neighbour_code, n.distance_m, n.reason,
               o1.outlet_name AS name_1, o1.town AS town_1,
               o2.outlet_name AS name_2
        FROM outlet_neighbours n
        JOIN outlets o1 ON o1.outlet_code = n.outlet_code
        JOIN outlets o2 ON o2.outlet_code = n.neighbour_code
        WHERE n.distance_m IS NOT NULL AND n.distance_m <= 50.0
        ORDER BY o1.town, n.outlet_code, n.neighbour_code
        """
    ).fetchall()

    clusters = []
    for r in rows:
        stats = []
        for code, name in ((r["outlet_code"], r["name_1"]), (r["neighbour_code"], r["name_2"])):
            cnt_total = conn.execute(
                "SELECT COUNT(*) FROM app_visits WHERE COALESCE(confirmed_outlet_code, outlet_code) = ?",
                (code,),
            ).fetchone()[0]
            cnt_conf = conn.execute(
                "SELECT COUNT(*) FROM app_visits WHERE COALESCE(confirmed_outlet_code, outlet_code) = ? AND neighbour_confirmed = 1",
                (code,),
            ).fetchone()[0]
            stats.append(
                {
                    "outlet_code": code,
                    "name": name,
                    "visits": int(cnt_total),
                    "explicitly_confirmed": int(cnt_conf),
                }
            )
        clusters.append(
            {
                "town": r["town_1"],
                "distance_m": r["distance_m"],
                "reason": r["reason"],
                "outlets": stats,
            }
        )
    return clusters


def manager_master_data_fixes(conn: sqlite3.Connection) -> dict[str, Any]:
    """Return actionable master-data gaps: visited no-GPS outlets, exact duplicates, status conflicts."""
    conn.row_factory = sqlite3.Row
    no_gps = conn.execute(
        """
        SELECT o.outlet_code, o.outlet_name, o.town,
               (SELECT COUNT(*) FROM visits hv WHERE hv.outlet_code = o.outlet_code) AS hist_visits,
               (SELECT COUNT(*) FROM app_visits av WHERE av.outlet_code = o.outlet_code) AS app_visits
        FROM outlets o
        WHERE o.has_gps = 0
          AND (
              EXISTS (SELECT 1 FROM visits hv WHERE hv.outlet_code = o.outlet_code)
              OR EXISTS (SELECT 1 FROM app_visits av WHERE av.outlet_code = o.outlet_code)
          )
        ORDER BY (hist_visits + app_visits) DESC, o.outlet_code
        """
    ).fetchall()

    dupes = conn.execute(
        """
        SELECT n.outlet_code, n.neighbour_code, o1.outlet_name AS name_1, o2.outlet_name AS name_2, o1.town
        FROM outlet_neighbours n
        JOIN outlets o1 ON o1.outlet_code = n.outlet_code
        JOIN outlets o2 ON o2.outlet_code = n.neighbour_code
        WHERE n.reason = 'exact_coords'
        ORDER BY o1.town, n.outlet_code
        """
    ).fetchall()

    conflicts = conn.execute(
        """
        SELECT o.outlet_code, o.outlet_name, o.town, o.recorded_status, m.billing_state
        FROM outlets o
        JOIN outlet_metrics m ON m.outlet_code = o.outlet_code
        WHERE (o.recorded_status IN ('Inactive', 'Dormant', 'Hold') AND m.billing_state = 'Active')
           OR (o.recorded_status = 'Active' AND m.billing_state = 'Never billed')
        ORDER BY o.outlet_code
        """
    ).fetchall()

    return {
        "visited_no_gps": [dict(r) for r in no_gps],
        "identical_coord_duplicates": [dict(r) for r in dupes],
        "status_billing_contradictions": [dict(r) for r in conflicts],
    }
