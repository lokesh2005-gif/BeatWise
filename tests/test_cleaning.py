"""Unit and integration tests for BeatWise cleaning pipeline."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import pytest

from scripts.build_db import build_all
from src.cleaning import (
    CANONICAL_TERRITORIES,
    canonicalize_town,
    clean_phone,
    clean_purpose,
    clean_status,
    compute_outlet_metrics,
    haversine_m,
    normalize_outlet_name,
    parse_credit_days,
    parse_date_iso,
)

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw"


# --- Unit tests: parsers ---


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Chennai", "Chennai"),
        ("madras", "Chennai"),
        (" cbe ", "Coimbatore"),
        ("MDU", "Madurai"),
        ("nellai", "Tirunelveli"),
        ("Tanjore", "Thanjavur"),
        ("Tiruchirappalli", "Trichy"),
        ("tiruppur", "Tirupur"),
        ("KARUR", "Karur"),
    ],
)
def test_canonicalize_town_valid(raw: str, expected: str) -> None:
    assert canonicalize_town(raw) == expected
    assert expected in CANONICAL_TERRITORIES


def test_canonicalize_town_unmapped_raises() -> None:
    with pytest.raises(ValueError, match="Unmapped town"):
        canonicalize_town("Bengaluru")


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Active", "Active"),
        ("ACTIVE", "Active"),
        ("active", "Active"),
        ("dormant", "Dormant"),
        ("Hold", "Hold"),
        ("Inactive", "Inactive"),
        ("", "Unknown"),
        ("  ", "Unknown"),
    ],
)
def test_clean_status_valid(raw: str, expected: str) -> None:
    assert clean_status(raw) == expected


def test_clean_status_unmapped_raises() -> None:
    with pytest.raises(ValueError, match="Unmapped outlet status"):
        clean_status("Suspended")


@pytest.mark.parametrize(
    "raw,expected_days,expected_cod",
    [
        ("COD", 0, True),
        ("cod", 0, True),
        ("0", 0, True),
        ("30 days", 30, False),
        ("30", 30, False),
        ("15", 15, False),
        ("", None, False),
    ],
)
def test_parse_credit_days(raw: str, expected_days: int | None, expected_cod: bool) -> None:
    days, is_cod = parse_credit_days(raw)
    assert days == expected_days
    assert is_cod is expected_cod


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("22/12/2024", "2024-12-22"),
        ("2020-11-17", "2020-11-17"),
        ("05-Jan-23", "2023-01-05"),
        ("", None),
    ],
)
def test_parse_date_iso_formats(raw: str, expected: str | None) -> None:
    assert parse_date_iso(raw) == expected


def test_parse_date_iso_invalid_raises() -> None:
    with pytest.raises(ValueError, match="Unparseable date"):
        parse_date_iso("31/02/2024")


@pytest.mark.parametrize(
    "raw,expected_phone,expected_valid",
    [
        ("6786043810", "6786043810", True),
        ("+91 88889 93434", "8888993434", True),
        ("917204082411", "7204082411", True),
        ("62215-26210", "6221526210", True),
        ("0", None, False),
        ("", None, False),
        ("5123456789", None, False),
        ("12345", None, False),
    ],
)
def test_clean_phone_variants(raw: str, expected_phone: str | None, expected_valid: bool) -> None:
    phone, valid = clean_phone(raw)
    assert phone == expected_phone
    assert valid is expected_valid


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("routine", "Routine"),
        ("Routine visit", "Routine"),
        ("followup", "Follow-up"),
        ("Follow up", "Follow-up"),
        ("Order", "Order"),
        ("Collection", "Collection"),
        ("", "Unknown"),
    ],
)
def test_clean_purpose_variants(raw: str, expected: str) -> None:
    assert clean_purpose(raw) == expected


def test_normalize_outlet_name_branch_and_blank() -> None:
    disp, norm, branch, blank = normalize_outlet_name("  Royal Enterprises - Branch ", "OA0803")
    assert disp == "Royal Enterprises - Branch"
    assert norm == "royal enterprises"
    assert branch is True
    assert blank is False

    disp2, norm2, branch2, blank2 = normalize_outlet_name("   ", "OA0999")
    assert disp2 == "Unnamed outlet OA0999"
    assert norm2 == ""
    assert branch2 is False
    assert blank2 is True


def test_haversine_m_zero_and_positive() -> None:
    assert haversine_m(13.0827, 80.2707, 13.0827, 80.2707) == 0.0
    dist = haversine_m(13.0827, 80.2707, 13.0836, 80.2707)
    assert 90.0 < dist < 110.0


# --- Integration tests: pipeline, DB, idempotency, AS_OF_MONTH, golden rows ---


@pytest.fixture(scope="module")
def built_workspace(tmp_path_factory: pytest.TempPathFactory) -> dict:
    proc = tmp_path_factory.mktemp("processed")
    rep = tmp_path_factory.mktemp("reports")
    tables = build_all(raw_dir=RAW_DIR, processed_dir=proc, reports_dir=rep, as_of_month="2026-07")
    return {"processed": proc, "reports": rep, "tables": tables}


def test_row_count_conservation(built_workspace: dict) -> None:
    t = built_workspace["tables"]
    assert len(t["outlets"]) == 820
    assert len(t["bdms"]) == 12
    assert len(t["billing"]) == 2142
    assert len(t["visits"]) == 5904
    assert len(t["outlet_metrics"]) == 820


def test_referential_integrity(built_workspace: dict) -> None:
    t = built_workspace["tables"]
    outlet_codes = set(t["outlets"]["outlet_code"])
    bdm_codes = set(t["bdms"]["bdm_code"])
    assert set(t["billing"]["outlet_code"]).issubset(outlet_codes)
    assert set(t["visits"]["outlet_code"]).issubset(outlet_codes)
    assert set(t["visits"]["bdm_code"]).issubset(bdm_codes)
    assert set(t["outlet_metrics"]["outlet_code"]) == outlet_codes


def test_idempotency(tmp_path: Path) -> None:
    proc1, rep1 = tmp_path / "p1", tmp_path / "r1"
    proc2, rep2 = tmp_path / "p2", tmp_path / "r2"
    build_all(raw_dir=RAW_DIR, processed_dir=proc1, reports_dir=rep1, as_of_month="2026-07")
    build_all(raw_dir=RAW_DIR, processed_dir=proc2, reports_dir=rep2, as_of_month="2026-07")

    for csv_file in proc1.glob("*.csv"):
        assert csv_file.read_bytes() == (proc2 / csv_file.name).read_bytes()
    assert (rep1 / "data_audit.md").read_bytes() == (rep2 / "data_audit.md").read_bytes()

    # Check SQLite table counts and contents match
    c1 = sqlite3.connect(proc1 / "app.db")
    c2 = sqlite3.connect(proc2 / "app.db")
    try:
        for tbl in ["outlets", "bdms", "billing", "visits", "outlet_metrics", "outlet_neighbours", "data_issues"]:
            r1 = c1.execute(f"SELECT * FROM {tbl}").fetchall()
            r2 = c2.execute(f"SELECT * FROM {tbl}").fetchall()
            assert r1 == r2
    finally:
        c1.close()
        c2.close()


def test_sqlite_indexes_present(built_workspace: dict) -> None:
    conn = sqlite3.connect(built_workspace["processed"] / "app.db")
    try:
        indexes = {
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        assert {
            "idx_visits_outlet",
            "idx_visits_bdm_date",
            "idx_billing_outlet_month",
        }.issubset(indexes)
    finally:
        conn.close()


def test_as_of_month_logic() -> None:
    outlets = pd.DataFrame({"outlet_code": ["O1", "O2", "O3", "O4"]})
    billing = pd.DataFrame(
        {
            "outlet_code": ["O1", "O1", "O2", "O3"],
            "month": ["2026-05", "2026-06", "2026-05", "2026-02"],
            "units": [2, 4, 1, 5],
            "value": [100, 200, 50, 500],
            "billed": [1, 1, 1, 1],
        }
    )
    m_jun = compute_outlet_metrics(outlets, billing, as_of_month="2026-06").set_index("outlet_code")
    assert m_jun.loc["O1", "billing_state"] == "Active"
    assert m_jun.loc["O1", "last_month_value"] == 200
    assert m_jun.loc["O1", "prev_month_value"] == 100
    assert m_jun.loc["O1", "mom_change_pct"] == 100.0
    assert m_jun.loc["O2", "billing_state"] == "Lapsing"
    assert m_jun.loc["O2", "mom_change_pct"] == -100.0
    assert pd.isna(m_jun.loc["O3", "mom_change_pct"])
    assert m_jun.loc["O3", "billing_state"] == "Dormant"
    assert m_jun.loc["O4", "billing_state"] == "Never billed"

    m_jul = compute_outlet_metrics(outlets, billing, as_of_month="2026-07").set_index("outlet_code")
    assert m_jul.loc["O1", "billing_state"] == "Lapsing"
    assert m_jul.loc["O1", "months_since_last_bill"] == 1


def test_golden_rows_outlets(built_workspace: dict) -> None:
    outlets = built_workspace["tables"]["outlets"].set_index("outlet_code")

    oa1 = outlets.loc["OA0001"]
    assert oa1["outlet_name"] == "Bharath Traders"
    assert oa1["town"] == "Thanjavur"
    assert oa1["onboarded_date"] == "2024-12-22"
    assert oa1["credit_days"] == 0
    assert oa1["is_cod"] == 1
    assert oa1["recorded_status"] == "Active"

    oa2 = outlets.loc["OA0002"]
    assert oa2["town"] == "Karur"
    assert oa2["onboarded_date"] == "2022-10-01"
    assert oa2["credit_days"] == 0
    assert oa2["is_cod"] == 1

    oa3 = outlets.loc["OA0003"]
    assert oa3["town"] == "Chennai"
    assert oa3["onboarded_date"] == "2020-11-17"
    assert oa3["credit_days"] == 30
    assert oa3["is_cod"] == 0
    assert oa3["recorded_status"] == "Active"

    oa4 = outlets.loc["OA0004"]
    assert oa4["town"] == "Dindigul"
    assert oa4["phone"] == "8888993434"
    assert oa4["phone_valid"] == 1


def test_golden_rows_visits(built_workspace: dict) -> None:
    visits = built_workspace["tables"]["visits"].set_index("visit_id")

    v1 = visits.loc["V00001"]
    assert v1["bdm_code"] == "BDM012"
    assert v1["outlet_code"] == "OA0152"
    assert v1["visit_date"] == "2026-05-05"
    assert v1["check_in"] == "10:31"
    assert v1["duration_mins"] == 30
    assert v1["purpose"] == "Collection"
    assert v1["no_gps_evidence"] == 1

    v2 = visits.loc["V00002"]
    assert v2["purpose"] == "Follow-up"
    assert pd.isna(v2["duration_mins"])

    v8 = visits.loc["V00008"]
    assert v8["outlet_name_filled"] == 1
    assert v8["outlet_name"] != ""
