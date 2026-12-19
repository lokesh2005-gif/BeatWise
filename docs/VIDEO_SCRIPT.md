# BeatWise 3-Minute Walkthrough Video Script

Target length: **3:00** (tight, zero filler).

## Pre-Recording Checklist
- [ ] Run `./run.sh` (or `run.bat` on Windows) so demo visits are seeded and server is listening on `:8000`.
- [ ] Open `http://localhost:8000/?demo=1` in Chrome DevTools (`390x844` mobile viewport, zoom 100%).
- [ ] Open `http://localhost:8000/manager.html` in a second tab.
- [ ] Open `docs/WALKTHROUGH_ROWS.md` (raw CSV snippets for `OA0815`) in your editor with large font (`16pt+`).
- [ ] Turn off notifications, close unrelated tabs, and run `localStorage.clear()` if starting from the BDM picker.

## Segment Plan (3:00 Total)

### 0:00–0:20 | The Problem & BDM-First Choice
- **On screen:** BDM picker (`http://localhost:8000/?demo=1`).
- **Click path:** Tap **Sundar R (Chennai / BDM001)**.
- **Talking points:**
  - Tamil Nadu iPhone distributor: 820 outlets, 12 BDMs.
  - Manager couldn't tell if visits happened, which wall-sharing shop was visited, or if time went to outlets that matter.
  - Built one complete BDM-first flow rather than a sprawling admin portal.

### 0:20–0:40 | What the Old Log Revealed
- **On screen:** `reports/data_audit.md` headline or `/manager.html` Section 2 chart.
- **Talking points:**
  - Visits vs. 6-month billing correlation is **`-0.0656`**.
  - **`41.23%`** (`2,434 / 5,904`) of visits went to `Never billed` outlets, while the top `10%` (`82` outlets) drive **`63.36%`** of revenue.

### 0:40–2:00 | Live Walkthrough of `OA0815` (`BIG C INFOTECH`)
- **On screen:** Show `OA0815` & `OA0234` raw CSV rows in `docs/WALKTHROUGH_ROWS.md`, then switch to the phone viewport.
- **Click path:**
  1. On **Today's Beat** (`BDM001`), tap **+ Add an unplanned visit** -> search `OA0815` -> **Open** (explain it's not in top 8 because of a visit 3 days ago on `2026-07-29`).
  2. On **Outlet Card (`#/outlet/OA0815`)**: point out `Status = Inactive` vs `Lapsing` conflict, neighbour warning (`Big C Infotech`, `0m`), `Rs 20.6L` in Jun -> `Rs 0` in Jul (`-100%`), and 6M SVG sparkline.
  3. Tap **Check in & start visit** -> Demo selector: **`At this outlet's exact location`**.
  4. Sheet shows **`Confirm which shop`** (`verified_ambiguous`) with `OA0815` and `OA0234` (`0 m`). Pick `OA0815` -> **Confirm shop & start visit**.
  5. On **Checklist (`Premium Reseller`)**: show dynamic `Lapsing` hint on Step 2, answer 2 items, skip 1, tap **Finish visit** -> **Ordered** -> **Save & finish** -> **`Location verified`** verdict. Note: flags never block the rep.

### 2:00–2:20 | Thin Manager View (`/manager.html`)
- **On screen:** `/manager.html`.
- **Click path:** Point out `DEMO DATA` banner, click 1 BDM row for flags + BDM reasons, scroll past tier chart, neighbour clusters, and `Master data to fix` (`108` no-GPS, `20` exact dupes).

### 2:20–2:40 | One Thing Deliberately Left Out & Why
- **On screen:** Stay on `/manager.html` or `README.md`.
- **Talking points:**
  - Left out a full multi-page manager suite, auth, maps, and ERP sync—because the brief prioritizes the BDM's 5-second counter workflow first.

### 2:40–3:00 | AI Usage & One Real Catch
- **On screen:** `AI-USAGE.md` + `reports/qa_report.md` (Performance table) + `scripts/verify_numbers.py` (`108` checks, `0` mismatches).
- **Talking points:**
  - "I used Google Antigravity to scaffold the pipeline, domain logic, API, and tests, while I owned the product scope, thresholds, and independent verification."
  - "One concrete place the AI got it wrong and QA caught it: `GET /api/manager/time-allocation` was recomputing `plan_beat` for all 12 BDMs on every request—taking **`388.5 ms` p50 (`443.0 ms` p95)** against our `300 ms` budget. Caching the static historical/planner portion in `src/domain/trust.py` dropped it to **`10.9 ms` p50 (`12.5 ms` p95)**."

## Fallback Plan
- Port `8000` busy -> `PORT=8001 ./run.sh`.
- Backup CLI view -> `python scripts/demo_beat.py BDM002` and `python scripts/demo_outlet.py OA0815`.
