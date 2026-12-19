# BeatWise Adversarial QA Report

## 1. Test Baseline & Coverage
- **JavaScript unit tests (`node --test static/js/__tests__/*.test.mjs`):** `7 passed, 0 failed` (`~0.19s`).
- **Python tests (`pytest tests/ --ignore=tests/e2e`):** `271 passed, 0 failed` (156 Phases 1–5 + 115 Phase 6 hardening/property/security/fuzz tests).
- **Code coverage (`pytest --cov=src`):** **96% total** across `1,738+` statements (`src/domain`: `94–100%` per module except `backtest.py` at `79%` CLI wrapper; `src/api`: `90–100%` per module). Uncovered lines are defensive CLI/error branches.
- **Linter & Formatter (`ruff check` & `ruff format --check`):** `0` errors across `src/`, `tests/`, `scripts/`.

## 2. Bugs & Issues Found and Fixed
| ID | How Found | Severity | Fix | Test Added |
|---|---|---|---|---|
| QA-1 | Performance benchmark (`check_perf_and_a11y.py`) showed `GET /api/manager/time-allocation` taking `388.5 ms` p50 (`443.0 ms` p95) | Medium | Cached static historical & planner-mix computations in `src/domain/trust.py` (`_TIME_ALLOC_STATIC_CACHE`), reducing p50 to `10.9 ms` (`12.5 ms` p95) | Re-measured in benchmark |
| QA-2 | SQLite concurrency audit (`src/api/db.py`) | Medium | Enabled `PRAGMA journal_mode = WAL`, `PRAGMA busy_timeout = 5000`, and `timeout=10.0` in `open_connection()` | `test_idempotency_5_replays_and_threaded_concurrency` |
| QA-3 | Clean-room startup check (`src/api/main.py`) | Medium | Added automatic `build_all()` fallback on startup when `app.db` does not exist yet | Verified in `scripts/clean_room_test.sh` |
| QA-4 | `ruff check` on Phase 1–5 codebase | Low | Removed unused imports/variables (`pair` in `src/domain/trust.py`, unused `sqlite3` / `BeatConfig` imports) and formatted all Python files | `make lint` |
| QA-5 | Hypothesis fuzzing (`test_fuzz_checkin_never_500`) | Low | Hypothesis disallows `allow_nan=True` with bounded floats; split into bounded float fuzz + explicit `NaN`/`Infinity` raw-JSON `4xx` test | `test_checkin_nan_infinity_returns_4xx` |

## 3. Independent Number Verification (`scripts/verify_numbers.py`)
Independent `pandas` script on `data/raw/*.csv` (zero imports from `src/`): **108 checks, 0 mismatches** (exits `0`).
Key verified numbers:
- `outlets`: `820` | `bdms`: `12` | `billing`: `2,142` | `visits`: `5,904` (`819` unique outlets visited)
- Billed outlets (`billed=1`) by month: `457, 413, 356, 314, 282, 279` (total CSV rows: `466, 421, 362, 322, 286, 285`)
- Top 10% (`82` outlets) share of 6-month value: `63.36%`
- Visits to never-billed outlets: `2,434` (`41.23%`); visits vs 6-month value correlation: `-0.0656`
- Integrity counts: `out_of_territory=286`, `odd_hour=31`, `sunday_visit=212`, `closed_but_long=183`, `Order + closed/unavailable=89`, `no_gps=108`, `exact_coords pairs=20`

## 4. Performance & Payload Size
Measured over 50 calls each against the full 820-outlet / 5,904-visit SQLite DB:
- `GET /api/bdms`: `p50=10.3 ms`, `p95=12.0 ms`
- `GET /api/bdms/BDM002/beat`: `p50=41.7 ms`, `p95=45.8 ms`
- `GET /api/outlets/OA0215`: `p50=15.1 ms`, `p95=22.1 ms`
- `GET /api/outlets/search?q=bharath`: `p50=10.3 ms`, `p95=12.6 ms`
- `GET /api/outlets/nearby`: `p50=12.1 ms`, `p95=15.5 ms`
- `GET /api/manager/trust-summary`: `p50=9.5 ms`, `p95=18.4 ms`
- `GET /api/manager/time-allocation`: `p50=10.9 ms`, `p95=12.5 ms` (down from `388.5 ms` / `443.0 ms`)
- `GET /api/manager/neighbour-clusters`: `p50=12.5 ms`, `p95=14.2 ms`
- `GET /api/manager/master-data-fixes`: `p50=13.7 ms`, `p95=15.3 ms`
- **Total static payload** (HTML + CSS + JS + SVG + manifest, excl. tests): **`84.1 KB`**; external `http(s)://` URLs: **`0`**.

## 5. Accessibility, Security & E2E Status
- **WCAG 2.1 AA Contrast:** Light (`16.62:1` text, `6.27:1` muted, `7.9:1` accent) and Dark (`14.68:1` text, `6.73:1` muted, `5.97:1` accent) all pass `>= 4.5:1`.
- **Security:** Parameterized SQLite queries throughout; SQLi payloads, path traversal, `<script>` XSS escaping, and `NaN`/`Infinity` fuzzing all tested cleanly (`< 500`, zero unescaped renders).
- **Playwright E2E:** Playwright Python package is installed, but the Chromium headless binary is not present in this offline sandbox (`Executable doesn't exist at .../ms-playwright/chromium_headless_shell`). Complete E2E tests are written in `tests/e2e/test_bdm_flow.py` (`make e2e`) alongside `docs/MANUAL_QA.md`.

## 6. Known Limitations & What I Would Do Next
- **Known limitations:** GPS can be spoofed or carried by another person; demo seed data (`source='demo_seed'`) is synthetic; no SSO/OTP auth; `Multi-Yard` checklist is assumed; no invoice-level receivables or SKU/model data; planning date (`2026-08-01`) vs live UTC wall clock.
- **What I would do next:** (1) Wire corporate SSO/OTP auth for BDMs, (2) ingest invoice aging & SKU-level stockouts, (3) run `playwright install chromium && make e2e` in CI with browser caching, (4) verify `Multi-Yard` definition with regional sales leadership.
