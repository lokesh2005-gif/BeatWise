"""Independent verification of all headline & per-outlet numbers directly from data/raw/*.csv.

Deliberately imports NOTHING from src/ to serve as an independent oracle against data/processed/app.db.
"""

from __future__ import annotations

import random
import sqlite3
import sys
from pathlib import Path

import pandas as pd

RAW_DIR = Path("data/raw")
DB_PATH = Path("data/processed/app.db")

TOWN_MAP = {
    "chennai": "Chennai",
    "madras": "Chennai",
    "coimbatore": "Coimbatore",
    "cbe": "Coimbatore",
    "dindigul": "Dindigul",
    "erode": "Erode",
    "karur": "Karur",
    "madurai": "Madurai",
    "mdu": "Madurai",
    "salem": "Salem",
    "thanjavur": "Thanjavur",
    "tanjore": "Thanjavur",
    "tirunelveli": "Tirunelveli",
    "nellai": "Tirunelveli",
    "tirupur": "Tirupur",
    "tiruppur": "Tirupur",
    "trichy": "Trichy",
    "tiruchirappalli": "Trichy",
    "vellore": "Vellore",
}


def main() -> int:
    outlets_raw = pd.read_csv(RAW_DIR / "outlets.csv", dtype=str, keep_default_na=False)
    bdms_raw = pd.read_csv(RAW_DIR / "bdms.csv", dtype=str, keep_default_na=False)
    billing_raw = pd.read_csv(RAW_DIR / "billing-monthly.csv", dtype=str, keep_default_na=False)
    visits_raw = pd.read_csv(RAW_DIR / "visit-log.csv", dtype=str, keep_default_na=False)

    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row

    checks: list[tuple[str, object, object]] = []

    def add(name: str, indep: object, app_val: object) -> None:
        checks.append((name, indep, app_val))

    # 1. Row counts & unique outlets
    add("outlets row count", len(outlets_raw), conn.execute("SELECT COUNT(*) FROM outlets").fetchone()[0])
    add("bdms row count", len(bdms_raw), conn.execute("SELECT COUNT(*) FROM bdms").fetchone()[0])
    add("billing row count", len(billing_raw), conn.execute("SELECT COUNT(*) FROM billing").fetchone()[0])
    add("visits row count", len(visits_raw), conn.execute("SELECT COUNT(*) FROM visits").fetchone()[0])
    add(
        "unique outlets",
        int(outlets_raw["Outlet Code"].str.strip().nunique()),
        conn.execute("SELECT COUNT(DISTINCT outlet_code) FROM outlets").fetchone()[0],
    )
    add(
        "outlets with >=1 billing row",
        int(billing_raw["Outlet Code"].str.strip().nunique()),
        conn.execute("SELECT COUNT(DISTINCT outlet_code) FROM billing").fetchone()[0],
    )

    # 2. Monthly billing counts & values
    billing_raw["units_i"] = billing_raw["Units"].astype(int)
    billing_raw["val_i"] = billing_raw["Value"].astype(int)
    billing_raw["billed_i"] = ((billing_raw["units_i"] > 0) | (billing_raw["val_i"] > 0)).astype(int)
    for m in ("2026-02", "2026-03", "2026-04", "2026-05", "2026-06", "2026-07"):
        sub = billing_raw[billing_raw["Month"] == m]
        ind_billed = int(sub[sub["billed_i"] == 1]["Outlet Code"].nunique())
        app_billed = conn.execute(
            "SELECT COUNT(DISTINCT outlet_code) FROM billing WHERE month=? AND billed=1", (m,)
        ).fetchone()[0]
        add(f"billed outlets {m}", ind_billed, app_billed)

        ind_val = int(sub["val_i"].sum())
        app_val = conn.execute("SELECT COALESCE(SUM(value),0) FROM billing WHERE month=?", (m,)).fetchone()[0]
        add(f"total billing value {m}", ind_val, app_val)

    # 3. Top 10% share of 6m value
    all_codes = outlets_raw["Outlet Code"].str.strip().tolist()
    val_by_outlet = billing_raw.groupby("Outlet Code")["val_i"].sum().reindex(all_codes, fill_value=0)
    top10_n = int(round(len(all_codes) * 0.10))
    ind_top10_share = round(
        float(val_by_outlet.sort_values(ascending=False).head(top10_n).sum() / val_by_outlet.sum() * 100.0), 2
    )
    app_top10_val = conn.execute(
        "SELECT SUM(total_6m_value) FROM (SELECT total_6m_value FROM outlet_metrics ORDER BY total_6m_value DESC LIMIT ?)",
        (top10_n,),
    ).fetchone()[0]
    app_all_val = conn.execute("SELECT SUM(total_6m_value) FROM outlet_metrics").fetchone()[0]
    app_top10_share = round(float(app_top10_val / app_all_val * 100.0), 2)
    add("top 10% share of 6m value (%)", ind_top10_share, app_top10_share)

    # 4. Visits per month, outlets visited, never-billed share, correlation
    def parse_vdate(s: str) -> str:
        if "/" in s:
            d, m, y = s.split("/")
            return f"{y}-{m}-{d}"
        return s

    visits_raw["vdate_iso"] = visits_raw["Visit Date"].str.strip().apply(parse_vdate)
    visits_raw["vmonth"] = visits_raw["vdate_iso"].str.slice(0, 7)
    for m in ("2026-05", "2026-06", "2026-07"):
        add(
            f"visits in {m}",
            int((visits_raw["vmonth"] == m).sum()),
            conn.execute("SELECT COUNT(*) FROM visits WHERE substr(visit_date,1,7)=?", (m,)).fetchone()[0],
        )
    add(
        "unique outlets visited",
        int(visits_raw["Outlet Code"].str.strip().nunique()),
        conn.execute("SELECT COUNT(DISTINCT outlet_code) FROM visits").fetchone()[0],
    )

    billed_outlets_set = set(billing_raw[billing_raw["billed_i"] == 1]["Outlet Code"].str.strip())
    never_billed_set = set(all_codes) - billed_outlets_set
    ind_never_visits = int(visits_raw["Outlet Code"].str.strip().isin(never_billed_set).sum())
    app_never_visits = conn.execute("SELECT SUM(outlet_never_billed) FROM visits").fetchone()[0]
    add("visits to never-billed outlets", ind_never_visits, app_never_visits)
    add(
        "never-billed visit share (%)",
        round(ind_never_visits / len(visits_raw) * 100.0, 2),
        round(app_never_visits / conn.execute("SELECT COUNT(*) FROM visits").fetchone()[0] * 100.0, 2),
    )

    v_counts = visits_raw["Outlet Code"].str.strip().value_counts().reindex(all_codes, fill_value=0)
    ind_corr = round(float(v_counts.corr(val_by_outlet)), 4)
    app_v_rows = dict(conn.execute("SELECT outlet_code, COUNT(*) FROM visits GROUP BY outlet_code").fetchall())
    app_m_rows = dict(conn.execute("SELECT outlet_code, total_6m_value FROM outlet_metrics").fetchall())
    app_corr = round(
        float(pd.Series([app_v_rows.get(c, 0) for c in all_codes]).corr(pd.Series([app_m_rows[c] for c in all_codes]))),
        4,
    )
    add("visits vs 6m value correlation", ind_corr, app_corr)

    # 5. Integrity & master-data counts
    outlet_town = dict(
        zip(
            outlets_raw["Outlet Code"].str.strip(),
            outlets_raw["Town"].str.strip().str.lower().map(TOWN_MAP),
        )
    )
    bdm_terr = dict(
        zip(
            bdms_raw["BDM Code"].str.strip(),
            bdms_raw["Territory"].str.strip().str.lower().map(TOWN_MAP),
        )
    )
    ind_oot = int(
        (
            visits_raw["Outlet Code"].str.strip().map(outlet_town) != visits_raw["BDM Code"].str.strip().map(bdm_terr)
        ).sum()
    )
    add("out_of_territory visits", ind_oot, conn.execute("SELECT SUM(out_of_territory) FROM visits").fetchone()[0])

    ci_hour = pd.to_numeric(visits_raw["Check In"].str.strip().str.split(":").str[0], errors="coerce")
    ind_odd = int(((ci_hour < 8) | (ci_hour >= 20)).fillna(False).sum())
    add("odd_hour visits", ind_odd, conn.execute("SELECT SUM(odd_hour) FROM visits").fetchone()[0])

    ind_sun = int((pd.to_datetime(visits_raw["vdate_iso"]).dt.dayofweek == 6).sum())
    add("sunday_visit visits", ind_sun, conn.execute("SELECT SUM(sunday_visit) FROM visits").fetchone()[0])

    dur = pd.to_numeric(visits_raw["Duration (mins)"].str.strip(), errors="coerce")
    rem_low = visits_raw["Remarks"].str.strip().str.lower()
    ind_cbl = int(((rem_low == "shop closed") & (dur >= 20)).sum())
    add("closed_but_long visits", ind_cbl, conn.execute("SELECT SUM(closed_but_long) FROM visits").fetchone()[0])

    purp_low = visits_raw["Purpose"].str.strip().str.lower()
    ind_ord_conf = int(((purp_low == "order") & rem_low.isin(["shop closed", "owner not available"])).sum())
    app_ord_conf = conn.execute(
        "SELECT COUNT(*) FROM visits WHERE purpose='Order' AND purpose_remark_conflict=1"
    ).fetchone()[0]
    add("Order with closed/unavailable", ind_ord_conf, app_ord_conf)

    ind_no_gps = int(((outlets_raw["Latitude"].str.strip() == "") | (outlets_raw["Longitude"].str.strip() == "")).sum())
    add("outlets with no GPS", ind_no_gps, conn.execute("SELECT COUNT(*) FROM outlets WHERE has_gps=0").fetchone()[0])

    gps_df = outlets_raw[
        (outlets_raw["Latitude"].str.strip() != "") & (outlets_raw["Longitude"].str.strip() != "")
    ].copy()
    gps_df["lat_f"] = gps_df["Latitude"].astype(float)
    gps_df["lon_f"] = gps_df["Longitude"].astype(float)
    coord_groups = gps_df.groupby(["lat_f", "lon_f"]).size()
    ind_exact_pairs = int(sum(n * (n - 1) // 2 for n in coord_groups if n > 1))
    app_exact_pairs = conn.execute("SELECT COUNT(*) FROM outlet_neighbours WHERE reason='exact_coords'").fetchone()[0]
    add("identical coordinate pairs", ind_exact_pairs, app_exact_pairs)

    # 6. Per-outlet checks: 10 random (seed=42) + 5 hand-picked edge cases
    rng = random.Random(42)
    sample_codes = sorted(rng.sample(all_codes, 10)) + ["OA0001", "OA0002", "OA0815", "OA0676", "OA0099"]
    for oc in sample_codes:
        ob = billing_raw[billing_raw["Outlet Code"].str.strip() == oc]
        by_m = dict(zip(ob["Month"], ob["val_i"]))
        billed_m = set(ob[ob["billed_i"] == 1]["Month"])
        ind_last = int(by_m.get("2026-07", 0))
        ind_prev = int(by_m.get("2026-06", 0))
        ind_mom = round((ind_last - ind_prev) / ind_prev * 100.0, 2) if ind_prev > 0 else None
        ind_mb = len(billed_m)
        if not billed_m:
            ind_state = "Never billed"
        elif "2026-07" in billed_m:
            ind_state = "Active"
        elif billed_m & {"2026-04", "2026-05", "2026-06"}:
            ind_state = "Lapsing"
        else:
            ind_state = "Dormant"

        row = conn.execute("SELECT * FROM outlet_metrics WHERE outlet_code=?", (oc,)).fetchone()
        add(f"{oc} last_month_value", ind_last, row["last_month_value"])
        add(f"{oc} prev_month_value", ind_prev, row["prev_month_value"])
        add(f"{oc} mom_change_pct", ind_mom, row["mom_change_pct"])
        add(f"{oc} billing_state", ind_state, row["billing_state"])
        add(f"{oc} months_billed_of_6", ind_mb, row["months_billed_of_6"])

    conn.close()

    mismatches = 0
    print(f"{'Metric':<40} | {'Independent':>14} | {'App/DB':>14} | Match")
    print("-" * 82)
    for name, ind, app_v in checks:
        ok = ind == app_v
        if not ok:
            mismatches += 1
        print(f"{name:<40} | {str(ind):>14} | {str(app_v):>14} | {'YES' if ok else 'NO'}")

    print(f"\nTotal checks: {len(checks)}, Mismatches: {mismatches}")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
