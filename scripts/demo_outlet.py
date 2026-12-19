"""Print an outlet's snapshot and 5-item checklist from data/processed/app.db."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.domain.checklists import checklist_for
from src.domain.config import DEFAULT_CONFIG
from src.domain.snapshot import outlet_snapshot


def main() -> None:
    parser = argparse.ArgumentParser(description="Print BeatWise outlet snapshot and checklist.")
    parser.add_argument("outlet_code", help="Outlet code, e.g. OA0815")
    parser.add_argument("--date", default=DEFAULT_CONFIG.as_of_date, help="Reference date YYYY-MM-DD")
    args = parser.parse_args()

    conn = sqlite3.connect(ROOT / "data" / "processed" / "app.db")
    try:
        snap = outlet_snapshot(conn, args.outlet_code, as_of=args.date)
        cl = checklist_for(conn, args.outlet_code, as_of=args.date)
    finally:
        conn.close()

    ident = snap["identity"]
    perf = snap["performance"]
    rel = snap["relationship"]
    ctx = snap["context"]

    print(f"Outlet Card: {ident['outlet_code']} — {ident['name']}")
    print("=" * 78)
    print(
        f"Type: {ident['type']} | Town: {ident['town']} | Owner: {ident['owner']} | "
        f"Phone: {ident['phone'] or 'N/A'}"
    )
    credit_str = "COD" if ident["is_cod"] else f"{ident['credit_days']} days"
    print(
        f"Credit: {credit_str} | Onboarded: {ident['onboarded_date']} | "
        f"Status: {ident['recorded_status']} vs Billing: {ident['billing_state']}"
        + (" [CONFLICT]" if ident["status_conflict"] else "")
    )
    print()
    print("Performance (as of " + str(perf["as_of_month"]) + "):")
    print(
        f"  Latest: {perf['last_month_units']} units, Rs {perf['last_month_value']:,} | "
        f"Prev: {perf['prev_month_units']} units, Rs {perf['prev_month_value']:,} | "
        f"MoM: {perf['mom_change_pct']}%"
    )
    print(
        f"  3M Avg: Rs {perf['avg_3m_value']:,.0f} | Months billed: {perf['months_billed_of_6']}/6 | "
        f"ASP prev->latest: {perf['asp_prev_month']} -> {perf['asp_last_month']}"
    )
    print("  6M Sparkline: " + " | ".join(f"{s['month']}:{s['units']}u" for s in perf["sparkline"]))
    print()
    print("Relationship:")
    lv = rel["last_effective_visit"]
    lv_str = f"{lv['visit_date']} ({lv['purpose']}: {lv['remarks'] or 'no remarks'})" if lv else "None"
    print(
        f"  Last effective visit: {lv_str} ({rel['days_since_effective_visit']}d ago)"
    )
    print(
        f"  Visits 30d/90d: {rel['visits_last_30d']}/{rel['visits_last_90d']} | "
        f"Recent failed attempts (30d): {len(rel['recent_failed_attempts'])}"
    )
    if ctx["neighbours"]:
        print("  Neighbours: " + ", ".join(f"{n['outlet_code']} ({n['name']}, {n['reason']})" for n in ctx["neighbours"]))
    if ctx["data_warnings"]:
        print("  Warnings: " + ", ".join(ctx["data_warnings"]))

    print()
    print(f"Checklist ({cl['outlet_type']}" + (" — ASSUMED, NEEDS CONFIRMATION" if cl["assumed"] else "") + "):")
    for i, item in enumerate(cl["items"], start=1):
        print(f"  {i}. {item['title']} [{item['response_type']}]")
        print(f"     Prompt: {item['prompt']}")
        if item["hint"]:
            print(f"     Hint: {item['hint']}")


if __name__ == "__main__":
    main()
