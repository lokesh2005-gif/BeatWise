# AI Usage Notes (Phase 1: Setup, Audit & Cleaning Pipeline)

## What Was Done
- Profiled all four raw CSVs (`outlets.csv`, `bdms.csv`, `billing-monthly.csv`, `visit-log.csv`) with `dtype=str` before writing any cleaning code.
- Scaffolded the repository (`src/`, `scripts/`, `tests/`, `reports/`, `data/raw/`, `data/processed/`, `Makefile`, `requirements.txt`, `.gitignore`, `README.md`).
- Implemented pure, unit-testable cleaning and metric functions in `src/cleaning.py`, audit report generation in `src/audit.py`, and an idempotent SQLite/CSV/Markdown builder in `scripts/build_db.py`.
- Wrote 55 pytest cases in `tests/test_cleaning.py` covering parsers, idempotency, row-count conservation, referential integrity, `AS_OF_MONTH` logic, and golden rows.

## Discrepancies & Corrections Encountered
1. **Monthly billed-outlet counts (`466, 421, 362, 322, 286, 285` vs. `457, 413, 356, 314, 282, 279`)**:
   - *Initial observation*: Filtering `billing` to `billed == 1` gave slightly lower monthly outlet counts than the prompt's sanity check.
   - *Resolution*: Checking the 41 `Units=0, Value=0` rows by month showed differences of `9, 8, 6, 8, 4, 6` (summing to 41). The prompt's figures are total rows per month in `billing-monthly.csv` including zero-billing rows. Both counts are now reported side-by-side in `reports/data_audit.md`.
2. **Same normalized name & town (`163` rows involved vs. `~48`)**:
   - *Initial observation*: Grouping by `(outlet_name_norm, town)` yielded 163 rows (86 pairs), notably higher than `~48`.
   - *Resolution*: Inspecting the matches showed coincidental name collisions on common retail names (e.g., "Bharath Traders", "Sri Krishna Communications") in large towns like Chennai and Coimbatore, in addition to the intentional `OA0800+` duplicates/branches. All pairs are preserved in `outlet_neighbours` and the discrepancy is documented.
3. **Test assertion bug in `test_as_of_month_logic`**:
   - *Initial mistake*: Asserted `pd.isna(mom_change_pct)` for an outlet with `prev_month_value = 50` and `last_month_value = 0`.
   - *Resolution*: Pytest caught that `mom_change_pct` is `-100.0` when `prev > 0` and `last == 0`, and `NULL` only when `prev == 0`. Fixed the assertion to `-100.0`.
