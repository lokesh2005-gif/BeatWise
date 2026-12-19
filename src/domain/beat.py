"""Deterministic daily beat planner with nearest-neighbour routing and neighbour handling."""

from __future__ import annotations

import sqlite3
from typing import Any

from src.cleaning import haversine_m
from src.domain.config import BeatConfig, DEFAULT_CONFIG
from src.domain.priority import PriorityResult, score_territory


def _get_bdm_territory(conn: sqlite3.Connection, bdm_code: str) -> str:
    row = conn.execute(
        "SELECT territory FROM bdms WHERE bdm_code = ?",
        (bdm_code,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown bdm_code: {bdm_code!r}")
    return str(row[0])


def _get_outlet_details(conn: sqlite3.Connection, codes: list[str]) -> dict[str, dict[str, Any]]:
    if not codes:
        return {}
    conn.row_factory = sqlite3.Row
    placeholders = ",".join("?" for _ in codes)
    rows = conn.execute(
        f"""
        SELECT outlet_code, outlet_name, outlet_type, town, latitude, longitude,
               has_gps, phone_valid, is_blank_name
        FROM outlets
        WHERE outlet_code IN ({placeholders})
        """,
        codes,
    ).fetchall()
    return {r["outlet_code"]: dict(r) for r in rows}


def _get_neighbours_map(conn: sqlite3.Connection, codes: list[str]) -> dict[str, list[dict[str, Any]]]:
    if not codes:
        return {}
    conn.row_factory = sqlite3.Row
    placeholders = ",".join("?" for _ in codes)
    rows = conn.execute(
        f"""
        SELECT n.outlet_code, n.neighbour_code, n.distance_m, n.reason,
               o1.outlet_name AS name_1, o2.outlet_name AS name_2
        FROM outlet_neighbours n
        JOIN outlets o1 ON o1.outlet_code = n.outlet_code
        JOIN outlets o2 ON o2.outlet_code = n.neighbour_code
        WHERE n.outlet_code IN ({placeholders}) OR n.neighbour_code IN ({placeholders})
        ORDER BY COALESCE(n.distance_m, 999999), n.outlet_code, n.neighbour_code
        """,
        codes + codes,
    ).fetchall()

    nmap: dict[str, list[dict[str, Any]]] = {c: [] for c in codes}
    for r in rows:
        c1, c2 = r["outlet_code"], r["neighbour_code"]
        if c1 in nmap:
            nmap[c1].append(
                {
                    "neighbour_code": c2,
                    "neighbour_name": r["name_2"],
                    "distance_m": r["distance_m"],
                    "reason": r["reason"],
                }
            )
        if c2 in nmap:
            nmap[c2].append(
                {
                    "neighbour_code": c1,
                    "neighbour_name": r["name_1"],
                    "distance_m": r["distance_m"],
                    "reason": r["reason"],
                }
            )
    return nmap


def _build_data_warnings(info: dict[str, Any]) -> list[str]:
    warnings: list[str] = []
    if not info["has_gps"]:
        warnings.append("no_gps")
    if not info["phone_valid"]:
        warnings.append("missing_or_invalid_phone")
    if info["is_blank_name"]:
        warnings.append("missing_name_fallback")
    return warnings


def _format_neighbour_warning(entries: list[dict[str, Any]]) -> str | None:
    if not entries:
        return None
    parts = []
    seen = set()
    for e in entries:
        nc = e["neighbour_code"]
        if nc in seen:
            continue
        seen.add(nc)
        dist_str = f"{e['distance_m']:.0f}m" if e["distance_m"] is not None else "same name/town"
        parts.append(f"{e['neighbour_name']} ({nc}, {dist_str}, {e['reason']})")
    return "Nearby/duplicate outlet(s): " + "; ".join(parts) + " — confirm storefront on arrival."


def _route_stops(
    selected: list[PriorityResult],
    details: dict[str, dict[str, Any]],
    nmap: dict[str, list[dict[str, Any]]],
    start_lat: float | None,
    start_lon: float | None,
) -> list[tuple[PriorityResult, float | None, str]]:
    """Order selected stops using nearest-neighbour GPS routing, keeping neighbours adjacent."""
    routable = [s for s in selected if details[s.outlet_code]["has_gps"] == 1]
    no_gps = [s for s in selected if details[s.outlet_code]["has_gps"] == 0]

    ordered: list[tuple[PriorityResult, float | None, str]] = []
    remaining = {s.outlet_code: s for s in routable}

    if routable:
        if start_lat is not None and start_lon is not None:
            curr_lat, curr_lon = start_lat, start_lon
            first_is_from_start = True
        else:
            # Start at highest-priority routable stop
            first = routable[0]
            del remaining[first.outlet_code]
            ordered.append((first, None, "gps"))
            curr_lat = float(details[first.outlet_code]["latitude"])
            curr_lon = float(details[first.outlet_code]["longitude"])
            first_is_from_start = False

        while remaining:
            # If the just-visited stop has a neighbour in `remaining`, visit it immediately next
            forced_next: PriorityResult | None = None
            if ordered:
                last_code = ordered[-1][0].outlet_code
                neighbour_codes = [e["neighbour_code"] for e in nmap.get(last_code, [])]
                for nc in sorted(neighbour_codes):
                    if nc in remaining:
                        forced_next = remaining[nc]
                        break

            if forced_next is not None:
                nxt = forced_next
            else:
                nxt = min(
                    remaining.values(),
                    key=lambda s: (
                        haversine_m(
                            curr_lat,
                            curr_lon,
                            float(details[s.outlet_code]["latitude"]),
                            float(details[s.outlet_code]["longitude"]),
                        ),
                        -s.score,
                        s.outlet_code,
                    ),
                )

            dist_km = round(
                haversine_m(
                    curr_lat,
                    curr_lon,
                    float(details[nxt.outlet_code]["latitude"]),
                    float(details[nxt.outlet_code]["longitude"]),
                )
                / 1000.0,
                2,
            )
            if not ordered and not first_is_from_start:
                dist_km = None
            del remaining[nxt.outlet_code]
            ordered.append((nxt, dist_km, "gps"))
            curr_lat = float(details[nxt.outlet_code]["latitude"])
            curr_lon = float(details[nxt.outlet_code]["longitude"])

    for s in sorted(no_gps, key=lambda x: (-x.score, x.outlet_code)):
        ordered.append((s, None, "unknown"))

    return ordered


def plan_beat(
    conn: sqlite3.Connection,
    bdm_code: str,
    date: str | None = None,
    size: int | None = None,
    start_lat: float | None = None,
    start_lon: float | None = None,
    explain: bool = False,
    config: BeatConfig = DEFAULT_CONFIG,
    exclude_outlet_codes: set[str] | None = None,
) -> list[dict[str, Any]] | dict[str, Any]:
    """Plan an ordered beat of `size` stops for `bdm_code` on `date`."""
    ref_date = date or config.as_of_date
    beat_size = config.default_beat_size if size is None else size
    territory = _get_bdm_territory(conn, bdm_code)
    scored = score_territory(conn, territory, as_of=ref_date, config=config)

    selected: list[PriorityResult] = []
    reactivation_used = 0
    exclusions: dict[str, str] = {}
    excluded_set = exclude_outlet_codes or set()

    for cand in scored:
        if cand.outlet_code in excluded_set:
            exclusions[cand.outlet_code] = "already_visited_today_in_app"
            continue
        if cand.recently_visited_effectively:
            exclusions[cand.outlet_code] = (
                f"visited_within_{config.recent_effective_cooldown_days}d_cooldown"
            )
            continue
        if len(selected) >= beat_size:
            exclusions[cand.outlet_code] = "below_top_n_cutoff"
            continue
        if cand.is_reactivation_candidate:
            if reactivation_used >= config.reactivation_slots:
                exclusions[cand.outlet_code] = "reactivation_slot_limit"
                continue
            reactivation_used += 1
        selected.append(cand)
        exclusions[cand.outlet_code] = "selected"

    sel_codes = [s.outlet_code for s in selected]
    details = _get_outlet_details(conn, sel_codes)
    nmap = _get_neighbours_map(conn, sel_codes)

    routed = _route_stops(selected, details, nmap, start_lat, start_lon)
    stops: list[dict[str, Any]] = []
    for idx, (prio, dist_km, route_conf) in enumerate(routed, start=1):
        info = details[prio.outlet_code]
        stops.append(
            {
                "rank": idx,
                "outlet_code": prio.outlet_code,
                "name": info["outlet_name"],
                "type": info["outlet_type"],
                "town": info["town"],
                "score": prio.score,
                "tier": prio.tier,
                "billing_state": prio.billing_state,
                "reasons": prio.reasons,
                "distance_from_previous_km": dist_km,
                "route_confidence": route_conf,
                "neighbour_warning": _format_neighbour_warning(nmap.get(prio.outlet_code, [])),
                "data_warnings": _build_data_warnings(info),
                "latitude": info["latitude"],
                "longitude": info["longitude"],
                "has_gps": bool(info["has_gps"]),
            }
        )

    if not explain:
        return stops

    top20 = scored[:20]
    top20_details = _get_outlet_details(conn, [c.outlet_code for c in top20])
    explain_cands = [
        {
            "outlet_code": c.outlet_code,
            "name": top20_details[c.outlet_code]["outlet_name"],
            "score": c.score,
            "tier": c.tier,
            "billing_state": c.billing_state,
            "selected": exclusions.get(c.outlet_code) == "selected",
            "exclusion_reason": exclusions.get(c.outlet_code, "below_top_n_cutoff"),
        }
        for c in top20
    ]
    return {"stops": stops, "candidates": explain_cands}
