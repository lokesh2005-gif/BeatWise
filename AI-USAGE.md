# AI Usage Log

## Tools Used
- **Google Antigravity** (running Gemini Hydrogen Medium) for scaffolding, data-cleaning code, domain logic, FastAPI endpoints, vanilla JS UI, and tests.
- **Prompts & Architecture Specs**: Designed and reviewed phase-by-phase by me, with explicit constraints and sanity-check numbers derived from inspecting the dataset.

## What I Had the AI Do vs. What I Decided
- **Planning & Product Scope:** I defined the BDM-first single-flow architecture, non-blocking trust principles, and what to leave out (auth, maps, full manager analytics). The AI structured the modules and wrote the implementation.
- **Data Analysis & Cleaning:** The AI profiled the 4 raw CSVs, implemented parsers in `src/cleaning.py`, and generated `reports/data_audit.md`. I specified the canonical territory aliases, day-first date rule, and no-imputation policy.
- **Domain & API Code:** The AI implemented `src/domain/` (`priority.py`, `beat.py`, `snapshot.py`, `checklists.py`, `trust.py`) and `src/api/`. I reviewed thresholds (`150 m` radius, `180 s` conversation minimum, `80 km/h` travel limit) and API contracts.
- **Tests & QA:** The AI wrote 271 Python tests, 7 Node.js unit tests, `scripts/verify_numbers.py`, and `reports/qa_report.md`.

## How I Verified AI Output
1. **Independent Oracle (`scripts/verify_numbers.py`):** Recomputed 108 metrics directly from `data/raw/*.csv` using only `pandas`, deliberately importing nothing from `src/`, and compared every number against `data/processed/app.db` (`0` mismatches).
2. **Golden-Row Tests:** Asserted exact cleaned fields, scores, and warnings against real rows (`OA0001`, `OA0002`, `OA0815`, `OA0676`, `OA0099`, `V00001`).
3. **Clean-Room Execution (`scripts/clean_room_test.sh`):** Cloned `HEAD` into a fresh temp directory, installed only `requirements.txt`, deleted `app.db` to force first-run rebuild, and verified `/api/health` and 4 key endpoints.
4. **Manual Inspection:** Checked critical paths (`src/domain/trust.py`, `src/api/routers/visits.py`, `static/js/queue.js`) and ran `ruff` + `pytest --cov=src`.

## One Specific Place Where the AI Was Wrong (and How It Was Caught)
- **What happened:** In Phase 1, the AI's initial billed-outlet counts per month (`457, 413, 356, 314, 282, 279`) did not match the expected monthly counts (`466, 421, 362, 322, 286, 285`).
- **Evidence that caught it:** Checking `billing-monthly.csv` directly showed `9, 8, 6, 8, 4, 6` rows per month (41 total) where `Units = 0` and `Value = 0`. Those rows existed in the CSV for non-billing months and were marked `billed = 0`.
- **Fix & Guardrail:** Both counts ("Total Rows" vs. "Billed Outlets (`billed=1`)") are now reported side-by-side in `reports/data_audit.md`, and `scripts/verify_numbers.py` checks every month's `billed=1` count and total value independently.
- **Second QA catch (Performance):** `check_perf_and_a11y.py` caught `GET /api/manager/time-allocation` taking `388.5 ms` p50 (`443.0 ms` p95) because it recomputed `plan_beat` for all 12 BDMs on every request; caching the static historical/planner portion in `src/domain/trust.py` reduced it to `10.9 ms` p50 (`12.5 ms` p95).

## Things I Would Not Trust AI With Without Checking
- **Date formats & timezone boundaries:** `dd/mm/yyyy` vs `mm/dd/yyyy` ambiguity and `Asia/Kolkata` (`+05:30`) vs `UTC` conversions (`07:59` vs `08:00 IST` odd-hour boundaries).
- **Exact row counts & denominator definitions:** Whether a percentage includes zero-value rows or `Never billed` outlets.
- **Route ordering & SQLite concurrency:** FastAPI matching `/api/outlets/{outlet_code}` before `/search` (caught in Phase 3) and SQLite `WAL` + `busy_timeout` settings.

## In My Own Words
<!-- TO FILL IN BY ME: Add 3-4 sentences in your own voice about your experience directing the build and what you checked yourself. -->
