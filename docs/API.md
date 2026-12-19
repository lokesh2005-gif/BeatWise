# BeatWise API Reference

Base URL: `http://localhost:8000` (interactive OpenAPI docs at `/docs`).

All errors return a consistent JSON envelope:

```json
{"error": {"code": "outlet_not_found", "message": "Unknown outlet code: OA9999"}}
```

## Endpoints

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/health` | Health status, DB path, `as_of` date, and table counts |
| `GET` | `/api/bdms` | List all 12 BDMs with territory, valid phone, and outlet count |
| `GET` | `/api/bdms/{bdm_code}/beat` | Prioritized daily beat (`date`, `size` 1–20, `lat`, `lon`, `explain`) + `today_progress` |
| `GET` | `/api/bdms/{bdm_code}/day-summary` | End-of-day counts: planned, visited, attempts, conversations, orders, field time |
| `GET` | `/api/outlets/search` | Search outlets by name, owner, or code (`q`, `bdm_code`, `limit`) |
| `GET` | `/api/outlets/nearby` | GPS-enabled outlets within `radius_m` sorted by haversine distance |
| `GET` | `/api/outlets/{outlet_code}` | Full outlet snapshot, dynamic 5-item checklist, and neighbours |
| `POST` | `/api/visits/checkin` | Idempotent check-in (client UUID), server timestamp, GPS status, neighbour check |
| `POST` | `/api/visits/{visit_id}/complete` | Complete visit with outcome, optional order/follow-up, and checklist responses |
| `GET` | `/api/visits` | List `app_visits` for `bdm_code` and `date` |
| `GET` | `/api/visits/{visit_id}` | Visit detail including checklist responses |

## End-to-End `curl` Flow (BDM002 — Madurai)

```bash
# 1. Fetch today's beat
curl -s "http://localhost:8000/api/bdms/BDM002/beat"

# 2. Inspect the first stop's snapshot & checklist
curl -s "http://localhost:8000/api/outlets/OA0215"

# 3. Check in at the outlet (client-generated UUID)
curl -s -X POST "http://localhost:8000/api/visits/checkin" \
  -H "Content-Type: application/json" \
  -d '{
    "id": "11111111-1111-4111-8111-111111111111",
    "bdm_code": "BDM002",
    "outlet_code": "OA0215",
    "lat": 9.9252,
    "lon": 78.1198,
    "accuracy_m": 12.0
  }'

# 4. Complete the visit with checklist answers
curl -s -X POST "http://localhost:8000/api/visits/11111111-1111-4111-8111-111111111111/complete" \
  -H "Content-Type: application/json" \
  -d '{
    "outcome": "ordered",
    "next_order_units": 10,
    "next_order_value": 1200000,
    "notes": "Confirmed replenishment order",
    "responses": [
      {"item_id": "ms_review", "value": "Discussed -74% MoM drop"},
      {"item_id": "ms_blocker", "value": "Allocation"}
    ]
  }'

# 5. View BDM day summary
curl -s "http://localhost:8000/api/bdms/BDM002/day-summary"
```


## Phase 5 Additions (Trust & Manager Endpoints)

- `POST /api/visits/checkin` and `POST /api/visits/{visit_id}/complete` now include a `trust` object (`location_status`, `conversation_status`, `trust_score`, `headline`, `flags`).
- `POST /api/visits/{visit_id}/complete` accepts optional `lat`, `lon`, `accuracy_m` and computes `distance_moved_during_visit_m`.
- `POST /api/visits/{visit_id}/confirm-outlet` confirms `confirmed_outlet_code` (`neighbour_confirmed = 1`) and recomputes trust.
- `POST /api/visits/{visit_id}/flags/{code}/reason` attaches a BDM explanation (max 200 chars) to a flag.
- `GET /api/visits/{visit_id}/trust` returns persisted trust verdict and flags.
- Read-only manager endpoints:
  - `GET /api/manager/trust-summary?start=&end=`
  - `GET /api/manager/time-allocation`
  - `GET /api/manager/neighbour-clusters`
  - `GET /api/manager/master-data-fixes`
  - `GET /api/manager/bdms/{bdm_code}/visits?start=&end=`
