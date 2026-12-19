"""FastAPI integration tests using TestClient over a temporary copy of app.db."""

from __future__ import annotations

import shutil
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api.deps import get_clock
from src.api.main import create_app

REAL_DB = Path(__file__).resolve().parents[1] / "data" / "processed" / "app.db"


@pytest.fixture()
def test_db_path(tmp_path: Path) -> Path:
    from scripts.clear_demo_visits import clear_demo_visits
    from src.api.db import open_connection

    dst = tmp_path / "app_test.db"
    shutil.copy2(REAL_DB, dst)
    conn = open_connection(dst)
    clear_demo_visits(conn)
    conn.close()
    return dst


@pytest.fixture()
def client(test_db_path: Path) -> TestClient:
    app = create_app(db_path=test_db_path)
    with TestClient(app) as c:
        yield c


def _make_clock(start_iso: str):
    dt = datetime.fromisoformat(start_iso.replace("Z", "+00:00"))
    return lambda: dt


# --- System & Static ---


def test_static_root_served(client: TestClient) -> None:
    r = client.get("/")
    assert r.status_code == 200
    assert "BeatWise" in r.text

    # Verify every CSS/JS/manifest/icon asset referenced by index.html is served (no 404s)
    import re

    refs = re.findall(r'(?:href|src)="(/[^"]+)"', r.text)
    assert len(refs) >= 4
    for ref in refs:
        asset = client.get(ref)
        assert asset.status_code == 200, f"Missing static asset: {ref}"

    # Verify JS modules imported by main.js are served
    for js_path in [
        "/js/api.js",
        "/js/format.js",
        "/js/geo.js",
        "/js/queue.js",
        "/js/router.js",
        "/js/state.js",
        "/js/views/picker.js",
        "/js/views/beat.js",
        "/js/views/outlet.js",
        "/js/views/visit.js",
        "/js/views/summary.js",
    ]:
        assert client.get(js_path).status_code == 200, f"Missing JS module: {js_path}"


def test_health_endpoint(client: TestClient) -> None:
    r = client.get("/api/health")
    assert r.status_code == 200
    data = r.json()
    assert data["status"] == "ok"
    assert data["counts"]["outlets"] == 820
    assert data["counts"]["bdms"] == 12
    assert data["counts"]["app_visits"] == 0


def test_openapi_docs_available(client: TestClient) -> None:
    r = client.get("/openapi.json")
    assert r.status_code == 200
    paths = r.json()["paths"]
    assert "/api/health" in paths
    assert "/api/bdms/{bdm_code}/beat" in paths
    assert "/api/visits/checkin" in paths


# --- BDMs & Beat ---


def test_list_bdms(client: TestClient) -> None:
    r = client.get("/api/bdms")
    assert r.status_code == 200
    bdms = r.json()["bdms"]
    assert len(bdms) == 12
    bdm4 = next(b for b in bdms if b["code"] == "BDM004")
    assert bdm4["phone"] is None  # raw phone '0' suppressed


@pytest.mark.parametrize("bdm_code", [f"BDM{i:03d}" for i in range(1, 13)])
def test_beat_all_12_bdms(client: TestClient, bdm_code: str) -> None:
    t0 = time.perf_counter()
    r = client.get(f"/api/bdms/{bdm_code}/beat?size=8")
    elapsed = time.perf_counter() - t0
    assert r.status_code == 200
    assert elapsed < 1.0
    data = r.json()
    assert len(data["stops"]) == 8
    assert all(s["town"] == data["territory"] for s in data["stops"])


def test_beat_respects_lat_lon(client: TestClient) -> None:
    r1 = client.get("/api/bdms/BDM002/beat?size=5&lat=9.90&lon=78.08")
    r2 = client.get("/api/bdms/BDM002/beat?size=5&lat=9.96&lon=78.15")
    assert r1.status_code == 200 and r2.status_code == 200
    codes1 = [s["outlet_code"] for s in r1.json()["stops"]]
    codes2 = [s["outlet_code"] for s in r2.json()["stops"]]
    assert set(codes1) == set(codes2)
    assert r1.json()["stops"][0]["distance_from_previous_km"] is not None


def test_beat_explain_mode(client: TestClient) -> None:
    r = client.get("/api/bdms/BDM002/beat?explain=true")
    assert r.status_code == 200
    data = r.json()
    assert len(data["stops"]) == 8
    assert len(data["candidates"]) == 20


def test_beat_unknown_bdm_404(client: TestClient) -> None:
    r = client.get("/api/bdms/BDM999/beat")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "bdm_not_found"


def test_beat_invalid_size_422(client: TestClient) -> None:
    r = client.get("/api/bdms/BDM002/beat?size=25")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


# --- Outlets ---


def test_outlet_detail_lapsing(client: TestClient) -> None:
    r = client.get("/api/outlets/OA0815")
    assert r.status_code == 200
    data = r.json()
    assert data["snapshot"]["identity"]["billing_state"] == "Lapsing"
    assert "Lapsing" in data["checklist"]["items"][1]["hint"]
    assert any(n["outlet_code"] == "OA0234" for n in data["neighbours"])


def test_outlet_detail_never_billed(client: TestClient) -> None:
    r = client.get("/api/outlets/OA0002")
    assert r.status_code == 200
    assert r.json()["snapshot"]["identity"]["billing_state"] == "Never billed"
    assert r.json()["snapshot"]["identity"]["status_conflict"] is True


def test_outlet_detail_no_gps_no_name(client: TestClient, test_db_path: Path) -> None:
    conn = sqlite3.connect(test_db_path)
    row = conn.execute("SELECT outlet_code FROM outlets WHERE has_gps = 0 AND is_blank_name = 1 LIMIT 1").fetchone()
    if row is None:
        row = conn.execute("SELECT outlet_code FROM outlets WHERE is_blank_name = 1 LIMIT 1").fetchone()
    conn.close()
    code = row[0]
    r = client.get(f"/api/outlets/{code}")
    assert r.status_code == 200
    warnings = r.json()["snapshot"]["context"]["data_warnings"]
    assert "missing_name_fallback" in warnings


def test_outlet_detail_unknown_404(client: TestClient) -> None:
    r = client.get("/api/outlets/OA9999")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "outlet_not_found"


def test_outlet_search_name_owner_code_and_territory(client: TestClient) -> None:
    by_code = client.get("/api/outlets/search?q=OA0215").json()["results"]
    assert any(x["outlet_code"] == "OA0215" for x in by_code)

    by_name = client.get("/api/outlets/search?q=bharath&bdm_code=BDM006").json()["results"]
    assert len(by_name) > 0
    assert all(x["town"] == "Thanjavur" and x["in_territory"] is True for x in by_name)

    by_owner = client.get("/api/outlets/search?q=rajesh").json()["results"]
    assert len(by_owner) > 0


def test_outlet_nearby_sorted_and_known_pair(client: TestClient, test_db_path: Path) -> None:
    conn = sqlite3.connect(test_db_path)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code = 'OA0099'").fetchone()
    conn.close()

    r = client.get(f"/api/outlets/nearby?lat={lat}&lon={lon}&radius_m=100&limit=5")
    assert r.status_code == 200
    outlets = r.json()["outlets"]
    codes = [o["outlet_code"] for o in outlets]
    assert "OA0099" in codes
    assert "OA0818" in codes  # exact coord neighbour
    dists = [o["distance_m"] for o in outlets]
    assert dists == sorted(dists)
    assert outlets[0]["distance_m"] == 0.0


# --- Check-in ---


def test_checkin_success_and_idempotent_replay(client: TestClient, test_db_path: Path) -> None:
    conn = sqlite3.connect(test_db_path)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code = 'OA0215'").fetchone()
    conn.close()

    payload = {
        "id": "uuid-checkin-1",
        "bdm_code": "BDM002",
        "outlet_code": "OA0215",
        "lat": lat,
        "lon": lon,
        "accuracy_m": 12.0,
    }
    r1 = client.post("/api/visits/checkin", json=payload)
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["gps_status"] == "ok"
    assert d1["distance_to_outlet_m"] == 0.0
    assert d1["idempotent_replay"] is False

    r2 = client.post("/api/visits/checkin", json=payload)
    assert r2.status_code == 200
    assert r2.json()["idempotent_replay"] is True
    assert r2.json()["id"] == "uuid-checkin-1"


def test_checkin_unknown_outlet_404(client: TestClient) -> None:
    r = client.post(
        "/api/visits/checkin",
        json={"id": "uuid-404", "bdm_code": "BDM002", "outlet_code": "OA9999"},
    )
    assert r.status_code == 404


def test_checkin_invalid_lat_422(client: TestClient) -> None:
    r = client.post(
        "/api/visits/checkin",
        json={"id": "uuid-422", "bdm_code": "BDM002", "outlet_code": "OA0215", "lat": 95.0, "lon": 78.0},
    )
    assert r.status_code == 422


def test_checkin_no_gps_provided(client: TestClient) -> None:
    r = client.post(
        "/api/visits/checkin",
        json={"id": "uuid-nogps", "bdm_code": "BDM002", "outlet_code": "OA0215"},
    )
    assert r.status_code == 200
    assert r.json()["gps_status"] == "not_provided"
    assert r.json()["distance_to_outlet_m"] is None


def test_checkin_far_coordinates_recorded(client: TestClient) -> None:
    r = client.post(
        "/api/visits/checkin",
        json={
            "id": "uuid-far",
            "bdm_code": "BDM002",
            "outlet_code": "OA0215",
            "lat": 13.0827,
            "lon": 80.2707,
            "accuracy_m": 15.0,
        },
    )
    assert r.status_code == 200
    assert r.json()["gps_status"] == "far"
    assert r.json()["distance_to_outlet_m"] > 150.0


def test_checkin_outlet_no_gps(client: TestClient, test_db_path: Path) -> None:
    conn = sqlite3.connect(test_db_path)
    no_gps_code = conn.execute("SELECT outlet_code FROM outlets WHERE has_gps = 0 LIMIT 1").fetchone()[0]
    conn.close()
    r = client.post(
        "/api/visits/checkin",
        json={
            "id": "uuid-outlet-nogps",
            "bdm_code": "BDM001",
            "outlet_code": no_gps_code,
            "lat": 13.08,
            "lon": 80.27,
            "accuracy_m": 10.0,
        },
    )
    assert r.status_code == 200
    assert r.json()["gps_status"] == "outlet_has_no_gps"


def test_checkin_low_accuracy_flagged(client: TestClient, test_db_path: Path) -> None:
    conn = sqlite3.connect(test_db_path)
    lat, lon = conn.execute("SELECT latitude, longitude FROM outlets WHERE outlet_code = 'OA0215'").fetchone()
    conn.close()
    r = client.post(
        "/api/visits/checkin",
        json={
            "id": "uuid-low-acc",
            "bdm_code": "BDM002",
            "outlet_code": "OA0215",
            "lat": lat,
            "lon": lon,
            "accuracy_m": 250.0,
        },
    )
    assert r.status_code == 200
    assert r.json()["gps_status"] == "low_accuracy"


def test_checkin_second_open_visit_409(client: TestClient) -> None:
    r1 = client.post(
        "/api/visits/checkin",
        json={"id": "uuid-open-1", "bdm_code": "BDM002", "outlet_code": "OA0215"},
    )
    assert r1.status_code == 200
    r2 = client.post(
        "/api/visits/checkin",
        json={"id": "uuid-open-2", "bdm_code": "BDM002", "outlet_code": "OA0294"},
    )
    assert r2.status_code == 409
    assert r2.json()["error"]["code"] == "open_visit_exists"


# --- Complete & Duration & Day Summary ---


def test_complete_visit_with_clock_and_idempotency(test_db_path: Path) -> None:
    app = create_app(db_path=test_db_path)
    current_time = [datetime(2026, 8, 1, 5, 0, 0, tzinfo=timezone.utc)]
    app.dependency_overrides[get_clock] = lambda: current_time[0]

    with TestClient(app) as c:
        c.post(
            "/api/visits/checkin",
            json={"id": "uuid-comp-1", "bdm_code": "BDM002", "outlet_code": "OA0215"},
        )
        # Advance clock by 25 minutes
        current_time[0] = datetime(2026, 8, 1, 5, 25, 0, tzinfo=timezone.utc)
        comp_payload = {
            "outcome": "ordered",
            "next_order_units": 5,
            "next_order_value": 600000,
            "notes": "Booked 5 units",
            "responses": [{"item_id": "ms_review", "value": "Discussed drop"}],
        }
        r1 = c.post("/api/visits/uuid-comp-1/complete", json=comp_payload)
        assert r1.status_code == 200
        assert r1.json()["duration_seconds"] == 1500
        assert r1.json()["is_attempt"] is False

        # Identical replay -> 200
        r2 = c.post("/api/visits/uuid-comp-1/complete", json=comp_payload)
        assert r2.status_code == 200
        assert r2.json()["idempotent_replay"] is True

        # Different payload -> 409
        bad_payload = dict(comp_payload, outcome="no_action")
        r3 = c.post("/api/visits/uuid-comp-1/complete", json=bad_payload)
        assert r3.status_code == 409


def test_complete_invalid_item_id_422(client: TestClient) -> None:
    client.post(
        "/api/visits/checkin",
        json={"id": "uuid-bad-item", "bdm_code": "BDM002", "outlet_code": "OA0215"},
    )
    r = client.post(
        "/api/visits/uuid-bad-item/complete",
        json={"outcome": "no_action", "responses": [{"item_id": "nonexistent_item", "value": "x"}]},
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_checklist_item"


def test_complete_unknown_visit_404(client: TestClient) -> None:
    r = client.post("/api/visits/does-not-exist/complete", json={"outcome": "no_action"})
    assert r.status_code == 404


def test_shop_closed_recorded_as_attempt(test_db_path: Path) -> None:
    app = create_app(db_path=test_db_path)
    current_time = [datetime(2026, 8, 1, 6, 0, 0, tzinfo=timezone.utc)]
    app.dependency_overrides[get_clock] = lambda: current_time[0]

    with TestClient(app) as c:
        c.post(
            "/api/visits/checkin",
            json={"id": "uuid-closed-1", "bdm_code": "BDM002", "outlet_code": "OA0215"},
        )
        current_time[0] = datetime(2026, 8, 1, 6, 3, 0, tzinfo=timezone.utc)
        r = c.post("/api/visits/uuid-closed-1/complete", json={"outcome": "shop_closed"})
        assert r.status_code == 200
        assert r.json()["is_attempt"] is True
        assert r.json()["duration_seconds"] == 180


def test_day_summary_matches_sequence(test_db_path: Path) -> None:
    app = create_app(db_path=test_db_path)
    current_time = [datetime(2026, 8, 1, 4, 0, 0, tzinfo=timezone.utc)]
    app.dependency_overrides[get_clock] = lambda: current_time[0]

    with TestClient(app) as c:
        # Visit 1: attempt (shop_closed)
        c.post("/api/visits/checkin", json={"id": "v-sum-1", "bdm_code": "BDM002", "outlet_code": "OA0215"})
        current_time[0] = datetime(2026, 8, 1, 4, 5, 0, tzinfo=timezone.utc)
        c.post("/api/visits/v-sum-1/complete", json={"outcome": "shop_closed"})

        # Visit 2: conversation with order
        current_time[0] = datetime(2026, 8, 1, 4, 30, 0, tzinfo=timezone.utc)
        c.post("/api/visits/checkin", json={"id": "v-sum-2", "bdm_code": "BDM002", "outlet_code": "OA0294"})
        current_time[0] = datetime(2026, 8, 1, 5, 0, 0, tzinfo=timezone.utc)
        c.post(
            "/api/visits/v-sum-2/complete",
            json={"outcome": "ordered", "next_order_units": 8, "next_order_value": 960000},
        )

        summary = c.get("/api/bdms/BDM002/day-summary?date=2026-08-01").json()
        assert summary["visited"] == 2
        assert summary["completed"] == 2
        assert summary["attempts"] == 1
        assert summary["completed_with_conversation"] == 1
        assert summary["orders_captured"]["units"] == 8
        assert summary["orders_captured"]["value"] == 960000
        assert summary["time_in_field_seconds"] == 3600


def test_end_to_end_flow_and_historical_unchanged(test_db_path: Path) -> None:
    app = create_app(db_path=test_db_path)
    current_time = [datetime(2026, 8, 1, 5, 0, 0, tzinfo=timezone.utc)]
    app.dependency_overrides[get_clock] = lambda: current_time[0]

    with TestClient(app) as c:
        # 1. Beat
        beat1 = c.get("/api/bdms/BDM002/beat?date=2026-08-01").json()
        first_stop = beat1["stops"][0]
        oc = first_stop["outlet_code"]

        # 2. Outlet card
        detail = c.get(f"/api/outlets/{oc}").json()
        first_item_id = detail["checklist"]["items"][0]["id"]

        # 3. Check in at exact coordinates
        ci = c.post(
            "/api/visits/checkin",
            json={
                "id": "e2e-visit-1",
                "bdm_code": "BDM002",
                "outlet_code": oc,
                "lat": first_stop["latitude"],
                "lon": first_stop["longitude"],
                "accuracy_m": 10.0,
            },
        )
        assert ci.status_code == 200
        assert ci.json()["gps_status"] == "ok"

        # 4. Complete
        current_time[0] = datetime(2026, 8, 1, 5, 15, 0, tzinfo=timezone.utc)
        comp = c.post(
            "/api/visits/e2e-visit-1/complete",
            json={
                "outcome": "ordered",
                "next_order_units": 4,
                "next_order_value": 480000,
                "responses": [{"item_id": first_item_id, "value": "Done"}],
            },
        )
        assert comp.status_code == 200

        # 5. Visit detail & list
        v_list = c.get("/api/visits?bdm_code=BDM002&date=2026-08-01").json()["visits"]
        assert len(v_list) == 1
        v_det = c.get("/api/visits/e2e-visit-1").json()
        assert len(v_det["responses"]) == 1

        # 6. Day summary shows 1 completed
        ds = c.get("/api/bdms/BDM002/day-summary?date=2026-08-01").json()
        assert ds["completed"] == 1

        # 7. Beat for the same day marks that outlet as done and does not list it again
        beat2 = c.get("/api/bdms/BDM002/beat?date=2026-08-01").json()
        assert oc in beat2["today_progress"]["completed_outlet_codes"]
        assert all(s["outlet_code"] != oc for s in beat2["stops"])

    # Verify historical tables unchanged
    conn_real = sqlite3.connect(REAL_DB)
    conn_test = sqlite3.connect(test_db_path)
    try:
        for tbl in ("outlets", "bdms", "billing", "visits", "outlet_metrics", "outlet_neighbours", "data_issues"):
            assert (
                conn_test.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                == conn_real.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            )
    finally:
        conn_real.close()
        conn_test.close()
