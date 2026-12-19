# BeatWise Video Walkthrough Script & Raw Data Reference

## 1. Chosen Walkthrough Outlet: `OA0815` (`BIG C INFOTECH`)

Why `OA0815` is the single best showcase row in the dataset:
1. **Master data cleaning:** `Town = 'Madras'` -> `Chennai`, `Onboarded = '22-Oct-20'` -> `2020-10-22`, `Credit Days = '0'` -> `COD`, `Phone = ''` -> `No phone on file`, `Status = 'Inactive'` (contradicts active billing).
2. **Revenue risk (`Lapsing`, Tier A):** Billed `Rs 75.4L` over 5 months (`Rs 20.6L` in Jun), then dropped to `0 units / Rs 0` in Jul (`Units=0, Value=0` row).
3. **Exact-coordinate neighbour pair (`0.0 m`):** Shares identical coordinates `(13.099908, 80.308437)` and normalized name with `OA0234` (`Big C Infotech`).
4. **Cooldown & check-in trust:** Visited `2026-07-29` (`V04418`), so on `2026-08-01` it is in the 3-day cooldown (visible via `+ Add an unplanned visit`); checking in at its exact coordinates triggers `verified_ambiguous` until the BDM confirms `OA0815` vs `OA0234`.

### Raw CSV Rows (Side by Side)

- **`data/raw/outlets.csv`:**
  - `OA0815,BIG C INFOTECH,Premium Reseller,Madras,Rajesh Babu,,22-Oct-20,0,13.099908,80.308437,Inactive`
  - `OA0234,Big C Infotech,Premium Reseller,Madras,Rajesh Babu,,22-Oct-20,0,13.099908,80.308437,Inactive`
- **`data/raw/billing-monthly.csv` (`OA0815`):**
  - `2026-02`: `12` units, `948,000`
  - `2026-03`: `16` units, `2,064,000`
  - `2026-04`: `17` units, `2,193,000`
  - `2026-05`: `4` units, `272,000`
  - `2026-06`: `16` units, `2,064,000`
  - `2026-07`: `0` units, `0` (`billed=0`)
- **`data/raw/visit-log.csv` (recent `OA0815` rows):**
  - `V04350` (`2026-05-05`, `10:39`, `15m`, `Routine visit`, `collection pending`)
  - `V05738` (`2026-07-01`, `11:47`, `30m`, `Follow up`, `asked for better margin`)
  - `V04418` (`2026-07-29`, `12:37`, `10m`, `Order`, `discussed scheme`)

### Exact Click Path & Expected On-Screen Values
1. Open `http://localhost:8000/?demo=1` (390×844 viewport) -> tap **Sundar R (Chennai / BDM001)** (or **Prakash M / BDM002** for Madurai's `OA0215` declining `-74%` and `OA0099`/`OA0818` neighbour pair).
2. On **Today's Beat**, tap **+ Add an unplanned visit** -> search `OA0815` -> tap **Open**.
3. **Outlet Card (`#/outlet/OA0815`)**:
   - Amber warning: `Master data says Inactive, but billing is Lapsing.`
   - Neighbour warning: `Other outlets nearby: Big C Infotech (0m). You will be asked which one you are at.`
   - Performance: `Rs 0`, `Stopped ↓ (-100%)`, 6-month SVG sparkline peaking at Apr (`17u`) & Jun (`16u`), dropping to `0u` in Jul.
4. Tap **Check in & start visit** -> select `At this outlet's exact location` in the Demo tool -> sheet shows **`Confirm which shop`** (`verified_ambiguous`) listing `BIG C INFOTECH (OA0815)` and `Big C Infotech (OA0234)`. Select `OA0815` -> tap **Confirm shop & start visit**.
5. **Checklist (`Premium Reseller`, 5 items)**:
   - Step 1 hint: `Prev 16 units (Rs 20.6L) -> Latest 0 units (Rs 0), -100% MoM`
   - Step 2 hint: `Lapsing: ask why orders stopped after previous billing.`
6. Tap **Finish visit** -> `ordered` -> **Save & finish** -> confirmation shows **`Location verified, ...`**!

## 2. "One Thing Deliberately Left Out & Why"
- **Left out:** A full multi-page manager analytics suite (territory heatmaps, live GPS tracking, automated email/WhatsApp alerts).
- **Why:** The brief prioritizes the **BDM's 5-second counter workflow** first; the manager view is deliberately kept to a thin, read-only single page (`/manager.html`) answering only the three trust/allocation questions.

## 3. Concrete "AI Was Wrong & I Caught It" Example
- **Location:** Phase 1 `billing-monthly.csv` monthly active outlet counts (`466, 421, 362, 322, 286, 285` vs `457, 413, 356, 314, 282, 279`).
- **What happened:** Initially filtering `billing` to `billed == 1` produced lower monthly counts than the prompt's sanity check. Checking `Units=0, Value=0` rows revealed `9, 8, 6, 8, 4, 6` zero-billing rows per month (summing to `41`), proving the sanity check counted total CSV rows while `billed=1` counts active billing outlets. Both are now reported side-by-side in `reports/data_audit.md`.
- **Second concrete example (Phase 6 performance):** `GET /api/manager/time-allocation` initially measured `388.5 ms` p50 (`443.0 ms` p95) — above the `300 ms` target — because it recomputed `plan_beat` for all 12 BDMs on every request. Caching the static historical/planner portion in `src/domain/trust.py` reduced it to `10.9 ms` p50 (`12.5 ms` p95).
