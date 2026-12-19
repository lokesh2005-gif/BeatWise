"""Remove only source='demo_seed' visits and their dependent trust/checklist rows."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.db import get_db_path, open_connection


def clear_demo_visits(conn: sqlite3.Connection) -> int:
    """Delete demo_seed rows from app_visits, app_checklist_responses, visit_trust, visit_flags."""
    demo_ids = [
        r[0]
        for r in conn.execute("SELECT id FROM app_visits WHERE source = 'demo_seed'").fetchall()
    ]
    if not demo_ids:
        return 0

    placeholders = ",".join("?" for _ in demo_ids)
    for tbl in ("visit_flags", "visit_trust", "app_checklist_responses"):
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)
        ).fetchone()
        if exists:
            col = "visit_id"
            conn.execute(f"DELETE FROM {tbl} WHERE {col} IN ({placeholders})", demo_ids)

    conn.execute(f"DELETE FROM app_visits WHERE id IN ({placeholders})", demo_ids)
    conn.commit()
    return len(demo_ids)


def main() -> None:
    conn = open_connection(get_db_path())
    try:
        removed = clear_demo_visits(conn)
    finally:
        conn.close()
    print(f"Removed {removed} demo_seed visits.")


if __name__ == "__main__":
    main()
