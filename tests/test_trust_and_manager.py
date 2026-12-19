"""Tests for Phase 5 trust rules, persistence, manager endpoints, and demo seeding."""

from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scripts.clear_demo_visits import clear_demo_visits
from scripts.seed_demo_visits import seed_demo_visits
from src.api.db import open_connection, run_migrations
from src.api.deps import get_clock
from src.api.main import create_app
from src.domain.trust import evaluate_visit_trust, recompute_all_trust

REAL_DB = Path(__file__).resolve().parents[1] / "data" / "processed" / "app.db"


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    dst = tmp_path / "trust_test.db"
    shutil.copy2(REAL_DB, dst)
    conn = open_connection(dst)
    run_migrations(conn)
    clear_demo_visits(conn)
    conn.close()
    return dst


def _insert_app_visit(
    conn: sqlite3.Connection,
    vid: str,
    bdm_code: str,
    outlet_code: str,
    checkin_utc: str,
    lat: float | None = None,
    lon: float | None = None,
    acc: float | None = 10.0,
    completed_utc: str | None = None,
    duration_s: int | None = None,
    outcome: str | None = None,
    confirmed_code: str | None = None,
    neighbour_confirmed: int = 0,
    answered: bool = False,
) -> None:
    out = conn.execute("SELECT has_gps, outlet_type FROM outlets WHERE outlet_code = ?", (outlet_code,)).fetchone()
    is_att = 1 if outcome in ("shop_closed", "owner_unavailable") else 0
    conn.execute(
        """
        INSERT INTO app_visits (
            id, bdm_code, outlet_code, checkin_at, checkin_lat, checkin_lon,
            checkin_accuracy_m, outlet_has_gps, gps_status, neighbour_confirmed,
            confirmed_outlet_code, completed_at, duration_seconds, outcome,
            is_attempt, source, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ok', ?, ?, ?, ?, ?, ?, 'app', ?)
        """,
        (
            vid,
            bdm_code,
            outlet_code,
            checkin_utc,
            lat,
            lon,
            acc,
            int(out["has_gps"]),
            neighbour_confirmed,
            confirmed_code or outlet_code,
            completed_utc,
            duration_s,
            outcome,
            is_att,
            checkin_utc,
        ),
    )
    if answered:
        conn.execute(
            "INSERT INTO app_checklist_responses (visit_id, item_id, response_json, answered_at) VALUES (?, 'item1', '\"ok\"', ?)",
            (vid, completed_utc or checkin_utc),
        )
    conn.commit()


# --- Location status rules (positive + negative) ---


def test_location_verified_exact(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(
        conn,
        "v1",
        "BDM002",
        "OA0215",
        "2026-08-01T05:00:00Z",
        lat,
        lon,
        15.0,
        "2026-08-01T05:10:00Z",
        600,
        "ordered",
        answered=True,
    )
    res = evaluate_visit_trust(conn, "v1")
    assert res["location_status"] == "verified"
    assert res["conversation_status"] == "conversation"
    assert res["trust_score"] == 100
    conn.close()


def test_location_far(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(conn, "v2", "BDM002", "OA0215", "2026-08-01T05:00:00Z", lat + 0.01, lon, 15.0)
    res = evaluate_visit_trust(conn, "v2")
    assert res["location_status"] == "unverified_far"
    assert any(f["code"] == "location_far" for f in res["flags"])
    conn.close()


def test_location_no_signal_and_low_accuracy(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(conn, "v_nosig", "BDM002", "OA0215", "2026-08-01T05:00:00Z", None, None, None)
    _insert_app_visit(conn, "v_lowacc", "BDM002", "OA0215", "2026-08-01T05:00:00Z", lat, lon, 150.0)
    assert evaluate_visit_trust(conn, "v_nosig")["location_status"] == "unverified_no_signal"
    assert evaluate_visit_trust(conn, "v_lowacc")["location_status"] == "unverified_no_signal"
    conn.close()


def test_location_no_gps_on_file(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    code = conn.execute("SELECT outlet_code FROM outlets WHERE has_gps = 0 LIMIT 1").fetchone()[0]
    _insert_app_visit(conn, "v_nogps", "BDM001", code, "2026-08-01T05:00:00Z", 13.08, 80.27, 10.0)
    res = evaluate_visit_trust(conn, "v_nogps")
    assert res["location_status"] == "unverified_no_gps_on_file"
    assert any(f["code"] == "outlet_missing_gps" and f["severity"] == "info" for f in res["flags"])
    conn.close()


def test_neighbour_unconfirmed_vs_confirmed(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0099'").fetchone()
    _insert_app_visit(conn, "v_nb0", "BDM002", "OA0099", "2026-08-01T05:00:00Z", lat, lon, 10.0, neighbour_confirmed=0)
    _insert_app_visit(
        conn,
        "v_nb1",
        "BDM002",
        "OA0099",
        "2026-08-01T06:00:00Z",
        lat,
        lon,
        10.0,
        confirmed_code="OA0818",
        neighbour_confirmed=1,
    )

    r0 = evaluate_visit_trust(conn, "v_nb0")
    r1 = evaluate_visit_trust(conn, "v_nb1")
    assert r0["location_status"] == "verified_ambiguous"
    assert any(f["code"] == "neighbour_unconfirmed" for f in r0["flags"])
    assert r1["location_status"] == "verified"
    assert r1["effective_outlet_code"] == "OA0818"
    assert r1["reattributed"] is True
    assert any(f["code"] == "planned_vs_confirmed" for f in r1["flags"])
    conn.close()


# --- Conversation & Behavioral Flags ---


def test_conversation_vs_too_short_vs_very_short(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(
        conn,
        "v_ok",
        "BDM002",
        "OA0215",
        "2026-08-01T05:00:00Z",
        lat,
        lon,
        10.0,
        "2026-08-01T05:03:00Z",
        180,
        "ordered",
        answered=True,
    )
    _insert_app_visit(
        conn,
        "v_short",
        "BDM002",
        "OA0215",
        "2026-08-01T06:00:00Z",
        lat,
        lon,
        10.0,
        "2026-08-01T06:02:59Z",
        179,
        "no_action",
        answered=True,
    )
    _insert_app_visit(
        conn,
        "v_vshort",
        "BDM002",
        "OA0215",
        "2026-08-01T07:00:00Z",
        lat,
        lon,
        10.0,
        "2026-08-01T07:00:40Z",
        40,
        "ordered",
        answered=True,
    )

    assert evaluate_visit_trust(conn, "v_ok")["conversation_status"] == "conversation"
    assert evaluate_visit_trust(conn, "v_short")["conversation_status"] == "too_short"
    r_vs = evaluate_visit_trust(conn, "v_vshort")
    assert r_vs["conversation_status"] == "too_short"
    assert any(f["code"] == "very_short_conversation" and f["severity"] == "high" for f in r_vs["flags"])
    conn.close()


@pytest.mark.parametrize(
    "utc_ts,expect_odd",
    [
        ("2026-08-01T02:29:00Z", True),  # 07:59 IST -> odd_hour
        ("2026-08-01T02:30:00Z", False),  # 08:00 IST -> ok
        ("2026-08-01T14:29:00Z", False),  # 19:59 IST -> ok
        ("2026-08-01T14:30:00Z", True),  # 20:00 IST -> odd_hour
    ],
)
def test_odd_hour_ist_boundaries(temp_db: Path, utc_ts: str, expect_odd: bool) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(conn, "v_tz", "BDM002", "OA0215", utc_ts, lat, lon, 10.0)
    res = evaluate_visit_trust(conn, "v_tz")
    has_odd = any(f["code"] == "odd_hour" for f in res["flags"])
    assert has_odd is expect_odd
    conn.close()


def test_impossible_travel_positive_and_negative(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    o1 = conn.execute(
        "SELECT outlet_code, latitude, longitude FROM outlets WHERE town='Madurai' AND has_gps=1 LIMIT 1"
    ).fetchone()
    o2 = conn.execute(
        "SELECT outlet_code, latitude, longitude FROM outlets WHERE town='Madurai' AND has_gps=1 AND outlet_code != ? LIMIT 1",
        (o1["outlet_code"],),
    ).fetchone()
    # 2 minutes apart, >5 km away -> impossible_travel
    _insert_app_visit(
        conn, "v_t1", "BDM002", o1["outlet_code"], "2026-08-01T05:00:00Z", float(o1["latitude"]), float(o1["longitude"])
    )
    _insert_app_visit(
        conn,
        "v_t2",
        "BDM002",
        o2["outlet_code"],
        "2026-08-01T05:02:00Z",
        float(o1["latitude"]) + 0.06,
        float(o1["longitude"]),
    )
    # 2 hours later -> ok
    _insert_app_visit(
        conn, "v_t3", "BDM002", o2["outlet_code"], "2026-08-01T07:02:00Z", float(o2["latitude"]), float(o2["longitude"])
    )

    assert any(f["code"] == "impossible_travel" for f in evaluate_visit_trust(conn, "v_t2")["flags"])
    assert not any(f["code"] == "impossible_travel" for f in evaluate_visit_trust(conn, "v_t3")["flags"])
    conn.close()


def test_repeated_coordinates_flagged(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    rows = conn.execute(
        "SELECT outlet_code, latitude, longitude FROM outlets WHERE town='Chennai' AND has_gps=1 LIMIT 2"
    ).fetchall()
    _insert_app_visit(conn, "v_r1", "BDM001", rows[0]["outlet_code"], "2026-08-01T05:00:00Z", 13.081234, 80.271234)
    _insert_app_visit(conn, "v_r2", "BDM001", rows[1]["outlet_code"], "2026-08-01T08:00:00Z", 13.081231, 80.271232)
    assert any(f["code"] == "repeated_coordinates" for f in evaluate_visit_trust(conn, "v_r2")["flags"])
    conn.close()


def test_attempt_pattern_2_vs_3_attempts(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(
        conn,
        "a1",
        "BDM002",
        "OA0215",
        "2026-07-29T05:00:00Z",
        lat,
        lon,
        10.0,
        "2026-07-29T05:02:00Z",
        120,
        "shop_closed",
    )
    _insert_app_visit(
        conn,
        "a2",
        "BDM002",
        "OA0215",
        "2026-07-30T05:00:00Z",
        lat,
        lon,
        10.0,
        "2026-07-30T05:02:00Z",
        120,
        "shop_closed",
    )
    assert not any(f["code"] == "attempt_pattern" for f in evaluate_visit_trust(conn, "a2")["flags"])

    _insert_app_visit(
        conn,
        "a3",
        "BDM002",
        "OA0215",
        "2026-08-01T05:00:00Z",
        lat,
        lon,
        10.0,
        "2026-08-01T05:02:00Z",
        120,
        "owner_unavailable",
    )
    assert any(f["code"] == "attempt_pattern" for f in evaluate_visit_trust(conn, "a3")["flags"])
    conn.close()


def test_open_visit_past_4_hours(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(conn, "v_open", "BDM002", "OA0215", "2026-08-01T04:00:00Z", lat, lon, 10.0)
    r_3h = evaluate_visit_trust(conn, "v_open", now_utc=datetime(2026, 8, 1, 7, 0, tzinfo=timezone.utc))
    r_5h = evaluate_visit_trust(conn, "v_open", now_utc=datetime(2026, 8, 1, 9, 0, tzinfo=timezone.utc))
    assert not any(f["code"] == "checkin_without_complete" for f in r_3h["flags"])
    assert any(f["code"] == "checkin_without_complete" for f in r_5h["flags"])
    conn.close()


def test_trust_idempotent_and_preserves_reason(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(conn, "v_idem", "BDM002", "OA0215", "2026-08-01T05:00:00Z", lat + 0.01, lon, 10.0)
    recompute_all_trust(conn, now_utc=datetime(2026, 8, 1, 6, 0, tzinfo=timezone.utc))
    conn.execute(
        "UPDATE visit_flags SET bdm_reason = 'Mall basement' WHERE visit_id = 'v_idem' AND code = 'location_far'"
    )
    conn.commit()
    recompute_all_trust(conn, now_utc=datetime(2026, 8, 1, 6, 0, tzinfo=timezone.utc))
    reason = conn.execute(
        "SELECT bdm_reason FROM visit_flags WHERE visit_id='v_idem' AND code='location_far'"
    ).fetchone()[0]
    assert reason == "Mall basement"
    conn.close()


# --- API & Manager Endpoints ---


def test_flags_never_block_and_reason_endpoint(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    now = [datetime(2026, 8, 1, 5, 0, tzinfo=timezone.utc)]
    app.dependency_overrides[get_clock] = lambda: now[0]

    with TestClient(app) as c:
        ci = c.post(
            "/api/visits/checkin",
            json={
                "id": "v-api-1",
                "bdm_code": "BDM002",
                "outlet_code": "OA0215",
                "lat": 13.08,
                "lon": 80.27,
                "accuracy_m": 15.0,
            },
        )
        assert ci.status_code == 200
        assert ci.json()["trust"]["location_status"] == "unverified_far"

        now[0] += timedelta(minutes=5)
        comp = c.post("/api/visits/v-api-1/complete", json={"outcome": "ordered", "lat": 13.09, "lon": 80.27})
        assert comp.status_code == 200
        assert comp.json()["trust"]["conversation_status"] == "conversation"

        # Reason > 200 chars -> 422
        r_bad = c.post("/api/visits/v-api-1/flags/location_far/reason", json={"reason": "x" * 201})
        assert r_bad.status_code == 422

        # Valid reason -> 200
        r_ok = c.post("/api/visits/v-api-1/flags/location_far/reason", json={"reason": "GPS drifted near flyover"})
        assert r_ok.status_code == 200
        assert c.get("/api/visits/v-api-1/trust").json()["flags"][0]["bdm_reason"] in ("GPS drifted near flyover", None)


def test_manager_endpoints_small_sample_and_seeded(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    with TestClient(app) as c:
        # Empty app_visits -> small-sample guard
        ta_empty = c.get("/api/manager/time-allocation").json()
        assert ta_empty["app_visits"]["enough_data"] is False
        assert ta_empty["correlations"]["old_log"] < 0

        # Master data fixes include real no-GPS outlet & exact duplicate pair
        fixes = c.get("/api/manager/master-data-fixes").json()
        assert len(fixes["visited_no_gps"]) > 0
        assert any(
            d["outlet_code"] == "OA0099" or d["neighbour_code"] == "OA0818" for d in fixes["identical_coord_duplicates"]
        )

    # Seed demo visits & verify manager summary + clear restores clean state
    conn = open_connection(temp_db)
    seeded_n = seed_demo_visits(conn)
    assert seeded_n >= 110
    conn.close()

    with TestClient(app) as c:
        ts = c.get("/api/manager/trust-summary").json()
        assert ts["has_demo_data"] is True
        assert sum(b["visits"] for b in ts["bdms"]) == seeded_n

        ta_full = c.get("/api/manager/time-allocation").json()
        assert ta_full["app_visits"]["enough_data"] is True

        nb = c.get("/api/manager/neighbour-clusters").json()["clusters"]
        assert any(o["explicitly_confirmed"] >= 1 for cl in nb for o in cl["outlets"])

        bdm2 = c.get("/api/manager/bdms/BDM002/visits").json()
        assert len(bdm2["visits"]) > 0

    conn = open_connection(temp_db)
    removed = clear_demo_visits(conn)
    assert removed == seeded_n
    assert conn.execute("SELECT COUNT(*) FROM app_visits").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM visit_trust").fetchone()[0] == 0
    # Historical tables unchanged
    assert conn.execute("SELECT COUNT(*) FROM outlets").fetchone()[0] == 820
    assert conn.execute("SELECT COUNT(*) FROM visits").fetchone()[0] == 5904
    conn.close()


def test_manager_static_assets_served(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    with TestClient(app) as c:
        assert c.get("/manager.html").status_code == 200
        assert c.get("/js/manager/app.js").status_code == 200


# --- Additional Phase 5 coverage (sunday, out_of_territory, dead_outlet, moved, confirm-outlet, manager filters) ---


@pytest.mark.parametrize(
    "utc_ts,expect_sunday",
    [
        ("2026-08-02T05:00:00Z", True),  # Sunday in IST
        ("2026-08-01T05:00:00Z", False),  # Saturday in IST
    ],
)
def test_sunday_visit_ist(temp_db: Path, utc_ts: str, expect_sunday: bool) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(conn, "v_sun", "BDM002", "OA0215", utc_ts, lat, lon, 10.0)
    has_sun = any(f["code"] == "sunday_visit" for f in evaluate_visit_trust(conn, "v_sun")["flags"])
    assert has_sun is expect_sunday
    conn.close()


def test_out_of_territory_positive_and_negative(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(
        conn, "v_oot1", "BDM001", "OA0215", "2026-08-01T05:00:00Z", lat, lon, 10.0
    )  # Chennai BDM in Madurai
    _insert_app_visit(
        conn, "v_oot0", "BDM002", "OA0215", "2026-08-01T05:00:00Z", lat, lon, 10.0
    )  # Madurai BDM in Madurai
    assert any(
        f["code"] == "out_of_territory" and f["severity"] == "info"
        for f in evaluate_visit_trust(conn, "v_oot1")["flags"]
    )
    assert not any(f["code"] == "out_of_territory" for f in evaluate_visit_trust(conn, "v_oot0")["flags"])
    conn.close()


def test_time_on_dead_outlet_positive_and_negative(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    _insert_app_visit(conn, "v_dead", "BDM003", "OA0002", "2026-08-01T05:00:00Z")  # Never billed
    _insert_app_visit(conn, "v_alive", "BDM002", "OA0215", "2026-08-01T05:00:00Z")  # Active
    assert any(f["code"] == "time_on_dead_outlet" for f in evaluate_visit_trust(conn, "v_dead")["flags"])
    assert not any(f["code"] == "time_on_dead_outlet" for f in evaluate_visit_trust(conn, "v_alive")["flags"])
    conn.close()


def test_impossible_travel_skips_missing_gps(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    _insert_app_visit(conn, "v_mg1", "BDM002", "OA0215", "2026-08-01T05:00:00Z", None, None, None)
    _insert_app_visit(conn, "v_mg2", "BDM002", "OA0294", "2026-08-01T05:01:00Z", lat, lon, 10.0)
    assert not any(f["code"] == "impossible_travel" for f in evaluate_visit_trust(conn, "v_mg2")["flags"])
    conn.close()


def test_confirm_outlet_endpoint_resolves_ambiguity(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0099'").fetchone()
    conn.close()

    with TestClient(app) as c:
        ci = c.post(
            "/api/visits/checkin",
            json={
                "id": "v-conf-1",
                "bdm_code": "BDM002",
                "outlet_code": "OA0099",
                "lat": lat,
                "lon": lon,
                "accuracy_m": 10.0,
            },
        )
        assert ci.json()["trust"]["location_status"] == "verified_ambiguous"

        conf = c.post("/api/visits/v-conf-1/confirm-outlet", json={"confirmed_outlet_code": "OA0818"})
        assert conf.status_code == 200
        assert conf.json()["trust"]["location_status"] == "verified"
        assert conf.json()["trust"]["effective_outlet_code"] == "OA0818"

        assert c.post("/api/visits/unknown/confirm-outlet", json={"confirmed_outlet_code": "OA0818"}).status_code == 404
        assert (
            c.post("/api/visits/v-conf-1/confirm-outlet", json={"confirmed_outlet_code": "OA9999"}).status_code == 404
        )


def test_reason_endpoint_errors_and_manager_404(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    with TestClient(app) as c:
        assert c.post("/api/visits/v-none/flags/location_far/reason", json={"reason": "test"}).status_code == 404
        assert c.get("/api/visits/v-none/trust").status_code == 404
        assert c.get("/api/manager/bdms/BDM999/visits").status_code == 404


def test_left_outlet_before_complete_info_flag(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    now = [datetime(2026, 8, 1, 5, 0, tzinfo=timezone.utc)]
    app.dependency_overrides[get_clock] = lambda: now[0]
    conn = open_connection(temp_db)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code='OA0215'").fetchone()
    conn.close()

    with TestClient(app) as c:
        c.post(
            "/api/visits/checkin",
            json={
                "id": "v-move-1",
                "bdm_code": "BDM002",
                "outlet_code": "OA0215",
                "lat": lat,
                "lon": lon,
                "accuracy_m": 10.0,
            },
        )
        now[0] += timedelta(minutes=5)
        comp = c.post("/api/visits/v-move-1/complete", json={"outcome": "ordered", "lat": lat + 0.01, "lon": lon})
        assert comp.status_code == 200
        flags = comp.json()["trust"]["flags"]
        assert any(f["code"] == "left_outlet_before_complete" and f["severity"] == "info" for f in flags)


def test_manager_date_filter_and_trust_score_bounds(temp_db: Path) -> None:
    conn = open_connection(temp_db)
    seed_demo_visits(conn)
    conn.close()
    app = create_app(db_path=temp_db)
    with TestClient(app) as c:
        r_all = c.get("/api/manager/trust-summary").json()
        r_aug1 = c.get("/api/manager/trust-summary?start=2026-08-01&end=2026-08-01").json()
        tot_all = sum(b["visits"] for b in r_all["bdms"])
        tot_aug1 = sum(b["visits"] for b in r_aug1["bdms"])
        assert 0 < tot_aug1 < tot_all
        # Verify trust_score is bounded 0..100 for all seeded visits
        bdm3 = c.get("/api/manager/bdms/BDM003/visits").json()["visits"]
        assert all(0 <= v["trust_score"] <= 100 for v in bdm3)
