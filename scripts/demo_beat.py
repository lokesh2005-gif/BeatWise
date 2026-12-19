"""Print a BDM's planned daily beat from data/processed/app.db."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.domain.beat import plan_beat
from src.domain.config import DEFAULT_CONFIG


def main() -> None:
    parser = argparse.ArgumentParser(description="Print BeatWise daily beat for a BDM.")
    parser.add_argument("bdm_code", help="BDM code, e.g. BDM002")
    parser.add_argument("--date", default=DEFAULT_CONFIG.as_of_date, help="Planning date YYYY-MM-DD")
    parser.add_argument("--size", type=int, default=DEFAULT_CONFIG.default_beat_size, help="Beat size")
    args = parser.parse_args()

    conn = sqlite3.connect(ROOT / "data" / "processed" / "app.db")
    try:
        bdm = conn.execute(
            "SELECT name, territory FROM bdms WHERE bdm_code = ?", (args.bdm_code,)
        ).fetchone()
        if not bdm:
            raise SystemExit(f"Unknown BDM code: {args.bdm_code}")
        stops = plan_beat(conn, args.bdm_code, date=args.date, size=args.size)
    finally:
        conn.close()

    print(f"BeatWise Daily Beat — {args.bdm_code} ({bdm[0]}, {bdm[1]}) on {args.date}")
    print("=" * 78)
    for s in stops:
        dist = f"{s['distance_from_previous_km']:.2f} km" if s["distance_from_previous_km"] is not None else "n/a"
        print(
            f"#{s['rank']} [{s['outlet_code']}] {s['name']} ({s['type']}) | "
            f"Tier {s['tier']} | {s['billing_state']} | Score: {s['score']:.1f} | Prev dist: {dist}"
        )
        for reason in s["reasons"]:
            print(f"    - {reason}")
        if s["neighbour_warning"]:
            print(f"    ! NEIGHBOUR: {s['neighbour_warning']}")
        if s["data_warnings"]:
            print(f"    ! DATA: {', '.join(s['data_warnings'])}")


if __name__ == "__main__":
    main()
