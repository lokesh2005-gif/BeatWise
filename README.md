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
