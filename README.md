# BeatWise

BeatWise tells a BDM which counters to walk into today, and why.

- **Live Demo:** https://beatwise.onrender.com/?demo=1 ([Manager View](https://beatwise.onrender.com/manager.html) · [API Docs](https://beatwise.onrender.com/docs)) *(Render free tier: resets to seeded demo baseline on redeploy)*
- **Walkthrough Video:** https://www.loom.com/share/7d34a9274b1345938e8668f866e19b95
- **Repository:** https://github.com/lokesh2005-gif/BeatWise
- **One-Click Deploy (Render):** [![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/lokesh2005-gif/BeatWise) *(or see [docs/DEPLOY.md](docs/DEPLOY.md))*

## Overview & Objectives

Field companion for an Apple iPhone distributor in Tamil Nadu (`820` retail outlets, `12` territories, `12` BDMs).

- **Objective 1 (BDM prioritization):** Replace ad-hoc territory visits with a daily, explainable beat ranked by billing value, lapsing/decline risk, and days since the last real conversation.
- **Objective 2 (5-second counter prep):** Give the BDM an outlet card (last month vs. prior month, 6-month trend, product-mix proxy) and a 5-item type-specific conversation checklist.
- **Objective 3 (Non-blocking visit trust):** Record GPS check-ins, require storefront confirmation for wall-sharing neighbours (`<= 50 m`), and flag anomalies without ever blocking field work.

## Technologies

- **Backend & Data:** Python 3.12, FastAPI, Pydantic v2, Uvicorn, SQLite (WAL mode, standard-library `sqlite3`), `pandas` (ETL/audit).
- **Frontend:** Zero-build vanilla JavaScript (ES modules), plain CSS with dark-mode & WCAG AA tokens, inline SVG charts, `localStorage` offline queue & read cache.
- **Testing & QA:** `pytest`, `pytest-cov`, `ruff`, `hypothesis`, Playwright, Node.js built-in test runner (`node --test`).

## Try it in 2 minutes

```bash
./run.sh        # macOS / Linux (or run.bat on Windows; PORT=8001 ./run.sh to change port)
```

This creates `.venv`, installs `requirements.txt`, builds `data/processed/app.db` from `data/raw/`, seeds demo visits if `app_visits` is empty (set `BEATWISE_NO_DEMO=1` to skip), and starts the server:

- Base URL: `http://localhost:8000`
- BDM App (with demo location simulator): `http://localhost:8000/?demo=1`
- Manager View (read-only): `http://localhost:8000/manager.html`

Quick click path:
1. Open `http://localhost:8000/?demo=1` in a mobile viewport (`390x844` in Chrome DevTools).
2. Tap **Prakash M (Madurai / BDM002)**.
3. Open stop **#1 (`OA0215` — Sri Krishna Electronics)**.
4. Tap **Check in & start visit**, choose `At this outlet's exact location` in the Demo selector, and tap **Start visit**.
5. Step through the 5-item checklist (skipping or answering), tap **Finish visit**, pick **Ordered**, and tap **Save & finish**.

*(Docker alternative: `docker compose up --build`. Render one-click deploy: [docs/DEPLOY.md](docs/DEPLOY.md).)*

## What I chose to build and why

I built **one complete BDM-first flow** rather than a sprawling admin portal:

- **The manager's problem:** Field reps log ~6.5 visits/day, but the manager cannot tell whether visits actually happened, which wall-sharing shop was visited, or whether time goes to outlets that matter.
- **Today's Beat (`#/beat`):** Ranks each BDM's territory by value at stake, lapsing/decline risk, and days since the last real conversation, capping never-billed/dormant outlets at 1 reactivation slot per beat.
- **Outlet Card (`#/outlet/<code>`):** Surfaces last month vs. prior month, 6-month trend, product-mix proxy (ASP), and relationship history in 5 seconds.
- **Type-specific Checklist (`#/visit/<id>`):** At most 5 items tailored to `General Trade`, `Mobile Specialist`, `Premium Reseller`, and `Multi-Yard` in fixed conversation order.
- **GPS Check-in & Non-blocking Trust:** Records GPS and requires explicit confirmation when outlets share coordinates within 50 m. Weak GPS, distant coordinates, or missing master GPS never block work—they only grade and invite a short BDM explanation.

## What the data told me

All numbers below are verified independently from `data/raw/*.csv` by [scripts/verify_numbers.py](scripts/verify_numbers.py) (108 checks, 0 mismatches; full breakdown in [reports/data_audit.md](reports/data_audit.md)):

- **Visits do not track revenue:** Correlation between visits per outlet and 6-month billing value is **`-0.0656`**. **`41.23%`** (`2,434` of `5,904`) of historical visits went to outlets that never billed across all 6 months.
- **Revenue is heavily concentrated:** Across `820` outlets (`492` with at least one billing row), the top `10%` (`82` outlets) generate **`63.36%`** of total 6-month billing value.
- **Active outlets are shrinking:** Billed outlets (`billed=1`) declined from `457` in `2026-02` to `279` in `2026-07` (`466` down to `285` total CSV rows including `41` zero-value rows).
- **Master data & log gaps:** `108` outlets have no GPS coordinates, `20` outlet pairs share identical coordinates, `286` historical visits were logged out-of-territory, `183` were logged `"shop closed"` with duration `>= 20` mins, and `89` `Order` visits had `"shop closed"` / `"owner not available"` remarks.

## What I assumed

Condensed from [ASSUMPTIONS.md](ASSUMPTIONS.md) (33 documented decisions):

1. **Day-first slash dates (`dd/mm/yyyy`):** Confirmed against raw data where the first segment reaches `31` and the second never exceeds `12`.
2. **Billing truth over CRM status:** Operational `billing_state` comes from `billing-monthly.csv`, not CRM `Status` (`106` non-Active outlets billed in `2026-07`; `168` CRM-Active outlets never billed).
3. **Planning date vs. wall clock:** `BEATWISE_AS_OF` defaults to `2026-08-01` (first day after `2026-07` billing); live check-ins stamp UTC wall-clock time (convertible to `Asia/Kolkata`).
4. **Effective visit definition:** Visits with `"shop closed"`, `"owner not available"`, or `odd_hour` do not reset the outlet's visit clock so failed attempts are retried promptly.
5. **No GPS imputation & no duplicate merging:** Missing coordinates (`108`) stay `NULL`; duplicate/neighbour pairs (`outlet_neighbours`) are flagged for confirmation rather than merged.
6. **Zero-billing rows (`Units=0, Value=0`):** Retained (`41` rows) with `billed=0` for row-count conservation.
7. **`Multi-Yard` checklist assumed:** The dataset does not define `Multi-Yard`; I assumed an owner operating multiple selling points under one code and marked the template `assumed: true`.
8. **No receivables or SKU data:** `billing-monthly.csv` has only monthly `Units` and `Value`, so `ASP = Value / Units` is used as a mix proxy and no fake receivables/SKUs are shown.
9. **No authentication in prototype:** BDMs pick their name (`localStorage`); production would use SSO or phone OTP.
10. **Demo location & seed data labelled:** `?demo=1` and `scripts/seed_demo_visits.py` (`source='demo_seed'`) display persistent `DEMO` banners.

## What I left out, and why

- **Full manager analytics suite** beyond the 3 trust/allocation questions (kept thin to prioritize the BDM's counter workflow).
- **Authentication / RBAC** (demo picker instead of SSO/OTP).
- **Push notifications, SMS, or email alerts** (no external messaging services).
- **Interactive maps & turn-by-turn routing** (haversine nearest-neighbour ordering only; no external tile servers).
- **Service worker asset precaching** (offline resilience uses `localStorage` read cache + idempotent write queue).
- **Photo evidence / QR counter scans** (no media storage).
- **SKU-level recommendations & invoice aging** (data not present in source CSVs).
- **ERP / billing system integration** (reads static CSVs into SQLite).
- **Auto-merging duplicate outlets** (`OA0800+` rows have active billing/visits; a human must decide).

## What I would do next

1. Run a 2-week field pilot with 2–3 BDMs and compare `app_visits` tier share and trust scores against the `May–Jul` baseline.
2. Ingest invoice-level receivables and SKU/model sell-in so the outlet card shows exact dues and launch stockouts.
3. Resolve the `108` missing-GPS outlets and `20` exact-coordinate duplicate pairs with territory BDMs.
4. Review and refine the 4 outlet-type checklists (especially `Multi-Yard`) with top-performing BDMs.
5. Add optional storefront photo or counter QR scan for wall-sharing neighbour clusters.
6. Replace the BDM picker with phone-OTP authentication and per-BDM session tokens.
7. Run `playwright install chromium && make e2e` in CI and complete [docs/MANUAL_QA.md](docs/MANUAL_QA.md).
8. Move operational tables (`app_visits`, `visit_trust`, `visit_flags`) from SQLite to managed Postgres for multi-worker concurrency.

## Limits and honesty

- **"Location verified" is not proof:** It means the device reported coordinates within `150 m` with accuracy `<= 100 m` (and neighbour confirmation within `50 m`). It cannot prevent deliberate GPS spoofing, shared devices, or someone else carrying the phone.
- **Flags are conversation starters:** Nothing blocks a BDM in the field; flags invite a short explanation (`<= 200` chars).
- **Simulated / synthetic data:** All supplied CSVs are sample data, [reports/beat_backtest.md](reports/beat_backtest.md) is a simulation rather than a causal measurement, and `seed_demo_visits.py` generates synthetic `demo_seed` visits.

## Project layout

```text
BeatWise/
├── data/raw/              # Unchanged input CSVs
├── data/processed/        # app.db (SQLite) + cleaned CSVs
├── src/
│   ├── cleaning.py        # Phase 1 data cleaning & audit
│   ├── domain/            # Pure domain logic (beat, priority, snapshot, checklists, trust)
│   └── api/               # FastAPI app, routers, schemas, SQLite migrations
├── static/                # Zero-build vanilla ES-module BDM PWA + manager.html
├── scripts/               # build_db, verify_numbers, seed/clear demo, clean_room_test
├── tests/                 # 271 Python tests + Playwright E2E + JS unit tests
├── docs/                  # API.md, DEPLOY.md, WALKTHROUGH_ROWS.md, VIDEO_SCRIPT.md
└── reports/               # data_audit.md, beat_backtest.md, old_log_trust.md, qa_report.md
```

## Running the tests & API docs

- `make lint` — `ruff check` and `ruff format --check`
- `make test` — Python unit, integration, property, fuzz, and security tests (`271` tests)
- `make test-js` — Node built-in test runner for JS helpers (`7` tests)
- `make e2e` — Playwright browser E2E (`tests/e2e/test_bdm_flow.py`; requires `playwright install chromium`)
- `python scripts/verify_numbers.py` — Independent raw-CSV verification (`108` checks)
- API documentation: [docs/API.md](docs/API.md) and interactive OpenAPI at `/docs` when running.
