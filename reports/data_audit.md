# BeatWise Data Audit Report

**Reference Month (`AS_OF_MONTH`):** `2026-07`

## 1. Headline Insight: Visits vs. Billing Value

- **Correlation (visits vs. 6-month billing value):** `-0.0656` (prompt sanity check: `~ -0.07`)
- **Share of visits to Never-Billed outlets:** `2,434 / 5,904` (`41.23%`; prompt sanity check: `~ 41%`)
- **Takeaway:** BDM field time is weakly negatively correlated with outlet revenue; over 41% of all logged visits go to outlets with zero billing across the entire 6-month window.

### Visits per 6-Month Billing-Value Decile (D1 = Lowest, D10 = Highest)

| Decile | Outlets | Total 6M Value (INR) | Total Visits | Avg Visits / Outlet |
|---|---:|---:|---:|---:|
| D1 | 82 | 0 | 601 | 7.33 |
| D2 | 82 | 0 | 530 | 6.46 |
| D3 | 82 | 0 | 671 | 8.18 |
| D4 | 82 | 0 | 632 | 7.71 |
| D5 | 82 | 7,125,000 | 660 | 8.05 |
| D6 | 82 | 25,603,000 | 532 | 6.49 |
| D7 | 82 | 67,659,000 | 567 | 6.91 |
| D8 | 82 | 163,994,000 | 597 | 7.28 |
| D9 | 82 | 468,495,000 | 558 | 6.80 |
| D10 | 82 | 1,267,493,000 | 556 | 6.78 |

## 2. Outlets Audit (`820` rows)

| Check | Measured | Prompt Sanity Check | Notes |
|---|---:|---:|---|
| Total outlets | 820 | 820 | No rows dropped |
| Canonical territories mapped | 12 | 12 | All rows mapped cleanly |
| Blank outlet names | 9 | ~9 | Fallback `Unnamed outlet <code>` |
| Names with `- Branch` suffix | 5 | — | Noted separately for duplicate matching |
| Missing GPS (`has_gps = 0`) | 108 | ~108 | Not imputed |
| GPS outliers (>20 km from town median or outside TN) | 0 | — | Max dist from town median: 7.94 km |
| Invalid / blank phones | 89 | — | Set to NULL (57 blank, 32 `'0'`) |
| `is_cod = 1` (`COD` or `0`) | 202 | — | Blank credit days (NULL): 108 |

### Duplicate & Shared-Location Detection (`outlet_neighbours`)

| Neighbour Type | Measured | Prompt Sanity Check | Notes |
|---|---:|---:|---|
| Identical coordinates (pairs) | 20 | 20 | Exact lat/lon match |
| Within 50m (total pairs incl. exact) | 21 | 21 | 20 exact + 1 non-exact <=50m |
| Same normalised name & town (rows involved) | 163 | ~48 | 86 pairs; includes coincidental name collisions in large towns |
| `OA0800+` outlets total / with billing / with visits | 21 / 10 / 20 | — | Kept unmerged; many are active in billing/visits |

## 3. BDMs Audit (`12` rows)

- **Total BDMs:** `12` (12 canonical territories, 1:1)
- **Invalid/blank BDM phones:** `2` (`BDM004` `'0'`, `BDM005` blank)
- **BDMs without outlets / without visits:** `0` / `0`
- **Visit rows with BDM name mismatch vs `bdms.csv`:** `0`

## 4. Billing Audit (`2,142` rows)

- **Zero-billing rows (`Units=0, Value=0`):** `41` (prompt sanity check: `41`; kept with `billed = 0`)

### Monthly Billing Summary

| Month | Total Rows | Billed Outlets (`billed=1`) | Prompt Check (Total Rows) | Total Value (INR) |
|---|---:|---:|---:|---:|
| 2026-02 | 466 | 457 | 466 | 352,684,000 |
| 2026-03 | 421 | 413 | 421 | 334,998,000 |
| 2026-04 | 362 | 356 | 362 | 358,577,000 |
| 2026-05 | 322 | 314 | 322 | 309,856,000 |
| 2026-06 | 286 | 282 | 286 | 311,511,000 |
| 2026-07 | 285 | 279 | 285 | 332,743,000 |

- **Top 10% (82 outlets) share of 6-month value:** `63.36%` (prompt sanity check: `~63%`)

- **Recorded `Inactive` but `billing_state = Active`:** `24` (prompt sanity check: `~24`)
- **All non-Active (`Inactive`/`Dormant`/`Hold`) but `billing_state = Active`:** `106`
- **Recorded `Active` but `Never billed`:** `168`

## 5. Visits Audit (`5,904` rows)

- **Date range:** `2026-05-01` to `2026-07-31` (expected `2026-05-01`..`2026-07-31`)
- **Blank `Check In` (set to NULL):** `14`
- **Blank `Duration (mins)` (set to NULL):** `811`
- **Blank `Outlet Name` filled from master:** `231`

### Visit Integrity Flags

| Flag | Measured Count | Prompt Sanity Check | Notes |
|---|---:|---:|---|
| `odd_hour` (<08:00 or >=20:00) | 31 | ~31 | |
| `sunday_visit` | 212 | — | |
| `out_of_territory` | 286 | 286 | |
| `closed_but_long` (`shop closed` & >=20m) | 183 | 183 | |
| `purpose_remark_conflict` | 174 | 89 (Order) | 89 Order + 85 Collection |
| `same_outlet_same_day` | 466 | — | |
| `same_bdm_same_minute` | 30 | 30 | |
| `outlet_never_billed` | 2434 | ~41% | 41.23% of visits |
| `no_gps_evidence` | 5904 | 5,904 | All historical visits lack GPS |

**Integrity Score Formula:** `max(0, 100 - 10 * no_gps_evidence - 15 * sum(8 behavioral flags))`. Mean score: `80.30`, median: `75.0`.

## 6. Logged Data Issues (`data_issues` table)

Total rows in `data_issues`: `1,968`

| Entity | Issue Type | Severity | Count |
|---|---|---|---:|
| bdm | invalid_or_missing_phone | low | 2 |
| billing | zero_billing_row | info | 41 |
| outlet | blank_outlet_name | medium | 9 |
| outlet | invalid_or_missing_phone | low | 89 |
| outlet | missing_gps | medium | 108 |
| outlet | status_billing_contradiction | medium | 106 |
| visit | blank_outlet_name_filled | low | 231 |
| visit | closed_but_long | high | 183 |
| visit | odd_hour | high | 31 |
| visit | out_of_territory | high | 286 |
| visit | purpose_remark_conflict | high | 174 |
| visit | same_bdm_same_minute | high | 30 |
| visit | same_outlet_same_day | medium | 466 |
| visit | sunday_visit | low | 212 |
