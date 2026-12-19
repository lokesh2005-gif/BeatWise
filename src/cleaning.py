"""Pure parsing, cleaning, and feature-engineering functions for BeatWise."""

from __future__ import annotations

import math
import re
from datetime import datetime
from typing import Iterable

import numpy as np
import pandas as pd

CANONICAL_TERRITORIES = {
    "Chennai",
    "Coimbatore",
    "Dindigul",
    "Erode",
    "Karur",
    "Madurai",
    "Salem",
    "Thanjavur",
    "Tirunelveli",
    "Tirupur",
    "Trichy",
    "Vellore",
}

TOWN_ALIASES = {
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

STATUS_MAP = {
    "active": "Active",
    "dormant": "Dormant",
    "hold": "Hold",
    "inactive": "Inactive",
    "": "Unknown",
    "unknown": "Unknown",
}

PURPOSE_MAP = {
    "routine": "Routine",
    "routine visit": "Routine",
    "new onboarding": "New onboarding",
    "follow up": "Follow-up",
    "followup": "Follow-up",
    "collection": "Collection",
    "order": "Order",
    "complaint": "Complaint",
    "stock check": "Stock check",
    "": "Unknown",
    "unknown": "Unknown",
}

# Tamil Nadu bounding box (with small margin for coastal/border towns)
TN_LAT_MIN, TN_LAT_MAX = 8.0, 13.6
TN_LON_MIN, TN_LON_MAX = 76.2, 80.4
GPS_TOWN_OUTLIER_KM = 20.0


def canonicalize_town(raw: str) -> str:
    """Map raw town/territory string to one of 12 canonical territories."""
    key = (raw or "").strip().lower()
    if key not in TOWN_ALIASES:
        raise ValueError(f"Unmapped town/territory: {raw!r}")
    return TOWN_ALIASES[key]


def clean_status(raw: str) -> str:
    """Map raw outlet status to canonical recorded_status."""
    key = (raw or "").strip().lower()
    if key not in STATUS_MAP:
        raise ValueError(f"Unmapped outlet status: {raw!r}")
    return STATUS_MAP[key]


def parse_credit_days(raw: str) -> tuple[int | None, bool]:
    """Parse credit days into (int_days_or_None, is_cod)."""
    s = (raw or "").strip()
    if not s:
        return None, False
    if s.upper() == "COD":
        return 0, True
    if s == "0":
        return 0, True
    m = re.fullmatch(r"(\d+)(?:\s*days?)?", s, flags=re.IGNORECASE)
    if not m:
        raise ValueError(f"Unparseable credit days: {raw!r}")
    days = int(m.group(1))
    return days, (days == 0)


def parse_date_iso(raw: str) -> str | None:
    """Parse dd/mm/yyyy, yyyy-mm-dd, or dd-Mon-yy into ISO YYYY-MM-DD."""
    s = (raw or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%b-%y"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Unparseable date: {raw!r}")


def clean_phone(raw: str) -> tuple[str | None, bool]:
    """Normalize Indian mobile number to 10 digits (6-9 start), else (None, False)."""
    s = (raw or "").strip()
    if not s:
        return None, False
    digits = re.sub(r"[\s\-]", "", s)
    if digits.startswith("+91"):
        digits = digits[3:]
    elif len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if re.fullmatch(r"[6-9]\d{9}", digits):
        return digits, True
    return None, False


def normalize_outlet_name(raw: str, outlet_code: str) -> tuple[str, str, bool, bool]:
    """Return (display_name, norm_key, has_branch_suffix, is_blank_name)."""
    collapsed = re.sub(r"\s+", " ", (raw or "").strip())
    if not collapsed:
        return f"Unnamed outlet {outlet_code}", "", False, True

    has_branch = bool(re.search(r"\s*-\s*branch$", collapsed, flags=re.IGNORECASE))
    base = re.sub(r"\s*-\s*branch$", "", collapsed, flags=re.IGNORECASE)
    norm = re.sub(r"[^\w\s]", "", base.lower())
    norm = re.sub(r"\s+", " ", norm).strip()
    return collapsed, norm, has_branch, False


def clean_purpose(raw: str) -> str:
    """Map raw visit purpose to canonical set."""
    key = (raw or "").strip().lower()
    if key not in PURPOSE_MAP:
        raise ValueError(f"Unmapped visit purpose: {raw!r}")
    return PURPOSE_MAP[key]


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters between two WGS84 points."""
    r = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlam = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlam / 2) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def clean_outlets(df_raw: pd.DataFrame) -> pd.DataFrame:
    """Clean outlets dataframe while preserving raw columns and flags."""
    df = df_raw.copy()
    out = pd.DataFrame()
    out["outlet_code"] = df["Outlet Code"].str.strip()

    name_parsed = [
        normalize_outlet_name(n, c) for n, c in zip(df["Outlet Name"], out["outlet_code"])
    ]
    out["outlet_name"] = [x[0] for x in name_parsed]
    out["outlet_name_raw"] = df["Outlet Name"]
    out["outlet_name_norm"] = [x[1] for x in name_parsed]
    out["has_branch_suffix"] = [int(x[2]) for x in name_parsed]
    out["is_blank_name"] = [int(x[3]) for x in name_parsed]

    out["outlet_type"] = df["Type"].str.strip()
    out["town"] = df["Town"].apply(canonicalize_town)
    out["town_raw"] = df["Town"]
    out["owner_name"] = df["Owner Name"].str.strip()

    phones = [clean_phone(p) for p in df["Phone"]]
    out["phone"] = [x[0] for x in phones]
    out["phone_raw"] = df["Phone"]
    out["phone_valid"] = [int(x[1]) for x in phones]

    out["onboarded_date"] = df["Onboarded"].apply(parse_date_iso)
    out["onboarded_raw"] = df["Onboarded"]

    credits = [parse_credit_days(c) for c in df["Credit Days"]]
    out["credit_days"] = pd.Series([x[0] for x in credits], dtype="Int64")
    out["credit_days_raw"] = df["Credit Days"]
    out["is_cod"] = [int(x[1]) for x in credits]

    out["latitude"] = pd.to_numeric(df["Latitude"].str.strip(), errors="coerce")
    out["longitude"] = pd.to_numeric(df["Longitude"].str.strip(), errors="coerce")
    out["has_gps"] = (out["latitude"].notna() & out["longitude"].notna()).astype(int)

    # Compute distance from town median coordinate
    gps_valid = out[out["has_gps"] == 1]
    medians = gps_valid.groupby("town")[["latitude", "longitude"]].median()

    dists: list[float | None] = []
    outliers: list[int] = []
    for row in out.itertuples(index=False):
        if row.has_gps == 0:
            dists.append(None)
            outliers.append(0)
        else:
            med_lat = float(medians.loc[row.town, "latitude"])
            med_lon = float(medians.loc[row.town, "longitude"])
            d_km = haversine_m(row.latitude, row.longitude, med_lat, med_lon) / 1000.0
            outside_tn = not (
                TN_LAT_MIN <= row.latitude <= TN_LAT_MAX
                and TN_LON_MIN <= row.longitude <= TN_LON_MAX
            )
            dists.append(round(d_km, 3))
            outliers.append(int(outside_tn or d_km > GPS_TOWN_OUTLIER_KM))

    out["dist_from_town_median_km"] = dists
    out["gps_outlier"] = outliers

    out["recorded_status"] = df["Status"].apply(clean_status)
    out["recorded_status_raw"] = df["Status"]

    return out.sort_values("outlet_code").reset_index(drop=True)


def clean_bdms(df_raw: pd.DataFrame) -> pd.DataFrame:
    """Clean bdms dataframe."""
    df = df_raw.copy()
    out = pd.DataFrame()
    out["bdm_code"] = df["BDM Code"].str.strip()
    out["name"] = df["Name"].str.strip()
    out["territory"] = df["Territory"].apply(canonicalize_town)
    out["territory_raw"] = df["Territory"]

    phones = [clean_phone(p) for p in df["Phone"]]
    out["phone"] = [x[0] for x in phones]
    out["phone_raw"] = df["Phone"]
    out["phone_valid"] = [int(x[1]) for x in phones]

    out["joined_date"] = df["Joined"].apply(parse_date_iso)
    return out.sort_values("bdm_code").reset_index(drop=True)


def clean_billing(df_raw: pd.DataFrame, valid_outlets: set[str]) -> pd.DataFrame:
    """Clean monthly billing dataframe and validate referential integrity."""
    df = df_raw.copy()
    out = pd.DataFrame()
    out["outlet_code"] = df["Outlet Code"].str.strip()
    missing = set(out["outlet_code"]) - valid_outlets
    if missing:
        raise ValueError(f"Billing references unknown outlets: {sorted(missing)[:5]}")

    out["month"] = df["Month"].str.strip()
    out["units"] = pd.to_numeric(df["Units"].str.strip(), errors="raise").astype(int)
    out["value"] = pd.to_numeric(df["Value"].str.strip(), errors="raise").astype(int)
    out["billed"] = ((out["units"] > 0) | (out["value"] > 0)).astype(int)
    return out.sort_values(["outlet_code", "month"]).reset_index(drop=True)


def detect_outlet_neighbours(outlets_clean: pd.DataFrame) -> pd.DataFrame:
    """Detect exact coordinate matches, <=50m pairs, and same normalized name+town pairs."""
    records: list[dict] = []

    # 1. GPS proximity (exact_coords and within_50m)
    gps_rows = (
        outlets_clean[outlets_clean["has_gps"] == 1][
            ["outlet_code", "latitude", "longitude"]
        ]
        .sort_values("outlet_code")
        .to_dict("records")
    )
    for i in range(len(gps_rows)):
        r1 = gps_rows[i]
        for j in range(i + 1, len(gps_rows)):
            r2 = gps_rows[j]
            if r1["latitude"] == r2["latitude"] and r1["longitude"] == r2["longitude"]:
                records.append(
                    {
                        "outlet_code": r1["outlet_code"],
                        "neighbour_code": r2["outlet_code"],
                        "distance_m": 0.0,
                        "reason": "exact_coords",
                    }
                )
            else:
                d = haversine_m(
                    r1["latitude"], r1["longitude"], r2["latitude"], r2["longitude"]
                )
                if d <= 50.0:
                    records.append(
                        {
                            "outlet_code": r1["outlet_code"],
                            "neighbour_code": r2["outlet_code"],
                            "distance_m": round(d, 2),
                            "reason": "within_50m",
                        }
                    )

    # 2. Same normalized name + town
    coord_lookup = {
        r["outlet_code"]: (r["latitude"], r["longitude"])
        for r in gps_rows
    }
    named = outlets_clean[outlets_clean["outlet_name_norm"] != ""].sort_values("outlet_code")
    for (_, _), grp in named.groupby(["outlet_name_norm", "town"], sort=True):
        codes = grp["outlet_code"].tolist()
        if len(codes) < 2:
            continue
        for i in range(len(codes)):
            for j in range(i + 1, len(codes)):
                c1, c2 = codes[i], codes[j]
                if c1 in coord_lookup and c2 in coord_lookup:
                    lat1, lon1 = coord_lookup[c1]
                    lat2, lon2 = coord_lookup[c2]
                    dist_m: float | None = round(haversine_m(lat1, lon1, lat2, lon2), 2)
                else:
                    dist_m = None
                records.append(
                    {
                        "outlet_code": c1,
                        "neighbour_code": c2,
                        "distance_m": dist_m,
                        "reason": "same_name_town",
                    }
                )

    if not records:
        return pd.DataFrame(
            columns=["outlet_code", "neighbour_code", "distance_m", "reason"]
        )
    return (
        pd.DataFrame(records)
        .sort_values(["reason", "outlet_code", "neighbour_code"])
        .reset_index(drop=True)
    )


def _shift_month(ym: str, delta: int) -> str:
    y, m = map(int, ym.split("-"))
    total = y * 12 + (m - 1) + delta
    ny, nm = divmod(total, 12)
    return f"{ny:04d}-{nm + 1:02d}"


def compute_outlet_metrics(
    outlets_clean: pd.DataFrame,
    billing_clean: pd.DataFrame,
    as_of_month: str = "2026-07",
) -> pd.DataFrame:
    """Compute monthly pivot and per-outlet billing metrics as of `as_of_month`."""
    window_months = [_shift_month(as_of_month, -i) for i in range(5, -1, -1)]
    prev_month = _shift_month(as_of_month, -1)
    last_3m = [_shift_month(as_of_month, -i) for i in range(2, -1, -1)]

    b_win = billing_clean[billing_clean["month"].isin(window_months)]
    val_piv = (
        b_win.pivot_table(
            index="outlet_code",
            columns="month",
            values="value",
            aggfunc="sum",
            fill_value=0,
        )
        .reindex(index=outlets_clean["outlet_code"], columns=window_months, fill_value=0)
    )
    unit_piv = (
        b_win.pivot_table(
            index="outlet_code",
            columns="month",
            values="units",
            aggfunc="sum",
            fill_value=0,
        )
        .reindex(index=outlets_clean["outlet_code"], columns=window_months, fill_value=0)
    )
    billed_piv = (
        b_win.pivot_table(
            index="outlet_code",
            columns="month",
            values="billed",
            aggfunc="max",
            fill_value=0,
        )
        .reindex(index=outlets_clean["outlet_code"], columns=window_months, fill_value=0)
    )

    rows = []
    for oc in outlets_clean["outlet_code"]:
        last_val = int(val_piv.loc[oc, as_of_month])
        prev_val = int(val_piv.loc[oc, prev_month])
        last_units = int(unit_piv.loc[oc, as_of_month])
        prev_units = int(unit_piv.loc[oc, prev_month])
        mom_pct = (
            round(((last_val - prev_val) / prev_val) * 100.0, 2)
            if prev_val > 0
            else None
        )
        avg_3m = round(float(val_piv.loc[oc, last_3m].mean()), 2)
        months_billed = int(billed_piv.loc[oc, window_months].sum())
        total_6m = int(val_piv.loc[oc, window_months].sum())

        # Months since last bill within window
        months_since: int | None = None
        for offset, m in enumerate(reversed(window_months)):
            if int(billed_piv.loc[oc, m]) == 1:
                months_since = offset
                break

        if months_since is None:
            state = "Never billed"
        elif months_since == 0:
            state = "Active"
        elif 1 <= months_since <= 3:
            state = "Lapsing"
        else:
            state = "Dormant"

        rows.append(
            {
                "outlet_code": oc,
                "as_of_month": as_of_month,
                "last_month_value": last_val,
                "prev_month_value": prev_val,
                "last_month_units": last_units,
                "prev_month_units": prev_units,
                "mom_change_pct": mom_pct,
                "avg_3m_value": avg_3m,
                "months_billed_of_6": months_billed,
                "months_since_last_bill": months_since,
                "billing_state": state,
                "total_6m_value": total_6m,
            }
        )

    metrics = pd.DataFrame(rows)
    metrics["months_since_last_bill"] = metrics["months_since_last_bill"].astype("Int64")
    metrics["value_rank_pct"] = (
        metrics["total_6m_value"].rank(method="average", pct=True).round(4)
    )
    return metrics.sort_values("outlet_code").reset_index(drop=True)


def clean_visits(
    df_raw: pd.DataFrame,
    outlets_clean: pd.DataFrame,
    bdms_clean: pd.DataFrame,
    outlet_metrics: pd.DataFrame,
) -> pd.DataFrame:
    """Clean visits dataframe and compute all integrity flags."""
    df = df_raw.copy()
    outlet_names = dict(zip(outlets_clean["outlet_code"], outlets_clean["outlet_name"]))
    outlet_towns = dict(zip(outlets_clean["outlet_code"], outlets_clean["town"]))
    bdm_terrs = dict(zip(bdms_clean["bdm_code"], bdms_clean["territory"]))
    bdm_names = dict(zip(bdms_clean["bdm_code"], bdms_clean["name"]))
    never_billed_set = set(
        outlet_metrics[outlet_metrics["billing_state"] == "Never billed"]["outlet_code"]
    )

    out = pd.DataFrame()
    out["visit_id"] = df["Visit ID"].str.strip()
    out["bdm_code"] = df["BDM Code"].str.strip()
    out["bdm_name"] = df["BDM Name"].str.strip()
    out["outlet_code"] = df["Outlet Code"].str.strip()

    missing_outlets = set(out["outlet_code"]) - set(outlet_names)
    if missing_outlets:
        raise ValueError(f"Visits reference unknown outlets: {sorted(missing_outlets)[:5]}")
    missing_bdms = set(out["bdm_code"]) - set(bdm_terrs)
    if missing_bdms:
        raise ValueError(f"Visits reference unknown BDMs: {sorted(missing_bdms)[:5]}")

    # Check BDM name consistency
    out["bdm_name_mismatch"] = (
        out["bdm_code"].map(bdm_names) != out["bdm_name"]
    ).astype(int)

    raw_oname = df["Outlet Name"].str.strip()
    out["outlet_name_raw"] = df["Outlet Name"]
    out["outlet_name_filled"] = (raw_oname == "").astype(int)
    out["outlet_name"] = np.where(
        raw_oname == "", out["outlet_code"].map(outlet_names), raw_oname
    )

    out["visit_date"] = df["Visit Date"].apply(parse_date_iso)
    out["visit_date_raw"] = df["Visit Date"]

    ci = df["Check In"].str.strip()
    out["check_in"] = ci.replace("", None)
    out["duration_mins"] = pd.to_numeric(
        df["Duration (mins)"].str.strip(), errors="coerce"
    ).astype("Int64")

    out["purpose"] = df["Purpose"].apply(clean_purpose)
    out["purpose_raw"] = df["Purpose"]
    out["remarks"] = df["Remarks"].str.strip()

    # Flags
    ci_hour = pd.to_numeric(ci.str.split(":").str[0], errors="coerce")
    out["odd_hour"] = ((ci_hour < 8) | (ci_hour >= 20)).fillna(False).astype(int)

    vdt = pd.to_datetime(out["visit_date"])
    out["sunday_visit"] = (vdt.dt.dayofweek == 6).astype(int)

    out["out_of_territory"] = (
        out["outlet_code"].map(outlet_towns) != out["bdm_code"].map(bdm_terrs)
    ).astype(int)

    rem_lower = out["remarks"].str.lower()
    out["closed_but_long"] = (
        (rem_lower == "shop closed") & (out["duration_mins"].fillna(-1) >= 20)
    ).astype(int)

    out["purpose_remark_conflict"] = (
        out["purpose"].isin(["Order", "Collection"])
        & rem_lower.isin(["shop closed", "owner not available"])
    ).astype(int)

    out["same_outlet_same_day"] = out.duplicated(
        subset=["outlet_code", "visit_date"], keep=False
    ).astype(int)

    has_ci = out["check_in"].notna()
    same_min = pd.Series(False, index=out.index)
    same_min.loc[has_ci] = out.loc[has_ci].duplicated(
        subset=["bdm_code", "visit_date", "check_in"], keep=False
    )
    out["same_bdm_same_minute"] = same_min.astype(int)

    out["outlet_never_billed"] = out["outlet_code"].isin(never_billed_set).astype(int)
    out["no_gps_evidence"] = 1

    behavioral_flags = [
        "odd_hour",
        "sunday_visit",
        "out_of_territory",
        "closed_but_long",
        "purpose_remark_conflict",
        "same_outlet_same_day",
        "same_bdm_same_minute",
        "outlet_never_billed",
    ]
    out["flag_count"] = out[behavioral_flags + ["no_gps_evidence"]].sum(axis=1)
    # 100 base - 10 for missing GPS evidence - 15 per behavioral/data flag (clamped 0..100)
    behavioral_sum = out[behavioral_flags].sum(axis=1)
    out["integrity_score"] = (100 - 10 * out["no_gps_evidence"] - 15 * behavioral_sum).clip(
        lower=0, upper=100
    )

    return out.sort_values("visit_id").reset_index(drop=True)


def build_data_issues(
    outlets_clean: pd.DataFrame,
    bdms_clean: pd.DataFrame,
    billing_clean: pd.DataFrame,
    visits_clean: pd.DataFrame,
    outlet_metrics: pd.DataFrame,
) -> pd.DataFrame:
    """Build traceable data_issues log across all entities."""
    issues: list[dict] = []

    for r in outlets_clean.itertuples(index=False):
        if r.is_blank_name:
            issues.append(
                {
                    "entity": "outlet",
                    "entity_id": r.outlet_code,
                    "issue_type": "blank_outlet_name",
                    "detail": f"Blank outlet name replaced with {r.outlet_name!r}",
                    "severity": "medium",
                }
            )
        if not r.phone_valid:
            issues.append(
                {
                    "entity": "outlet",
                    "entity_id": r.outlet_code,
                    "issue_type": "invalid_or_missing_phone",
                    "detail": f"Raw phone={r.phone_raw!r} set to NULL",
                    "severity": "low",
                }
            )
        if not r.has_gps:
            issues.append(
                {
                    "entity": "outlet",
                    "entity_id": r.outlet_code,
                    "issue_type": "missing_gps",
                    "detail": "Latitude/Longitude missing; not imputed",
                    "severity": "medium",
                }
            )
        if r.gps_outlier:
            issues.append(
                {
                    "entity": "outlet",
                    "entity_id": r.outlet_code,
                    "issue_type": "gps_outlier",
                    "detail": f"Coordinate ({r.latitude}, {r.longitude}) is {r.dist_from_town_median_km} km from {r.town} median",
                    "severity": "high",
                }
            )

    # Status vs billing contradiction
    merged = outlets_clean[["outlet_code", "recorded_status"]].merge(
        outlet_metrics[["outlet_code", "billing_state"]], on="outlet_code"
    )
    for r in merged.itertuples(index=False):
        if r.recorded_status in ("Inactive", "Dormant", "Hold") and r.billing_state == "Active":
            issues.append(
                {
                    "entity": "outlet",
                    "entity_id": r.outlet_code,
                    "issue_type": "status_billing_contradiction",
                    "detail": f"recorded_status={r.recorded_status} but billing_state=Active",
                    "severity": "medium",
                }
            )

    for r in bdms_clean.itertuples(index=False):
        if not r.phone_valid:
            issues.append(
                {
                    "entity": "bdm",
                    "entity_id": r.bdm_code,
                    "issue_type": "invalid_or_missing_phone",
                    "detail": f"Raw phone={r.phone_raw!r} set to NULL",
                    "severity": "low",
                }
            )

    for r in billing_clean[billing_clean["billed"] == 0].itertuples(index=False):
        issues.append(
            {
                "entity": "billing",
                "entity_id": f"{r.outlet_code}:{r.month}",
                "issue_type": "zero_billing_row",
                "detail": "Units=0 and Value=0; kept with billed=0",
                "severity": "info",
            }
        )

    visit_flag_types = [
        ("odd_hour", "high", "Check-in before 08:00 or at/after 20:00"),
        ("out_of_territory", "high", "Outlet town differs from BDM territory"),
        ("closed_but_long", "high", "Remarks='shop closed' with duration >= 20 mins"),
        ("purpose_remark_conflict", "high", "Order/Collection purpose conflicts with closed/unavailable remark"),
        ("same_bdm_same_minute", "high", "Same BDM logged multiple visits at exact same date and minute"),
        ("same_outlet_same_day", "medium", "Multiple visits to same outlet on same date"),
        ("sunday_visit", "low", "Visit logged on Sunday"),
    ]
    for r in visits_clean.itertuples(index=False):
        if r.outlet_name_filled:
            issues.append(
                {
                    "entity": "visit",
                    "entity_id": r.visit_id,
                    "issue_type": "blank_outlet_name_filled",
                    "detail": f"Filled blank Outlet Name from master: {r.outlet_name!r}",
                    "severity": "low",
                }
            )
        for col, sev, desc in visit_flag_types:
            if getattr(r, col) == 1:
                issues.append(
                    {
                        "entity": "visit",
                        "entity_id": r.visit_id,
                        "issue_type": col,
                        "detail": desc,
                        "severity": sev,
                    }
                )

    if not issues:
        return pd.DataFrame(columns=["entity", "entity_id", "issue_type", "detail", "severity"])
    return (
        pd.DataFrame(issues)
        .sort_values(["entity", "entity_id", "issue_type"])
        .reset_index(drop=True)
    )
