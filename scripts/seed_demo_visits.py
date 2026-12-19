"""Deterministically seed ~120 demo app_visits across 4 BDMs for manager/UI demos."""

from __future__ import annotations

import json
import random
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.db import get_db_path, open_connection, run_migrations
from src.cleaning import haversine_m
from src.domain.checklists import load_checklist_templates
from src.domain.trust import evaluate_visit_trust, persist_visit_trust

SEED_BDMS = ["BDM001", "BDM002", "BDM003", "BDM008"]
SEED_DAYS = ["2026-07-28", "2026-07-29", "2026-07-30", "2026-07-31", "2026-08-01"]


def seed_demo_visits(conn: sqlite3.Connection, seed: int = 42) -> int:
    """Insert ~120 deterministic demo_seed visits covering every trust verdict & flag."""
    rng = random.Random(seed)
    run_migrations(conn)

    # Clear any prior demo_seed rows first for idempotency
    from scripts.clear_demo_visits import clear_demo_visits

    clear_demo_visits(conn)

    templates = load_checklist_templates()

    # Helper to insert one visit
    def insert_visit(
        vid: str,
        bdm_code: str,
        outlet_code: str,
        checkin_utc: datetime,
        lat: float | None,
        lon: float | None,
        acc: float | None,
        duration_sec: int | None,
        outcome: str | None,
        confirmed_code: str | None = None,
        neighbour_confirmed: int = 0,
        answer_checklist: bool = True,
        bdm_reason_pair: tuple[str, str] | None = None,
    ) -> None:
        out = conn.execute(
            "SELECT outlet_type, latitude, longitude, has_gps FROM outlets WHERE outlet_code = ?",
            (outlet_code,),
        ).fetchone()
        has_gps = bool(out["has_gps"])
        dist_m = None
        if lat is not None and lon is not None and has_gps:
            dist_m = round(haversine_m(lat, lon, float(out["latitude"]), float(out["longitude"])), 2)

        gps_status = (
            "not_provided"
            if lat is None or lon is None
            else "outlet_has_no_gps"
            if not has_gps
            else "low_accuracy"
            if (acc is not None and acc > 100)
            else "far"
            if (dist_m is not None and dist_m > 150)
            else "ok"
        )
        ci_iso = checkin_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
        comp_iso = (
            (checkin_utc + timedelta(seconds=duration_sec)).strftime("%Y-%m-%dT%H:%M:%SZ")
            if duration_sec is not None
            else None
        )
        is_attempt = 1 if outcome in ("shop_closed", "owner_unavailable") else 0
        units = rng.randint(2, 12) if outcome == "ordered" else None
        val = units * 115000 if units else None

        conn.execute(
            """
            INSERT INTO app_visits (
                id, bdm_code, outlet_code, checkin_at, checkin_lat, checkin_lon,
                checkin_accuracy_m, distance_to_outlet_m, outlet_has_gps, gps_status,
                neighbour_confirmed, confirmed_outlet_code, completed_at, duration_seconds,
                outcome, is_attempt, next_order_units, next_order_value, source, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'demo_seed', ?)
            """,
            (
                vid,
                bdm_code,
                outlet_code,
                ci_iso,
                lat,
                lon,
                acc,
                dist_m,
                int(has_gps),
                gps_status,
                neighbour_confirmed,
                confirmed_code or outlet_code,
                comp_iso,
                duration_sec,
                outcome,
                is_attempt,
                units,
                val,
                ci_iso,
            ),
        )
        if answer_checklist and comp_iso and not is_attempt:
            item_id = templates[out["outlet_type"]]["items"][0]["id"]
            conn.execute(
                "INSERT INTO app_checklist_responses (visit_id, item_id, response_json, answered_at) VALUES (?, ?, ?, ?)",
                (vid, item_id, json.dumps("Reviewed in store"), comp_iso),
            )

        res = evaluate_visit_trust(conn, vid, now_utc=datetime(2026, 8, 1, 14, 0, tzinfo=timezone.utc))
        persist_visit_trust(conn, res)
        if bdm_reason_pair:
            fcode, rtext = bdm_reason_pair
            conn.execute(
                "UPDATE visit_flags SET bdm_reason = ?, reason_added_at = ? WHERE visit_id = ? AND code = ?",
                (rtext, ci_iso, vid, fcode),
            )

    total = 0
    # 1. Seed 108 baseline realistic visits across 4 BDMs x 5 days (~5-6/day)
    for bdm_code in SEED_BDMS:
        terr = conn.execute("SELECT territory FROM bdms WHERE bdm_code = ?", (bdm_code,)).fetchone()[0]
        gps_outlets = [
            dict(r)
            for r in conn.execute(
                "SELECT outlet_code, latitude, longitude FROM outlets WHERE town = ? AND has_gps = 1 ORDER BY outlet_code",
                (terr,),
            ).fetchall()
        ]
        for d_idx, day in enumerate(SEED_DAYS):
            base_dt = datetime.fromisoformat(f"{day}T04:00:00+00:00")  # 09:30 IST
            chosen = rng.sample(gps_outlets, min(5, len(gps_outlets)))
            for s_idx, o in enumerate(chosen):
                total += 1
                vid = f"demo-{bdm_code}-{d_idx}-{s_idx}"
                ci = base_dt + timedelta(minutes=45 * s_idx)
                lat = float(o["latitude"]) + rng.uniform(-0.0003, 0.0003)
                lon = float(o["longitude"]) + rng.uniform(-0.0003, 0.0003)
                outcome = rng.choice(["ordered", "will_order_later", "collected_payment", "no_action"])
                dur = rng.randint(300, 1200)
                insert_visit(vid, bdm_code, o["outlet_code"], ci, lat, lon, 14.0, dur, outcome)

    # 2. Deliberate edge cases (12 visits -> 120 total)
    # (a) Madurai neighbour cluster: OA0099 unconfirmed (verified_ambiguous) & confirmed (verified)
    oa99 = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code = 'OA0099'").fetchone()
    insert_visit(
        "demo-edge-nb-unconf",
        "BDM002",
        "OA0099",
        datetime(2026, 8, 1, 5, 0, tzinfo=timezone.utc),
        float(oa99["latitude"]),
        float(oa99["longitude"]),
        10.0,
        420,
        "ordered",
        neighbour_confirmed=0,
    )
    insert_visit(
        "demo-edge-nb-conf",
        "BDM002",
        "OA0099",
        datetime(2026, 8, 1, 6, 0, tzinfo=timezone.utc),
        float(oa99["latitude"]),
        float(oa99["longitude"]),
        10.0,
        480,
        "ordered",
        confirmed_code="OA0818",
        neighbour_confirmed=1,
    )

    # (b) Far check-in with BDM reason
    oa215 = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code = 'OA0215'").fetchone()
    insert_visit(
        "demo-edge-far",
        "BDM002",
        "OA0215",
        datetime(2026, 8, 1, 7, 0, tzinfo=timezone.utc),
        float(oa215["latitude"]) + 0.006,
        float(oa215["longitude"]),
        15.0,
        360,
        "will_order_later",
        bdm_reason_pair=("location_far", "GPS drifted inside basement showroom"),
    )

    # (c) No-GPS-on-file outlet
    no_gps = conn.execute("SELECT outlet_code FROM outlets WHERE town = 'Chennai' AND has_gps = 0 LIMIT 1").fetchone()[
        "outlet_code"
    ]
    insert_visit(
        "demo-edge-nogps",
        "BDM001",
        no_gps,
        datetime(2026, 8, 1, 5, 30, tzinfo=timezone.utc),
        13.08,
        80.27,
        15.0,
        300,
        "collected_payment",
    )

    # (d) 3 shop-closed attempts at same outlet (triggers attempt_pattern)
    oa151 = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code = 'OA0151'").fetchone()
    for k in range(3):
        insert_visit(
            f"demo-edge-attempt-{k}",
            "BDM002",
            "OA0151",
            datetime(2026, 7, 29 + k, 5, 0, tzinfo=timezone.utc),
            float(oa151["latitude"]),
            float(oa151["longitude"]),
            15.0,
            120,
            "shop_closed",
            answer_checklist=False,
        )

    # (e) Impossible travel pair for BDM003 (2 outlets >5 km apart within 2 mins)
    k_outlets = conn.execute(
        "SELECT outlet_code, latitude, longitude FROM outlets WHERE town = 'Karur' AND has_gps = 1 LIMIT 2"
    ).fetchall()
    insert_visit(
        "demo-edge-travel-1",
        "BDM003",
        k_outlets[0]["outlet_code"],
        datetime(2026, 8, 1, 8, 0, tzinfo=timezone.utc),
        float(k_outlets[0]["latitude"]),
        float(k_outlets[0]["longitude"]),
        12.0,
        300,
        "no_action",
    )
    insert_visit(
        "demo-edge-travel-2",
        "BDM003",
        k_outlets[1]["outlet_code"],
        datetime(2026, 8, 1, 8, 2, tzinfo=timezone.utc),
        float(k_outlets[1]["latitude"]) + 0.05,
        float(k_outlets[1]["longitude"]),
        12.0,
        300,
        "no_action",
    )

    # (f) Too-short conversation (<60s with order)
    insert_visit(
        "demo-edge-short",
        "BDM008",
        conn.execute("SELECT outlet_code FROM outlets WHERE town = 'Coimbatore' AND has_gps = 1 LIMIT 1").fetchone()[0],
        datetime(2026, 8, 1, 5, 0, tzinfo=timezone.utc),
        11.0168,
        76.9558,
        15.0,
        35,
        "ordered",
    )

    # (g) Repeated coordinates at 2 distant outlets
    c_outlets = conn.execute(
        "SELECT outlet_code, latitude, longitude FROM outlets WHERE town = 'Chennai' AND has_gps = 1 LIMIT 2"
    ).fetchall()
    insert_visit(
        "demo-edge-rep-1",
        "BDM001",
        c_outlets[0]["outlet_code"],
        datetime(2026, 7, 27, 5, 0, tzinfo=timezone.utc),
        13.08271,
        80.27071,
        15.0,
        300,
        "no_action",
    )
    insert_visit(
        "demo-edge-rep-2",
        "BDM001",
        c_outlets[1]["outlet_code"],
        datetime(2026, 7, 27, 6, 0, tzinfo=timezone.utc),
        13.08271,
        80.27071,
        15.0,
        300,
        "no_action",
    )

    # (h) Odd-hour check-in (07:15 IST = 01:45 UTC)
    insert_visit(
        "demo-edge-odd",
        "BDM003",
        k_outlets[0]["outlet_code"],
        datetime(2026, 8, 1, 1, 45, tzinfo=timezone.utc),
        float(k_outlets[0]["latitude"]),
        float(k_outlets[0]["longitude"]),
        15.0,
        300,
        "no_action",
    )

    # (i) Open visit left > 4 hours
    insert_visit(
        "demo-edge-open",
        "BDM008",
        conn.execute("SELECT outlet_code FROM outlets WHERE town = 'Coimbatore' AND has_gps = 1 LIMIT 1").fetchone()[0],
        datetime(2026, 8, 1, 4, 0, tzinfo=timezone.utc),
        11.0168,
        76.9558,
        15.0,
        None,
        None,
        answer_checklist=False,
    )

    # Recompute all so cross-visit flags (attempt_pattern, impossible_travel, repeated_coordinates) reflect full set
    from src.domain.trust import recompute_all_trust

    n_total = recompute_all_trust(conn, now_utc=datetime(2026, 8, 1, 14, 0, tzinfo=timezone.utc))
    conn.commit()
    return n_total


def main() -> None:
    conn = open_connection(get_db_path())
    try:
        n = seed_demo_visits(conn)
    finally:
        conn.close()
    print(f"Seeded {n} demo visits (source='demo_seed') with computed trust verdicts.")


if __name__ == "__main__":
    main()
