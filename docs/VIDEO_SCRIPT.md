# BeatWise 5-Minute Walkthrough Video Script

Target length: **5:00** (stay under 5:30).

## Pre-Recording Checklist
- [ ] Run `./run.sh` (or `run.bat` on Windows) so demo visits are seeded and server is listening on `:8000`.
- [ ] Open `http://localhost:8000/?demo=1` in Chrome DevTools (`390x844` mobile viewport, zoom 100%).
- [ ] Open `http://localhost:8000/manager.html` in a second tab.
- [ ] Open `docs/WALKTHROUGH_ROWS.md` (or the 3 raw CSV snippets for `OA0815`) in your editor/terminal with large font (`16pt+`).
- [ ] Turn off desktop notifications, close unrelated tabs, and clear `localStorage` (`localStorage.clear()`) if starting from the BDM picker.

## Segment Plan

### 0:00–0:30 | The Problem & BDM-First Choice
- **On screen:** BDM picker (`http://localhost:8000/?demo=1`).
- **Click path:** Tap **Sundar R (Chennai / BDM001)** (or **Prakash M / BDM002** if starting in Madurai).
- **Talking points:**
  - Tamil Nadu iPhone distributor: 820 outlets, 12 BDMs.
  - Manager cannot tell if visits happened, which wall-sharing shop was visited, or if time goes to outlets that matter.
  - Built one complete BDM-first flow (Beat -> Outlet Card -> 5-item Checklist -> GPS Check-in -> Trust Verdict) rather than a half-built admin portal.

### 0:30–1:00 | What the Old Log Revealed
- **On screen:** `reports/data_audit.md` (Headline table) or `/manager.html` Section 2 chart.
- **Talking points:**
  - Correlation between visits and 6-month billing value is **`-0.0656`**.
  - **`41.23%`** (`2,434 / 5,904`) of visits went to outlets that never billed in 6 months.
  - Meanwhile, the top `10%` (`82` outlets) generate **`63.36%`** of revenue.

### 1:00–3:30 | Live Walkthrough of One Real Row (`OA0815` — `BIG C INFOTECH`)
- **On screen:** First show the raw rows from `outlets.csv`, `billing-monthly.csv`, and `visit-log.csv` for `OA0815` (`BIG C INFOTECH`) and `OA0234` (`Big C Infotech`), then switch to the phone viewport.
- **Click path:**
  1. On **Today's Beat** (`BDM001`), explain why `OA0815` is not in the top 8 today: it had a visit on `2026-07-29` (`3` days ago, inside cooldown). Tap **+ Add an unplanned visit** -> search `OA0815` -> **Open**.
  2. On **Outlet Card (`#/outlet/OA0815`)**: point out the amber conflict banner (`Status = Inactive` vs `Lapsing`), neighbour warning (`Big C Infotech`, `0m`), `Rs 20.6L` in Jun -> `Rs 0` in Jul (`-100%`), and the 6-month SVG sparkline.
  3. Tap **Check in & start visit** -> Demo location selector: choose **`At this outlet's exact location`**.
  4. Sheet shows **`Confirm which shop`** (`verified_ambiguous`) with `OA0815` and `OA0234` (`0 m`). Select `OA0815` -> **Confirm shop & start visit**.
  5. On **Checklist (`Premium Reseller`)**: show dynamic hints on Step 1 (`Prev 16 units (Rs 20.6L) -> Latest 0 units`) and Step 2 (`Lapsing: ask why orders stopped`). Answer 2 items, skip 1, tap **Finish visit** -> **Ordered** -> **Save & finish**.
  6. Show the confirmation screen with **`Location verified`** headline, and note that far/no-GPS check-ins never block the rep—they only invite a short explanation.

### 3:30–4:00 | Thin Manager View (`/manager.html`)
- **On screen:** Switch to `/manager.html`.
- **Click path:** Point out the `DEMO DATA` banner, click a BDM row in Section 1 to show flags + BDM reasons, scroll past Section 2 (tier allocation chart) and Section 3 (Madurai/Chennai neighbour clusters) + the `Master data to fix` side list (`108` no-GPS outlets, `20` exact duplicates).

### 4:00–4:30 | One Thing Deliberately Left Out & Why
- **On screen:** Stay on `/manager.html` or `README.md`.
- **Talking points:**
  - Left out a full multi-page manager suite, auth, maps, and ERP sync.
  - Why: the brief prioritizes the BDM's 5-second counter workflow first; clean, trustworthy data at the point of visit is what makes manager analytics meaningful later.

### 4:30–5:00 | AI Usage & One Real Catch
- **On screen:** `AI-USAGE.md` or `reports/data_audit.md` + `scripts/verify_numbers.py` terminal output.
- **Talking points:**
  - Used Google Antigravity to scaffold code, tests, and UI, while I owned the product scope, thresholds, and verification.
  - Show the real catch: Phase 1 monthly billed-outlet counts (`457..279` vs `466..285` total rows due to `41` `Units=0, Value=0` rows), plus `scripts/verify_numbers.py` (`108` independent checks, `0` mismatches) and `GET /api/manager/time-allocation` optimization (`388 ms -> 11 ms`).

## Fallback Plan (If Something Breaks Live)
- If port `8000` is busy, run `PORT=8001 ./run.sh`.
- If the browser loses connection, point out the offline queue banner (`localStorage`)—it is a real resilience feature.
- Keep `python scripts/demo_beat.py BDM002` and `python scripts/demo_outlet.py OA0815` ready in a terminal as a backup.

## Common Mistakes to Avoid
- Do **not** read `README.md` aloud.
- Do **not** spend more than 30 seconds on data cleaning; spend the bulk of the time on the live `OA0815` walkthrough.
- Do **not** skip showing the raw CSV row alongside the UI, and do **not** forget the specific AI-correction example.
