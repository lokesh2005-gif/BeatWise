# Manual QA Checklist (Browser & Mobile Viewport)

Playwright's Chromium binary is not pre-installed in the build sandbox (`Executable doesn't exist at .../ms-playwright/chromium_headless_shell`), so run `make e2e` locally after `playwright install chromium`, or walk through this checklist at `390x844` in Chrome DevTools.

## Setup
1. Start the server: `python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000`
2. Open `http://localhost:8000/?demo=1` in Chrome DevTools (`390x844` mobile viewport).

## BDM Flow Checks
1. **BDM Picker (`#/`)**: 12 BDM cards render; `"Demo: no login"` note visible. Tap **Prakash M (Madurai / BDM002)**.
2. **Today's Beat (`#/beat`)**: Header shows `Planning date: 1 Aug (2026-08-01)` and `0 of 8 done`. `#1` is `OA0215` (`Sri Krishna Electronics`, `Declining` badge). No horizontal scroll at `360x640` or `390x844`.
3. **Outlet Card (`#/outlet/OA0215`)**: Shows `Rs 8.2 L`, `Down ↓ (-74%)`, 6-month SVG sparkline, `Last real conversation`, and sticky `Check in & start visit` button.
4. **Check-in Sheet (4 simulated cases)**:
   - *Exact*: Select `At this outlet's exact location` -> `Location verified`.
   - *Neighbour*: Navigate to `#/outlet/OA0099`, check in with `exact` -> `Confirm which shop` with `OA0099` and `OA0818`; must pick one to proceed.
   - *Far*: Select `640 m away` -> `Could not verify (far)` (still allows `Start visit`).
   - *No GPS*: Select `No GPS / permission denied` -> `Continue without location` works.
5. **Checklist & Finish (`#/visit/<id>`)**: Stepper shows `Step 1 of 5`, answers persist across page refresh, `Log attempt` finishes in 2 taps, `Finish visit` shows trust headline + optional flag reason input.
6. **Offline Queue**: In DevTools Network tab, set **Offline**, finish a visit -> `"Offline — 1 change waiting to sync"` banner appears. Set **Online** -> banner clears and `/api/bdms/BDM002/day-summary` shows the visit.
7. **Double-tap Finish**: Rapidly clicking `Save & finish` disables the button immediately and creates only 1 visit.

## Manager View Checks
1. Run `python scripts/seed_demo_visits.py`.
2. Open `http://localhost:8000/manager.html`:
   - `DEMO DATA` banner is visible.
   - Section 1 table shows 4 seeded BDMs; clicking a row loads visits, flags, and BDM notes.
   - Section 2 inline SVG bar chart renders May–Jul old log, new app visits, and planner mix.
   - Section 3 lists Madurai neighbour clusters (`OA0099` / `OA0818`).
   - Side panel lists `Visited outlets missing GPS (108)`, `Identical-coordinate duplicates (20 pairs)`, and `Status vs billing contradictions (274)`.
3. Run `python scripts/clear_demo_visits.py` to restore clean state.
