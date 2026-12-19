# BeatWise — Field Sales Beat & Outlet Intelligence

Data engineering foundation for Tamil Nadu iPhone distribution field sales ("Today's Beat").

## Quick Start

```bash
pip install -r requirements.txt
make data
make test
```

On Windows without `make`:

```powershell
python scripts/build_db.py
python -m pytest -v
```

## Outputs

- `data/processed/app.db` — Cleaned SQLite database (`outlets`, `bdms`, `billing`, `visits`, `outlet_metrics`, `outlet_neighbours`, `data_issues`)
- `data/processed/*.csv` — Cleaned CSV exports
- `reports/data_audit.md` — Full data quality audit and visits-vs-billing analysis

## Manager View & Demo Data

- **Manager View:** Open `http://localhost:8000/manager.html` (read-only).
- **Seed / Clear Demo Visits:**
  ```bash
  python scripts/seed_demo_visits.py   # inserts ~114 demo_seed visits
  python scripts/clear_demo_visits.py  # removes only source='demo_seed' rows
  ```
- **Honest Limitations:**
  - *"Location verified"* means the phone reported a position within 150 m with accuracy ≤ 100 m; it is **not** proof against a deliberately spoofed GPS, shared devices, or someone else carrying the phone.
  - Seeded demo visits (`source='demo_seed'`) are generated test data and are flagged with a `DEMO DATA` banner in the manager view.
