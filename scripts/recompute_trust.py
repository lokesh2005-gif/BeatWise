"""Recompute visit_trust and visit_flags idempotently for all app_visits."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.api.db import get_db_path, open_connection, run_migrations
from src.domain.trust import recompute_all_trust


def main() -> None:
    db_path = get_db_path()
    conn = open_connection(db_path)
    try:
        run_migrations(conn)
        count = recompute_all_trust(conn)
    finally:
        conn.close()
    print(f"Recomputed trust verdicts for {count} app_visits.")


if __name__ == "__main__":
    main()
