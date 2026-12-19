# BeatWise Data Cleaning Assumptions

1. **Day-first slash dates (`dd/mm/yyyy`)**: All slash-formatted dates in `outlets.csv` and `visit-log.csv` are parsed day-first because profiling confirmed the first segment reaches 31 while the second never exceeds 12.
2. **`COD` equals `0` credit days**: Both `"COD"` and `"0"` are stored as `credit_days = 0` with `is_cod = 1` so numeric credit-term calculations work uniformly while preserving cash-on-delivery distinction.
3. **Blank credit days remain `NULL`**: Missing `Credit Days` (108 outlets) are left as `NULL` rather than imputed to 0 or 30, avoiding false COD or credit-limit assumptions.
4. **Billing truth over `recorded_status`**: `recorded_status` is preserved as-is for auditability, while operational activity (`billing_state`) is derived strictly from `billing-monthly.csv` because 106 non-Active outlets billed in `2026-07` and 168 `Active` outlets never billed.
5. **No GPS coordinate imputation**: The 108 outlets missing `Latitude`/`Longitude` are flagged `has_gps = 0` with `NULL` coordinates rather than imputed to town centroids, preventing false GPS check-in matches later.
6. **GPS outlier threshold of `20 km` from town median**: Coordinates outside Tamil Nadu (`lat` 8.0–13.6, `lon` 76.2–80.4) or >20 km from their town's median coordinate are flagged (`0` outliers found; max observed distance is `7.94 km`).
7. **Duplicates flagged in `outlet_neighbours`, never merged**: Potential duplicates (20 exact-coordinate pairs, 1 additional pair <=50m, 86 same-name+town pairs) are recorded in `outlet_neighbours` without deleting or merging rows because 10 of 21 `OA0800+` outlets have billing rows and 20 have visits.
8. **Zero-billing rows (`Units=0, Value=0`) retained with `billed = 0`**: All 41 zero-value billing rows are kept in `billing` for row conservation, marked `billed = 0` so they do not count as active billing months.
9. **Definition of "last month" (`AS_OF_MONTH`)**: `AS_OF_MONTH` defaults to the latest month in billing (`2026-07`); `last_month_*` refers to `AS_OF_MONTH` and `prev_month_*` refers to the immediately preceding calendar month (`2026-06`).
10. **MoM change is `NULL` when `prev_month_value == 0`**: Percentage month-over-month change is undefined when the prior month had zero billing, so it is stored as `NULL` rather than infinity or 0%.
11. **`purpose_remark_conflict` covers both `Order` and `Collection`**: Visits with `Purpose` in `{Order, Collection}` and `Remarks` in `{shop closed, owner not available}` are flagged (174 total: 89 Order, 85 Collection) because neither transaction can complete at a closed shop.
12. **Visit `integrity_score` formula**: Computed as `max(0, 100 - 10 * no_gps_evidence - 15 * sum(8 behavioral flags))`, giving clean historical visits `90` (reflecting missing GPS) and penalizing each behavioral anomaly by 15 points.


## Phase 2: Domain Logic & Beat Planning Assumptions

13. **Effective visit definition**: A visit is "effective" (a real conversation plausibly happened) if `Remarks` is neither `"shop closed"` nor `"owner not available"` and `odd_hour == 0` (configurable via `BeatConfig.failed_visit_remarks` and `exclude_odd_hour_from_effective`). Failed attempts do not reset the visit clock so the outlet is retried promptly.
14. **Value tiers (`A`/`B`/`C`/`D`)**: Based on 6-month billing value rank percentile (`value_rank_pct`): `A` = top 20% (`>= 0.80`), `B` = next 30% (`0.50–0.799`), `C` = billed but bottom 50% (`< 0.50`), `D` = `Never billed` or `total_6m_value == 0`.
15. **Target visit cadence**: Tier `A` = every `7` days, `B` = `14` days, `C` = `30` days, `D` = `60` days.
16. **Priority scoring weights (0–100 scale)**:
    - `Value at stake (35 pts)`: within-territory percentile of `0.6 * avg_3m_value + 0.4 * last_month_value`.
    - `Risk (30 pts)`: `Lapsing` outlets score 70–100% of weight (scaled by territory value); `Active` outlets declining `<= -30%` MoM score 50–90% of weight; regular billers (`>= 4/6` months) with `Rs 0` in the latest month score 85%.
    - `Overdue (25 pts)`: `days_since_effective / cadence_target` capped at `1.5x` (never-visited outlets receive full 25 pts).
    - `Opportunity (10 pts)`: `Active` outlets growing `>= +15%` MoM receive 5–10 pts.
    - `Penalties`: `-40` pts if effectively visited within the last `3` days (and hard-excluded from `plan_beat`), `-20` pts if `Never billed`/`Dormant` AND `recorded_status` is `Inactive`/`Dormant`.
17. **Reactivation slot cap (`REACTIVATION_SLOTS = 1`)**: At most 1 `Never billed` or `Dormant` outlet is allowed per daily beat so BDMs focus on revenue-generating/lapsing accounts while keeping controlled reactivation coverage.
18. **No outstanding balance or SKU/model data**: `billing-monthly.csv` only provides monthly `Units` and `Value` per outlet, with no invoice aging, credit balance, or SKU/model breakdown. Accordingly, the outlet card uses `ASP = Value / Units` as a product-mix proxy and does not fabricate receivables or SKU stockouts.
19. **`Multi-Yard` checklist (`assumed, needs confirmation`)**: The dataset does not define `Multi-Yard`; we assume it represents an owner operating multiple selling points/yards under one code, so the checklist asks which yard is dragging and requests a yard-wise order split. Marked `assumed: true` in `src/domain/checklists.json`.


## Phase 3: FastAPI Backend & Visit Recording Assumptions

20. **No real authentication in prototype**: The BDM selects their name/code directly in the app; production deployment would integrate corporate SSO or mobile OTP authentication.
21. **Server clock is the source of truth**: `checkin_at` and `completed_at` are stamped in UTC by the server (`duration_seconds = completed_at - checkin_at`), while `client_time` is stored separately for audit/offline-sync reconciliation. Display helpers convert UTC to `Asia/Kolkata`.
22. **GPS rules are recorded, not enforced**: Check-ins with missing GPS (`not_provided`), low accuracy (`> 100 m`), far distance (`> BEATWISE_CHECKIN_RADIUS_M`), or outlets lacking GPS (`outlet_has_no_gps`) all succeed with `200 OK` and record `gps_status` so field reps are never blocked; Phase 5 will surface these as manager review flags.
23. **One open visit per BDM**: `POST /api/visits/checkin` returns `409 Conflict` if the BDM already has an uncompleted visit, unless it is an idempotent replay of the same client-generated `id`.
24. **Attempts separated from conversations**: Completing a visit with `outcome` in `{shop_closed, owner_unavailable}` sets `is_attempt = 1` (checklist responses optional), keeping failed attempts distinct from productive conversations in `day-summary`.
25. **Append-only operational tables**: All API writes target `app_visits` and `app_checklist_responses`; historical Phase 1 tables (`outlets`, `bdms`, `billing`, `visits`, etc.) are strictly read-only.


## Phase 4: Mobile-First Web UI Assumptions

26. **Planning date vs. wall-clock time**: The Beat screen displays the API's `BEATWISE_AS_OF` (`2026-08-01`) clearly labelled `"Planning date"`, while live check-in/completion timestamps use the server's UTC wall clock (`My Day` queries both the planning date and today's UTC date so live visits appear immediately).
27. **No authentication**: Profile selection is stored in `localStorage` (`beatwise.bdm`) with a `"Demo: no login"` note and a `"Switch"` link in the header.
28. **Offline resilience without a service worker**: Writes (`checkin`, `complete`) are queued in `localStorage` (`beatwise.queue`) on network/5xx failure and replayed idempotently with exponential backoff and `online` event listeners. Reads (`bdms`, `beat`, `outlet`, `summary`) cache their last successful response in `localStorage` and display `"Showing saved copy (offline)"` when unreachable.
29. **Demo location tool (`?demo=1`)**: Strictly for laptop/video demonstration; when active, a persistent `"Demo location mode active — not real GPS"` banner is shown so simulated coordinates are never mistaken for real field GPS.


## Phase 5: Visit Trust, Flags & Manager View Assumptions

30. **Trust thresholds (in `src/domain/config.py`)**:
    - `checkin_radius_m = 150 m`, `max_gps_accuracy_m = 100 m`, `neighbour_ambiguity_radius_m = 50 m`.
    - `min_conversation_seconds = 180 s` (3 min), `very_short_conversation_seconds = 60 s` (1 min).
    - `max_travel_speed_kmh = 80 km/h`, or `< 3 min` and `> 500 m` between different outlets (`impossible_travel`).
    - `repeated_coords_min_distance_m = 200 m` (5-decimal coordinate match across distant outlets).
    - `odd_hour_start = 8`, `odd_hour_end = 20` evaluated in `Asia/Kolkata` (`IST`), not UTC.
    - `attempt_pattern_count = 3` within `attempt_pattern_days = 30` across both `app_visits` and historical `visits`.
    - `open_visit_stale_hours = 4.0` hours.
31. **What "Location verified" does NOT prove**: It only means the phone reported a position within 150 m with accuracy ≤ 100 m (and neighbour confirmation if within 50 m). It does **not** prove against a deliberately spoofed GPS, shared devices, or another person carrying the phone.
32. **Flags never block**: All check-ins and completions succeed regardless of GPS signal, distance, or timing; flags only grade and invite a short BDM explanation.
33. **Thin manager view & demo seed data**: `/manager.html` is intentionally read-only and minimal (answering only who is visited, time allocation, neighbour clusters, and master data fixes). `scripts/seed_demo_visits.py` generates deterministic `source='demo_seed'` rows for demonstration, clearly marked with a `DEMO DATA` banner, and `scripts/clear_demo_visits.py` removes only `demo_seed` rows.
