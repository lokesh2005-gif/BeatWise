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


## Phase 2: Domain Logic, Checklists & Backtest

### What Was Done
- Built pure, SQLite-backed domain modules in `src/domain/`: `config.py`, `visits.py`, `priority.py`, `beat.py`, `snapshot.py`, `checklists.py` (+ `checklists.json`), and `backtest.py`.
- Added CLI demo scripts `scripts/demo_beat.py` and `scripts/demo_outlet.py`, generated `reports/beat_backtest.md`, and wrote 34 domain tests in `tests/test_domain.py` (89 total tests).

### Discrepancies & Corrections Encountered
1. **Golden lapsing outlet `OA0815` in cooldown on `2026-08-01`**:
   - *Initial expectation*: Asserted `score > 50.0` for `OA0815` (`BIG C INFOTECH`, Chennai, `Lapsing`) on `2026-08-01`.
   - *Actual finding*: `OA0815` had an effective visit on `2026-07-29` (3 days before `2026-08-01`), triggering the 3-day cooldown penalty (`-40` pts, dropping its score to `14.9`).
   - *Resolution*: Updated `test_golden_lapsing_outlet` to verify both the cooldown behavior on `2026-08-01` and the high priority (`> 50.0`) once outside cooldown on `2026-08-05`.
2. **Backtest simulation `0.0%` Never-Billed share**:
   - *Observation*: Under `REACTIVATION_SLOTS = 1`, the simulated planner achieved `100.0%` Tier A+B and `0.0%` Never-Billed across all 3 months because every territory had enough overdue Tier A/B/C outlets to fill all 8 beat slots before reaching Never-Billed outlets. Documented this clearly in `reports/beat_backtest.md` as a simulation talking point.


## Phase 3: FastAPI Backend

### What Was Done
- Implemented `src/api/` (`main.py`, `db.py`, `deps.py`, `schemas.py`, and `routers/` for `bdms`, `outlets`, `visits`), `static/index.html`, and `docs/API.md`.
- Added `exclude_outlet_codes` to `src/domain/beat.py` so completed `app_visits` from today are excluded from the remaining beat while appearing in `today_progress`.
- Wrote 40 API integration tests in `tests/test_api.py` (129 total tests passing).

### Bugs / Edge Cases Caught During Testing
1. **Route ordering in `src/api/routers/outlets.py`**: Registered `/api/outlets/search` and `/api/outlets/nearby` before `/api/outlets/{outlet_code}` so FastAPI does not treat `"search"` or `"nearby"` as an `outlet_code`.
2. **Same-day beat progress & `date` matching**: Since `app_visits.checkin_at` is a real UTC timestamp, tests using `BEATWISE_AS_OF = 2026-08-01` needed an injectable clock (`get_clock`) so `substr(checkin_at, 1, 10)` matches `2026-08-01` deterministically and `duration_seconds` is exact.


## Phase 4: Mobile-First Web UI

### What Was Done
- Built the zero-build-step, vanilla ES-module SPA in `static/` (`index.html`, `manifest.json`, `icon.svg`, `css/app.css`, `js/{main,api,router,state,geo,queue,format}.js`, and `js/views/{picker,beat,outlet,visit,summary}.js`, totaling 1,319 lines of JS).
- Added 6 Node.js unit tests in `static/js/__tests__/format_and_queue.test.mjs` (`make test-js`) and expanded `test_static_root_served` in `tests/test_api.py` to verify all referenced CSS/JS/manifest/icon assets return `200 OK`.

### Issues Caught & Fixed
1. **`formatInrShort` crore formatting**: `.toFixed(2).replace(/\.00$/, "")` formatted `12000000` as `"Rs 1.20 Cr"` instead of `"Rs 1.2 Cr"`. Fixed the regex to `/\.?0+$/`, caught by `format_and_queue.test.mjs`.
2. **Same-day summary date mismatch**: Live check-ins stamp today's UTC date while `day-summary` defaults to `BEATWISE_AS_OF` (`2026-08-01`), so `summary.js` checks both and displays today's live visits seamlessly.


## Phase 5: Visit Trust & Manager View

### What Was Done
- Implemented `src/domain/trust.py` (pure trust evaluation, flag generation, idempotent persistence, and manager analytics), `scripts/recompute_trust.py`, `scripts/seed_demo_visits.py`, `scripts/clear_demo_visits.py`, and `reports/old_log_trust.md`.
- Added `visit_trust` and `visit_flags` tables + completion GPS columns in `src/api/db.py`, extended `visits.py`, added `src/api/routers/manager.py`, updated BDM UI (`outlet.js`, `visit.js`, `summary.js`), and built `static/manager.html` + `static/js/manager/app.js`.
- Added 27 Python tests in `tests/test_trust_and_manager.py` and 1 JS unit test in `static/js/__tests__/format_and_queue.test.mjs`.

### Issues Caught & Fixed
1. **Seed count assertion**: `seed_demo_visits.py` generated 114 visits (4 BDMs × 5 days × 5 baseline + 14 edge cases) rather than 120; adjusted the test bound and documented the exact count.
2. **Two-step neighbour confirmation**: Added `POST /api/visits/{visit_id}/confirm-outlet` so the BDM UI can check in first, receive `nearby_neighbours`, and then persist `confirmed_outlet_code` + `neighbour_confirmed = 1` to upgrade `verified_ambiguous` to `verified`.
