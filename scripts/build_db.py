"""Build cleaned SQLite database, CSV exports, and data_audit.md from data/raw/."""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.audit import generate_audit_report
from src.cleaning import (
    build_data_issues,
    clean_bdms,
    clean_billing,
    clean_outlets,
    clean_visits,
    compute_outlet_metrics,
    detect_outlet_neighbours,
)


def build_all(
    raw_dir: Path | None = None,
    processed_dir: Path | None = None,
    reports_dir: Path | None = None,
    as_of_month: str | None = None,
) -> dict[str, pd.DataFrame]:
    """Run the full deterministic cleaning pipeline and write outputs."""
    raw_dir = raw_dir or (ROOT / "data" / "raw")
    processed_dir = processed_dir or (ROOT / "data" / "processed")
    reports_dir = reports_dir or (ROOT / "reports")

    processed_dir.mkdir(parents=True, exist_ok=True)
    reports_dir.mkdir(parents=True, exist_ok=True)

    # Read all CSVs with dtype=str first, preserving empty strings cleanly
    outlets_raw = pd.read_csv(raw_dir / "outlets.csv", dtype=str, keep_default_na=False)
    bdms_raw = pd.read_csv(raw_dir / "bdms.csv", dtype=str, keep_default_na=False)
    billing_raw = pd.read_csv(raw_dir / "billing-monthly.csv", dtype=str, keep_default_na=False)
    visits_raw = pd.read_csv(raw_dir / "visit-log.csv", dtype=str, keep_default_na=False)

    outlets = clean_outlets(outlets_raw)
    bdms = clean_bdms(bdms_raw)
    billing = clean_billing(billing_raw, set(outlets["outlet_code"]))

    if as_of_month is None:
        as_of_month = os.environ.get("AS_OF_MONTH") or str(billing["month"].max())

    outlet_metrics = compute_outlet_metrics(outlets, billing, as_of_month=as_of_month)
    outlet_neighbours = detect_outlet_neighbours(outlets)
    visits = clean_visits(visits_raw, outlets, bdms, outlet_metrics)
    data_issues = build_data_issues(outlets, bdms, billing, visits, outlet_metrics)

    tables = {
        "outlets": outlets,
        "bdms": bdms,
        "billing": billing,
        "visits": visits,
        "outlet_metrics": outlet_metrics,
        "outlet_neighbours": outlet_neighbours,
        "data_issues": data_issues,
    }

    # Write cleaned CSVs (deterministic LF line endings)
    for name, df in tables.items():
        df.to_csv(processed_dir / f"{name}.csv", index=False, lineterminator="\n")

    # Write SQLite DB atomically from a fresh file for strict idempotency
    db_path = processed_dir / "app.db"
    tmp_db = processed_dir / "app.db.tmp"
    if tmp_db.exists():
        tmp_db.unlink()

    conn = sqlite3.connect(tmp_db)
    try:
        for name, df in tables.items():
            df.to_sql(name, conn, if_exists="replace", index=False)

        cur = conn.cursor()
        cur.execute("CREATE INDEX idx_visits_outlet ON visits(outlet_code)")
        cur.execute("CREATE INDEX idx_visits_bdm_date ON visits(bdm_code, visit_date)")
        cur.execute("CREATE INDEX idx_billing_outlet_month ON billing(outlet_code, month)")
        cur.execute("CREATE INDEX idx_neighbours_outlet ON outlet_neighbours(outlet_code)")
        cur.execute("CREATE INDEX idx_issues_entity ON data_issues(entity, entity_id)")
        conn.commit()
    finally:
        conn.close()

    tmp_db.replace(db_path)

    report_md = generate_audit_report(
        outlets=outlets,
        bdms=bdms,
        billing=billing,
        visits=visits,
        outlet_metrics=outlet_metrics,
        outlet_neighbours=outlet_neighbours,
        data_issues=data_issues,
        as_of_month=as_of_month,
    )
    (reports_dir / "data_audit.md").write_text(report_md, encoding="utf-8", newline="\n")

    return tables


def main() -> None:
    parser = argparse.ArgumentParser(description="Build BeatWise SQLite DB and audit report.")
    parser.add_argument(
        "--as-of-month",
        default=None,
        help="Reference month YYYY-MM (default: AS_OF_MONTH env var or latest billing month).",
    )
    args = parser.parse_args()
    tables = build_all(as_of_month=args.as_of_month)
    for name, df in tables.items():
        print(f"Wrote {name}: {len(df)} rows")


if __name__ == "__main__":
    main()
