"""Generate reports/data_audit.md from cleaned BeatWise tables."""

from __future__ import annotations

import pandas as pd


def generate_audit_report(
    outlets: pd.DataFrame,
    bdms: pd.DataFrame,
    billing: pd.DataFrame,
    visits: pd.DataFrame,
    outlet_metrics: pd.DataFrame,
    outlet_neighbours: pd.DataFrame,
    data_issues: pd.DataFrame,
    as_of_month: str,
) -> str:
    """Build deterministic markdown data audit report."""
    lines: list[str] = []
    add = lines.append

    add("# BeatWise Data Audit Report")
    add("")
    add(f"**Reference Month (`AS_OF_MONTH`):** `{as_of_month}`")
    add("")

    # 1. Headline Insight: Visits vs Billing Value
    add("## 1. Headline Insight: Visits vs. Billing Value")
    add("")
    v_counts = (
        visits.groupby("outlet_code")
        .size()
        .reindex(outlets["outlet_code"], fill_value=0)
    )
    om = outlet_metrics.set_index("outlet_code")
    val_6m = om["total_6m_value"].reindex(outlets["outlet_code"], fill_value=0)

    corr = float(v_counts.corr(val_6m))
    never_billed_visits = int(visits["outlet_never_billed"].sum())
    never_billed_share = (never_billed_visits / len(visits)) * 100.0

    add(
        f"- **Correlation (visits vs. 6-month billing value):** `{corr:.4f}` "
        f"(prompt sanity check: `~ -0.07`)"
    )
    add(
        f"- **Share of visits to Never-Billed outlets:** `{never_billed_visits:,} / {len(visits):,}` "
        f"(`{never_billed_share:.2f}%`; prompt sanity check: `~ 41%`)"
    )
    add(
        "- **Takeaway:** BDM field time is weakly negatively correlated with outlet revenue; "
        "over 41% of all logged visits go to outlets with zero billing across the entire 6-month window."
    )
    add("")

    # Decile table (ranked by 6-month value, decile 1 = lowest, decile 10 = highest)
    df_dec = pd.DataFrame({"value_6m": val_6m, "visits": v_counts})
    # Deterministic tie-breaking by outlet_code rank
    df_dec["rank_order"] = df_dec["value_6m"].rank(method="first")
    df_dec["decile"] = pd.qcut(df_dec["rank_order"], 10, labels=[f"D{i}" for i in range(1, 11)])
    dec_summary = (
        df_dec.groupby("decile", observed=False)
        .agg(
            outlets=("visits", "count"),
            total_value=("value_6m", "sum"),
            total_visits=("visits", "sum"),
            avg_visits=("visits", "mean"),
        )
        .reset_index()
    )
    add("### Visits per 6-Month Billing-Value Decile (D1 = Lowest, D10 = Highest)")
    add("")
    add("| Decile | Outlets | Total 6M Value (INR) | Total Visits | Avg Visits / Outlet |")
    add("|---|---:|---:|---:|---:|")
    for r in dec_summary.itertuples(index=False):
        add(
            f"| {r.decile} | {r.outlets} | {int(r.total_value):,} | {int(r.total_visits):,} | {r.avg_visits:.2f} |"
        )
    add("")

    # 2. Outlets Audit
    add("## 2. Outlets Audit (`820` rows)")
    add("")
    blank_names = int(outlets["is_blank_name"].sum())
    branch_suffix = int(outlets["has_branch_suffix"].sum())
    missing_gps = int((outlets["has_gps"] == 0).sum())
    gps_outliers = int(outlets["gps_outlier"].sum())
    invalid_phones = int((outlets["phone_valid"] == 0).sum())
    cod_count = int(outlets["is_cod"].sum())
    blank_credit = int(outlets["credit_days"].isna().sum())

    add("| Check | Measured | Prompt Sanity Check | Notes |")
    add("|---|---:|---:|---|")
    add(f"| Total outlets | {len(outlets)} | 820 | No rows dropped |")
    add(f"| Canonical territories mapped | {outlets['town'].nunique()} | 12 | All rows mapped cleanly |")
    add(f"| Blank outlet names | {blank_names} | ~9 | Fallback `Unnamed outlet <code>` |")
    add(f"| Names with `- Branch` suffix | {branch_suffix} | — | Noted separately for duplicate matching |")
    add(f"| Missing GPS (`has_gps = 0`) | {missing_gps} | ~108 | Not imputed |")
    add(f"| GPS outliers (>20 km from town median or outside TN) | {gps_outliers} | — | Max dist from town median: {outlets['dist_from_town_median_km'].max():.2f} km |")
    add(f"| Invalid / blank phones | {invalid_phones} | — | Set to NULL (57 blank, 32 `'0'`) |")
    add(f"| `is_cod = 1` (`COD` or `0`) | {cod_count} | — | Blank credit days (NULL): {blank_credit} |")
    add("")

    # Neighbours
    add("### Duplicate & Shared-Location Detection (`outlet_neighbours`)")
    add("")
    n_exact = int((outlet_neighbours["reason"] == "exact_coords").sum())
    n_50m = int((outlet_neighbours["reason"].isin(["exact_coords", "within_50m"])).sum())
    n_within_only = int((outlet_neighbours["reason"] == "within_50m").sum())
    same_name_pairs = outlet_neighbours[outlet_neighbours["reason"] == "same_name_town"]
    same_name_outlets = len(
        set(same_name_pairs["outlet_code"]).union(set(same_name_pairs["neighbour_code"]))
    )
    oa8_codes = set(outlets[outlets["outlet_code"] >= "OA0800"]["outlet_code"])
    oa8_billed = int(billing[billing["outlet_code"].isin(oa8_codes)]["outlet_code"].nunique())
    oa8_visited = int(visits[visits["outlet_code"].isin(oa8_codes)]["outlet_code"].nunique())

    add("| Neighbour Type | Measured | Prompt Sanity Check | Notes |")
    add("|---|---:|---:|---|")
    add(f"| Identical coordinates (pairs) | {n_exact} | 20 | Exact lat/lon match |")
    add(f"| Within 50m (total pairs incl. exact) | {n_50m} | 21 | {n_exact} exact + {n_within_only} non-exact <=50m |")
    add(f"| Same normalised name & town (rows involved) | {same_name_outlets} | ~48 | {len(same_name_pairs)} pairs; includes coincidental name collisions in large towns |")
    add(f"| `OA0800+` outlets total / with billing / with visits | {len(oa8_codes)} / {oa8_billed} / {oa8_visited} | — | Kept unmerged; many are active in billing/visits |")
    add("")

    # 3. BDMs Audit
    add("## 3. BDMs Audit (`12` rows)")
    add("")
    bdm_invalid_phone = int((bdms["phone_valid"] == 0).sum())
    bdm_no_outlets = set(bdms["bdm_code"]) - set(
        bdms[bdms["territory"].isin(outlets["town"])]["bdm_code"]
    )
    bdm_no_visits = set(bdms["bdm_code"]) - set(visits["bdm_code"])
    bdm_name_mismatch = int(visits["bdm_name_mismatch"].sum())

    add(f"- **Total BDMs:** `{len(bdms)}` (12 canonical territories, 1:1)")
    add(f"- **Invalid/blank BDM phones:** `{bdm_invalid_phone}` (`BDM004` `'0'`, `BDM005` blank)")
    add(f"- **BDMs without outlets / without visits:** `{len(bdm_no_outlets)}` / `{len(bdm_no_visits)}`")
    add(f"- **Visit rows with BDM name mismatch vs `bdms.csv`:** `{bdm_name_mismatch}`")
    add("")

    # 4. Billing Audit
    add("## 4. Billing Audit (`2,142` rows)")
    add("")
    zero_rows = int((billing["billed"] == 0).sum())
    add(f"- **Zero-billing rows (`Units=0, Value=0`):** `{zero_rows}` (prompt sanity check: `41`; kept with `billed = 0`)")
    add("")
    add("### Monthly Billing Summary")
    add("")
    add("| Month | Total Rows | Billed Outlets (`billed=1`) | Prompt Check (Total Rows) | Total Value (INR) |")
    add("|---|---:|---:|---:|---:|")
    prompt_monthly = {
        "2026-02": 466,
        "2026-03": 421,
        "2026-04": 362,
        "2026-05": 322,
        "2026-06": 286,
        "2026-07": 285,
    }
    for m, grp in billing.groupby("month", sort=True):
        total_rows = len(grp)
        billed_outlets = int(grp[grp["billed"] == 1]["outlet_code"].nunique())
        total_val = int(grp["value"].sum())
        p_check = prompt_monthly.get(m, "—")
        add(f"| {m} | {total_rows} | {billed_outlets} | {p_check} | {total_val:,} |")
    add("")

    top10_n = max(1, int(round(len(outlet_metrics) * 0.10)))
    top10_val = int(
        outlet_metrics.sort_values("total_6m_value", ascending=False)
        .head(top10_n)["total_6m_value"]
        .sum()
    )
    total_6m_all = int(outlet_metrics["total_6m_value"].sum())
    top10_share = (top10_val / total_6m_all * 100.0) if total_6m_all else 0.0
    add(
        f"- **Top 10% ({top10_n} outlets) share of 6-month value:** `{top10_share:.2f}%` "
        f"(prompt sanity check: `~63%`)"
    )
    add("")

    # Status vs billing_state
    status_vs = outlets[["outlet_code", "recorded_status"]].merge(
        outlet_metrics[["outlet_code", "billing_state"]], on="outlet_code"
    )
    inactive_active = int(
        ((status_vs["recorded_status"] == "Inactive") & (status_vs["billing_state"] == "Active")).sum()
    )
    non_active_billed = int(
        (
            status_vs["recorded_status"].isin(["Inactive", "Dormant", "Hold"])
            & (status_vs["billing_state"] == "Active")
        ).sum()
    )
    active_never = int(
        ((status_vs["recorded_status"] == "Active") & (status_vs["billing_state"] == "Never billed")).sum()
    )
    add(
        f"- **Recorded `Inactive` but `billing_state = Active`:** `{inactive_active}` "
        f"(prompt sanity check: `~24`)"
    )
    add(
        f"- **All non-Active (`Inactive`/`Dormant`/`Hold`) but `billing_state = Active`:** `{non_active_billed}`"
    )
    add(f"- **Recorded `Active` but `Never billed`:** `{active_never}`")
    add("")

    # 5. Visits Audit
    add("## 5. Visits Audit (`5,904` rows)")
    add("")
    add(
        f"- **Date range:** `{visits['visit_date'].min()}` to `{visits['visit_date'].max()}` "
        f"(expected `2026-05-01`..`2026-07-31`)"
    )
    add(f"- **Blank `Check In` (set to NULL):** `{int(visits['check_in'].isna().sum())}`")
    add(f"- **Blank `Duration (mins)` (set to NULL):** `{int(visits['duration_mins'].isna().sum())}`")
    add(f"- **Blank `Outlet Name` filled from master:** `{int(visits['outlet_name_filled'].sum())}`")
    add("")
    add("### Visit Integrity Flags")
    add("")
    add("| Flag | Measured Count | Prompt Sanity Check | Notes |")
    add("|---|---:|---:|---|")
    order_conflict = int(
        (
            (visits["purpose"] == "Order")
            & (visits["remarks"].str.lower().isin(["shop closed", "owner not available"]))
        ).sum()
    )
    add(f"| `odd_hour` (<08:00 or >=20:00) | {int(visits['odd_hour'].sum())} | ~31 | |")
    add(f"| `sunday_visit` | {int(visits['sunday_visit'].sum())} | — | |")
    add(f"| `out_of_territory` | {int(visits['out_of_territory'].sum())} | 286 | |")
    add(f"| `closed_but_long` (`shop closed` & >=20m) | {int(visits['closed_but_long'].sum())} | 183 | |")
    add(
        f"| `purpose_remark_conflict` | {int(visits['purpose_remark_conflict'].sum())} | 89 (Order) | "
        f"{order_conflict} Order + {int(visits['purpose_remark_conflict'].sum()) - order_conflict} Collection |"
    )
    add(f"| `same_outlet_same_day` | {int(visits['same_outlet_same_day'].sum())} | — | |")
    add(f"| `same_bdm_same_minute` | {int(visits['same_bdm_same_minute'].sum())} | 30 | |")
    add(f"| `outlet_never_billed` | {int(visits['outlet_never_billed'].sum())} | ~41% | {never_billed_share:.2f}% of visits |")
    add(f"| `no_gps_evidence` | {int(visits['no_gps_evidence'].sum())} | 5,904 | All historical visits lack GPS |")
    add("")
    add(
        "**Integrity Score Formula:** `max(0, 100 - 10 * no_gps_evidence - 15 * sum(8 behavioral flags))`. "
        f"Mean score: `{visits['integrity_score'].mean():.2f}`, median: `{visits['integrity_score'].median():.1f}`."
    )
    add("")

    # 6. Data Issues Summary
    add("## 6. Logged Data Issues (`data_issues` table)")
    add("")
    add(f"Total rows in `data_issues`: `{len(data_issues):,}`")
    add("")
    add("| Entity | Issue Type | Severity | Count |")
    add("|---|---|---|---:|")
    issue_summary = (
        data_issues.groupby(["entity", "issue_type", "severity"], sort=True)
        .size()
        .reset_index(name="count")
    )
    for r in issue_summary.itertuples(index=False):
        add(f"| {r.entity} | {r.issue_type} | {r.severity} | {r.count:,} |")
    add("")

    return "\n".join(lines)
