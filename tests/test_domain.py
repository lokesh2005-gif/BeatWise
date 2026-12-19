"""Unit and integration tests for BeatWise domain logic (src/domain/)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from src.domain.backtest import run_backtest_simulation
from src.domain.beat import plan_beat
from src.domain.checklists import checklist_for, load_checklist_templates
from src.domain.config import DEFAULT_CONFIG
from src.domain.priority import assign_tier, score_outlet
from src.domain.snapshot import outlet_snapshot
from src.domain.visits import (
    days_since_effective_visit,
    is_effective_visit,
    last_effective_visit,
    last_visit,
    recent_failed_attempts,
    visits_in_window,
)

DB_PATH = Path(__file__).resolve().parents[1] / "data" / "processed" / "app.db"


@pytest.fixture(scope="module")
def db_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    yield conn
    conn.close()


def _make_synthetic_db() -> sqlite3.Connection:
    """Create an in-memory SQLite DB with minimal schema for isolated unit tests."""
    conn = sqlite3.connect(":memory:")
    conn.executescript(
        """
        CREATE TABLE outlets (
            outlet_code TEXT, outlet_name TEXT, outlet_type TEXT, town TEXT,
            owner_name TEXT, phone TEXT, phone_valid INTEGER, onboarded_date TEXT,
            credit_days INTEGER, is_cod INTEGER, latitude REAL, longitude REAL,
            has_gps INTEGER, is_blank_name INTEGER, recorded_status TEXT
        );
        CREATE TABLE bdms (bdm_code TEXT, name TEXT, territory TEXT);
        CREATE TABLE billing (outlet_code TEXT, month TEXT, units INTEGER, value INTEGER, billed INTEGER);
        CREATE TABLE outlet_metrics (
            outlet_code TEXT, as_of_month TEXT, last_month_value INTEGER,
            prev_month_value INTEGER, last_month_units INTEGER, prev_month_units INTEGER,
            mom_change_pct REAL, avg_3m_value REAL, months_billed_of_6 INTEGER,
            months_since_last_bill INTEGER, billing_state TEXT, total_6m_value INTEGER,
            value_rank_pct REAL
        );
        CREATE TABLE visits (
            visit_id TEXT, bdm_code TEXT, bdm_name TEXT, outlet_code TEXT,
            outlet_name TEXT, visit_date TEXT, check_in TEXT, duration_mins INTEGER,
            purpose TEXT, remarks TEXT, odd_hour INTEGER
        );
        CREATE TABLE outlet_neighbours (
            outlet_code TEXT, neighbour_code TEXT, distance_m REAL, reason TEXT
        );
        """
    )
    return conn


# --- Golden row tests on real app.db ---


def test_golden_lapsing_outlet(db_conn: sqlite3.Connection) -> None:
    # OA0815 (BIG C INFOTECH, Chennai) was effectively visited 3d before 2026-08-01 (in cooldown)
    res_cd = score_outlet(db_conn, "OA0815", as_of="2026-08-01")
    assert res_cd.billing_state == "Lapsing"
    assert res_cd.tier == "A"
    assert res_cd.recently_visited_effectively is True
    assert any("Lapsing" in r for r in res_cd.reasons)

    # Once outside the 3-day cooldown, its high value + lapsing risk push score > 50
    res = score_outlet(db_conn, "OA0815", as_of="2026-08-05")
    assert res.recently_visited_effectively is False
    assert res.score > 50.0


def test_golden_declining_outlet(db_conn: sqlite3.Connection) -> None:
    res = score_outlet(db_conn, "OA0676")  # Prime Cellpoint, Karur, -39.92% MoM
    assert res.billing_state == "Active"
    assert res.tier == "A"
    assert any("dropped" in r.lower() for r in res.reasons)


def test_golden_never_billed_outlet(db_conn: sqlite3.Connection) -> None:
    res = score_outlet(db_conn, "OA0002")  # Sakthi Telecom, Karur, Never billed
    assert res.billing_state == "Never billed"
    assert res.tier == "D"
    assert res.is_reactivation_candidate is True


def test_golden_neighbour_outlet_snapshot(db_conn: sqlite3.Connection) -> None:
    snap = outlet_snapshot(db_conn, "OA0099")  # Madurai, shares exact coords with OA0818
    nb_codes = {n["outlet_code"] for n in snap["context"]["neighbours"]}
    assert "OA0818" in nb_codes


# --- Visit & effective visit tests ---


def test_failed_visit_does_not_reset_clock() -> None:
    conn = _make_synthetic_db()
    conn.execute(
        "INSERT INTO visits VALUES ('V1','B1','Rep','O1','Shop','2026-07-10','10:00',20,'Order','will order next week',0)"
    )
    conn.execute(
        "INSERT INTO visits VALUES ('V2','B1','Rep','O1','Shop','2026-07-31','11:00',5,'Routine','shop closed',0)"
    )
    assert last_visit(conn, "O1", "2026-08-01")["visit_id"] == "V2"
    assert last_effective_visit(conn, "O1", "2026-08-01")["visit_id"] == "V1"
    assert days_since_effective_visit(conn, "O1", "2026-08-01") == 22
    assert len(recent_failed_attempts(conn, "O1", days=30, as_of="2026-08-01")) == 1
    conn.close()


def test_odd_hour_excluded_from_effective_by_default() -> None:
    row = {"remarks": "discussed scheme", "odd_hour": 1}
    assert is_effective_visit(row, DEFAULT_CONFIG) is False
    cfg_allow = DEFAULT_CONFIG.with_overrides(exclude_odd_hour_from_effective=False)
    assert is_effective_visit(row, cfg_allow) is True


def test_visits_in_window_filters_dates() -> None:
    conn = _make_synthetic_db()
    conn.execute("INSERT INTO visits VALUES ('V1','B1','Rep','O1','Shop','2026-05-01','10:00',15,'Routine','',0)")
    conn.execute("INSERT INTO visits VALUES ('V2','B1','Rep','O1','Shop','2026-07-25','10:00',15,'Routine','',0)")
    assert len(visits_in_window(conn, "O1", days=30, as_of="2026-08-01")) == 1
    assert len(visits_in_window(conn, "O1", days=100, as_of="2026-08-01")) == 2
    conn.close()


# --- Priority scoring tests ---


def test_lapsing_high_value_outranks_stable_low_value() -> None:
    conn = _make_synthetic_db()
    conn.execute(
        "INSERT INTO outlets VALUES ('O_HIGH','High','General Trade','Salem','Owner','9999999999',1,'2024-01-01',0,1,11.6,78.1,1,0,'Active')"
    )
    conn.execute(
        "INSERT INTO outlets VALUES ('O_LOW','Low','General Trade','Salem','Owner','9999999998',1,'2024-01-01',0,1,11.6,78.1,1,0,'Active')"
    )
    conn.execute(
        "INSERT INTO outlet_metrics VALUES ('O_HIGH','2026-07',0,500000,0,5,NULL,300000,4,1,'Lapsing',1500000,0.90)"
    )
    conn.execute(
        "INSERT INTO outlet_metrics VALUES ('O_LOW','2026-07',50000,50000,1,1,0.0,50000,6,0,'Active',300000,0.30)"
    )
    r_high = score_outlet(conn, "O_HIGH", "2026-08-01")
    r_low = score_outlet(conn, "O_LOW", "2026-08-01")
    assert r_high.score > r_low.score
    conn.close()


def test_outlet_visited_yesterday_excluded_from_beat() -> None:
    conn = _make_synthetic_db()
    conn.execute("INSERT INTO bdms VALUES ('B1','Rep','Salem')")
    conn.execute(
        "INSERT INTO outlets VALUES ('O1','One','General Trade','Salem','Owner','9999999999',1,'2024-01-01',0,1,11.6,78.1,1,0,'Active')"
    )
    conn.execute(
        "INSERT INTO outlets VALUES ('O2','Two','General Trade','Salem','Owner','9999999998',1,'2024-01-01',0,1,11.61,78.11,1,0,'Active')"
    )
    conn.execute(
        "INSERT INTO outlet_metrics VALUES ('O1','2026-07',500000,500000,5,5,0.0,500000,6,0,'Active',3000000,0.95)"
    )
    conn.execute(
        "INSERT INTO outlet_metrics VALUES ('O2','2026-07',100000,100000,1,1,0.0,100000,6,0,'Active',600000,0.60)"
    )
    conn.execute(
        "INSERT INTO visits VALUES ('V1','B1','Rep','O1','One','2026-07-31','10:00',20,'Routine','discussed scheme',0)"
    )
    stops = plan_beat(conn, "B1", date="2026-08-01", size=5)
    codes = [s["outlet_code"] for s in stops]
    assert "O1" not in codes
    assert "O2" in codes
    conn.close()


def test_assign_tier_boundaries() -> None:
    assert assign_tier(0, 0.0, "Never billed") == "D"
    assert assign_tier(100000, 0.80, "Active") == "A"
    assert assign_tier(100000, 0.50, "Active") == "B"
    assert assign_tier(100000, 0.49, "Lapsing") == "C"


# --- Beat planner tests ---


@pytest.mark.parametrize("bdm_code", [f"BDM{i:03d}" for i in range(1, 13)])
def test_plan_beat_all_12_bdms(db_conn: sqlite3.Connection, bdm_code: str) -> None:
    stops = plan_beat(db_conn, bdm_code)
    assert len(stops) == DEFAULT_CONFIG.default_beat_size
    codes = [s["outlet_code"] for s in stops]
    assert len(codes) == len(set(codes))  # no duplicates

    terr = db_conn.execute("SELECT territory FROM bdms WHERE bdm_code = ?", (bdm_code,)).fetchone()[0]
    assert all(s["town"] == terr for s in stops)

    reactivation_count = sum(1 for s in stops if s["billing_state"] in ("Never billed", "Dormant"))
    assert reactivation_count <= DEFAULT_CONFIG.reactivation_slots


def test_plan_beat_deterministic(db_conn: sqlite3.Connection) -> None:
    b1 = plan_beat(db_conn, "BDM002")
    b2 = plan_beat(db_conn, "BDM002")
    assert b1 == b2


def test_plan_beat_size_respected(db_conn: sqlite3.Connection) -> None:
    assert len(plan_beat(db_conn, "BDM001", size=5)) == 5
    assert len(plan_beat(db_conn, "BDM001", size=12)) == 12


def test_plan_beat_no_gps_placed_last(db_conn: sqlite3.Connection) -> None:
    stops = plan_beat(db_conn, "BDM001", size=20)
    seen_no_gps = False
    for s in stops:
        if not s["has_gps"]:
            seen_no_gps = True
            assert s["route_confidence"] == "unknown"
            assert s["distance_from_previous_km"] is None
        else:
            assert not seen_no_gps  # no GPS stop may appear after a no-GPS stop


def test_plan_beat_neighbour_adjacency_and_warning() -> None:
    conn = _make_synthetic_db()
    conn.execute("INSERT INTO bdms VALUES ('B1','Rep','Salem')")
    # 3 outlets: O1 and O3 are neighbours, O2 is slightly closer to O1 than O3 is
    conn.execute(
        "INSERT INTO outlets VALUES ('O1','One','General Trade','Salem','Owner','9999999991',1,'2024-01-01',0,1,11.600,78.100,1,0,'Active')"
    )
    conn.execute(
        "INSERT INTO outlets VALUES ('O2','Two','General Trade','Salem','Owner','9999999992',1,'2024-01-01',0,1,11.605,78.105,1,0,'Active')"
    )
    conn.execute(
        "INSERT INTO outlets VALUES ('O3','One Branch','General Trade','Salem','Owner','9999999993',1,'2024-01-01',0,1,11.620,78.120,1,0,'Active')"
    )
    conn.execute(
        "INSERT INTO outlet_metrics VALUES ('O1','2026-07',500000,500000,5,5,0.0,500000,6,0,'Active',3000000,0.95)"
    )
    conn.execute(
        "INSERT INTO outlet_metrics VALUES ('O2','2026-07',300000,300000,3,3,0.0,300000,6,0,'Active',1800000,0.85)"
    )
    conn.execute(
        "INSERT INTO outlet_metrics VALUES ('O3','2026-07',200000,200000,2,2,0.0,200000,6,0,'Active',1200000,0.75)"
    )
    conn.execute("INSERT INTO outlet_neighbours VALUES ('O1','O3',10.0,'same_name_town')")

    stops = plan_beat(conn, "B1", date="2026-08-01", size=3)
    codes = [s["outlet_code"] for s in stops]
    assert codes == ["O1", "O3", "O2"]
    assert stops[0]["neighbour_warning"] is not None
    assert "O3" in stops[0]["neighbour_warning"]
    conn.close()


def test_plan_beat_explain_mode(db_conn: sqlite3.Connection) -> None:
    res = plan_beat(db_conn, "BDM002", explain=True)
    assert isinstance(res, dict)
    assert len(res["stops"]) == 8
    assert len(res["candidates"]) == 20
    assert all("exclusion_reason" in c for c in res["candidates"])


# --- Snapshot tests ---


def test_snapshot_zero_units_no_division_error(db_conn: sqlite3.Connection) -> None:
    snap = outlet_snapshot(db_conn, "OA0002")  # Never billed -> 0 units
    assert snap["performance"]["asp_last_month"] is None
    assert snap["performance"]["asp_prev_month"] is None
    assert snap["performance"]["asp_change_pct"] is None
    assert len(snap["performance"]["sparkline"]) == 6


def test_snapshot_status_conflict_flagged(db_conn: sqlite3.Connection) -> None:
    snap = outlet_snapshot(db_conn, "OA0002")  # Active in CRM, Never billed in billing
    assert snap["identity"]["status_conflict"] is True
    assert any("status_conflict" in w for w in snap["context"]["data_warnings"])


def test_snapshot_missing_name_fallback(db_conn: sqlite3.Connection) -> None:
    row = db_conn.execute("SELECT outlet_code FROM outlets WHERE is_blank_name = 1 LIMIT 1").fetchone()
    assert row is not None
    snap = outlet_snapshot(db_conn, row[0])
    assert snap["identity"]["name"] == f"Unnamed outlet {row[0]}"
    assert "missing_name_fallback" in snap["context"]["data_warnings"]


# --- Checklists tests ---


def test_all_checklist_templates_between_3_and_5_items() -> None:
    templates = load_checklist_templates()
    assert set(templates.keys()) == {"General Trade", "Mobile Specialist", "Premium Reseller", "Multi-Yard"}
    for otype, tpl in templates.items():
        items = tpl["items"]
        assert 3 <= len(items) <= 5, f"{otype} has {len(items)} items"
        for it in items:
            assert len(it["title"].split()) <= 6
            assert it["response_type"] in {"note", "pick-one-of-options", "number", "yes/no", "date"}
    assert templates["Multi-Yard"]["assumed"] is True


def test_checklist_for_lapsing_and_growing_hints(db_conn: sqlite3.Connection) -> None:
    cl_lapsing = checklist_for(db_conn, "OA0815")
    assert len(cl_lapsing["items"]) <= 5
    assert "Lapsing" in cl_lapsing["items"][1]["hint"]

    growing_row = db_conn.execute(
        "SELECT outlet_code FROM outlet_metrics WHERE billing_state = 'Active' AND mom_change_pct >= 20 LIMIT 1"
    ).fetchone()
    assert growing_row is not None
    cl_grow = checklist_for(db_conn, growing_row[0])
    assert "Growing" in cl_grow["items"][4]["hint"]


# --- Config override tests ---


def test_config_overrides_change_results(db_conn: sqlite3.Connection) -> None:
    cfg_default = DEFAULT_CONFIG
    cfg_no_react = DEFAULT_CONFIG.with_overrides(reactivation_slots=0, default_beat_size=5)
    stops = plan_beat(db_conn, "BDM002", config=cfg_no_react)
    assert len(stops) == 5
    assert all(s["billing_state"] not in ("Never billed", "Dormant") for s in stops)

    cfg_high_risk = DEFAULT_CONFIG.with_overrides(weight_risk=60.0, weight_value=10.0)
    s_def = score_outlet(db_conn, "OA0815", config=cfg_default)
    s_hr = score_outlet(db_conn, "OA0815", config=cfg_high_risk)
    assert s_def.score != s_hr.score


# --- Backtest sanity ---


def test_backtest_simulation_runs(db_conn: sqlite3.Connection) -> None:
    sim = run_backtest_simulation(db_conn)
    assert len(sim["monthly"]) == 3
    assert sim["overall"]["sim_ab_pct"] > sim["overall"]["real_ab_pct"]
    assert sim["overall"]["sim_never_pct"] < sim["overall"]["real_never_pct"]
