"""Adversarial QA tests: property invariants, fuzzing, security, concurrency, and UI safety."""

from __future__ import annotations

import re
import shutil
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from src.api.db import open_connection, run_migrations
from src.api.main import create_app
from src.domain.beat import plan_beat
from src.domain.config import DEFAULT_CONFIG
from src.domain.visits import days_since_effective_visit

REAL_DB = Path(__file__).resolve().parents[1] / "data" / "processed" / "app.db"
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    dst = tmp_path / "qa_test.db"
    shutil.copy2(REAL_DB, dst)
    conn = open_connection(dst)
    run_migrations(conn)
    conn.close()
    return dst


# --- 1. Property & Grid Invariant Tests ---


@pytest.mark.parametrize("bdm_code", [f"BDM{i:03d}" for i in range(1, 13)])
@pytest.mark.parametrize("as_of_date", ["2026-06-15", "2026-07-15", "2026-08-01"])
@pytest.mark.parametrize("size", [4, 8, 12])
def test_beat_invariants_grid(bdm_code: str, as_of_date: str, size: int) -> None:
    conn = open_connection(REAL_DB)
    try:
        terr = conn.execute("SELECT territory FROM bdms WHERE bdm_code=?", (bdm_code,)).fetchone()[0]
        cfg = DEFAULT_CONFIG.with_overrides(as_of_date=as_of_date, default_beat_size=size)
        stops = plan_beat(conn, bdm_code, date=as_of_date, size=size, config=cfg)

        assert len(stops) <= size
        codes = [s["outlet_code"] for s in stops]
        assert len(codes) == len(set(codes))
        assert all(s["town"] == terr for s in stops)
        assert all(0.0 <= s["score"] <= 100.0 for s in stops)
        assert sum(1 for s in stops if s["billing_state"] in ("Never billed", "Dormant")) <= cfg.reactivation_slots

        for s in stops:
            d = days_since_effective_visit(conn, s["outlet_code"], as_of=as_of_date, config=cfg)
            assert d is None or d > cfg.recent_effective_cooldown_days

        # Deterministic repeat
        assert stops == plan_beat(conn, bdm_code, date=as_of_date, size=size, config=cfg)
    finally:
        conn.close()


@given(
    lat=st.one_of(st.floats(min_value=-200, max_value=200, allow_nan=False, allow_infinity=False), st.none()),
    lon=st.one_of(st.floats(min_value=-300, max_value=300, allow_nan=False, allow_infinity=False), st.none()),
    acc=st.one_of(st.floats(min_value=-50, max_value=500, allow_nan=False, allow_infinity=False), st.none()),
)
@settings(max_examples=25, deadline=None)
def test_fuzz_checkin_never_500(tmp_path_factory: pytest.TempPathFactory, lat, lon, acc) -> None:
    db = tmp_path_factory.mktemp("fuzz") / "fuzz.db"
    shutil.copy2(REAL_DB, db)
    app = create_app(db_path=db)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.post(
            "/api/visits/checkin",
            json={
                "id": "fuzz-1",
                "bdm_code": "BDM002",
                "outlet_code": "OA0215",
                "lat": lat,
                "lon": lon,
                "accuracy_m": acc,
            },
        )
        assert r.status_code < 500
        if r.status_code >= 400:
            assert "error" in r.json()


def test_checkin_nan_infinity_returns_4xx(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    with TestClient(app, raise_server_exceptions=False) as c:
        for bad in ("NaN", "Infinity", "-Infinity"):
            r = c.post(
                "/api/visits/checkin",
                content=f'{{"id":"fuzz-{bad}","bdm_code":"BDM002","outlet_code":"OA0215","lat":{bad}}}',
                headers={"Content-Type": "application/json"},
            )
            assert 400 <= r.status_code < 500


def test_fuzz_complete_and_reason_validation(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    with TestClient(app, raise_server_exceptions=False) as c:
        c.post("/api/visits/checkin", json={"id": "fuzz-comp", "bdm_code": "BDM002", "outlet_code": "OA0215"})

        bad_payloads = [
            {},  # missing outcome
            {"outcome": "unknown_enum"},
            {"outcome": "ordered", "next_order_units": -5},
            {"outcome": "ordered", "next_order_value": -100},
            {"outcome": "ordered", "responses": "not-a-list"},
        ]
        for p in bad_payloads:
            r = c.post("/api/visits/fuzz-comp/complete", json=p)
            assert r.status_code == 422
            assert r.json()["error"]["code"] == "validation_error"


# --- 2. Idempotency & SQLite Concurrency ---


def test_idempotency_5_replays_and_threaded_concurrency(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    with TestClient(app) as c:
        payload = {"id": "idem-5x", "bdm_code": "BDM002", "outlet_code": "OA0215"}
        for _ in range(5):
            r = c.post("/api/visits/checkin", json=payload)
            assert r.status_code == 200

        comp_payload = {"outcome": "ordered", "next_order_units": 3}
        for _ in range(5):
            r = c.post("/api/visits/idem-5x/complete", json=comp_payload)
            assert r.status_code == 200

    # Concurrent check-ins from 2 different BDMs
    errors: list[Exception] = []

    def worker(bdm: str, oc: str, vid: str) -> None:
        try:
            with TestClient(app) as c:
                r = c.post("/api/visits/checkin", json={"id": vid, "bdm_code": bdm, "outlet_code": oc})
                assert r.status_code == 200
        except Exception as e:
            errors.append(e)

    t1 = threading.Thread(target=worker, args=("BDM001", "OA0003", "conc-1"))
    t2 = threading.Thread(target=worker, args=("BDM003", "OA0002", "conc-2"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert not errors

    conn = open_connection(temp_db)
    assert conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert conn.execute("SELECT COUNT(*) FROM app_visits WHERE id IN ('idem-5x','conc-1','conc-2')").fetchone()[0] == 3
    conn.close()


# --- 3. Security: SQLi, Path Traversal, XSS Escaping, No External URLs ---


def test_security_sqli_and_path_traversal(temp_db: Path) -> None:
    app = create_app(db_path=temp_db)
    with TestClient(app) as c:
        r_sqli = c.get("/api/outlets/search?q=' OR 1=1 --&bdm_code=BDM002")
        assert r_sqli.status_code == 200
        assert r_sqli.json()["results"] == []

        r_path = c.get("/api/outlets/'; DROP TABLE outlets; --")
        assert r_path.status_code == 404

        r_trav = c.get("/../../etc/passwd")
        assert r_trav.status_code in (404, 400)

        # Verify outlets table still intact
        assert c.get("/api/health").json()["counts"]["outlets"] == 820


def test_xss_payload_stored_safely_and_js_escapes(temp_db: Path) -> None:
    xss_name = '<script>alert("xss")</script> & "Shop"'
    conn = open_connection(temp_db)
    conn.execute("UPDATE outlets SET outlet_name = ? WHERE outlet_code = 'OA0215'", (xss_name,))
    conn.commit()
    conn.close()

    app = create_app(db_path=temp_db)
    with TestClient(app) as c:
        snap = c.get("/api/outlets/OA0215").json()["snapshot"]
        assert snap["identity"]["name"] == xss_name

    # Verify JS views use esc() and never unescaped template interpolation of outlet_name
    beat_js = (STATIC_DIR / "js" / "views" / "beat.js").read_text(encoding="utf-8")
    outlet_js = (STATIC_DIR / "js" / "views" / "outlet.js").read_text(encoding="utf-8")
    assert "esc(s.name)" in beat_js
    assert "esc(id.name)" in outlet_js


def test_no_external_urls_in_static_assets() -> None:
    for p in STATIC_DIR.rglob("*"):
        if p.suffix in (".html", ".js", ".css", ".json"):
            text = p.read_text(encoding="utf-8")
            urls = re.findall(r"https?://[^\s\"')>]+", text)
            assert urls == [], f"External URL found in {p}: {urls}"
