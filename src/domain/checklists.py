"""Outlet-type-specific 5-item BDM conversation checklists."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from src.domain.config import BeatConfig, DEFAULT_CONFIG
from src.domain.snapshot import outlet_snapshot

_CHECKLIST_PATH = Path(__file__).resolve().parent / "checklists.json"


def load_checklist_templates() -> dict[str, dict[str, Any]]:
    """Load checklist templates from checklists.json."""
    with _CHECKLIST_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def _fmt_inr(value: int | float) -> str:
    v = float(value)
    if v >= 100000:
        return f"Rs {v / 100000:.1f}L"
    if v >= 1000:
        return f"Rs {v / 1000:.0f}K"
    return f"Rs {int(round(v))}"


def checklist_for(
    conn: sqlite3.Connection,
    outlet_code: str,
    as_of: str | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
) -> dict[str, Any]:
    """Return the outlet's checklist (<=5 items) with dynamic hints populated from snapshot."""
    snap = outlet_snapshot(conn, outlet_code, as_of=as_of, config=config)
    templates = load_checklist_templates()

    outlet_type = snap["identity"]["type"]
    if outlet_type not in templates:
        raise ValueError(f"No checklist template for outlet type: {outlet_type!r}")

    tpl = templates[outlet_type]
    perf = snap["performance"]
    b_state = snap["identity"]["billing_state"]

    prev_u = perf["prev_month_units"]
    last_u = perf["last_month_units"]
    mom = perf["mom_change_pct"]
    asp_last = perf["asp_last_month"]
    asp_prev = perf["asp_prev_month"]
    asp_chg = perf["asp_change_pct"]

    if prev_u == 0 and last_u == 0:
        review_hint = f"No billing in prev or latest month ({b_state})."
    elif mom is not None:
        sign = "+" if mom >= 0 else ""
        review_hint = (
            f"Prev {prev_u} units ({_fmt_inr(perf['prev_month_value'])}) -> "
            f"Latest {last_u} units ({_fmt_inr(perf['last_month_value'])}), {sign}{mom:.0f}% MoM"
        )
    else:
        review_hint = (
            f"Prev {prev_u} units -> Latest {last_u} units ({_fmt_inr(perf['last_month_value'])})"
        )

    if outlet_type in ("Mobile Specialist", "Premium Reseller") and asp_last is not None:
        if asp_prev is not None and asp_chg is not None:
            sign = "+" if asp_chg >= 0 else ""
            review_hint += f"; ASP {_fmt_inr(asp_prev)} -> {_fmt_inr(asp_last)} ({sign}{asp_chg:.0f}%)"
        else:
            review_hint += f"; ASP {_fmt_inr(asp_last)}"

    items = []
    for idx, raw_item in enumerate(tpl["items"], start=1):
        item = dict(raw_item)
        if idx == 1:
            item["hint"] = review_hint
        elif idx == 2 and b_state == "Lapsing":
            item["hint"] = "Lapsing: ask why orders stopped after previous billing."
        elif idx == 5 and mom is not None and mom >= config.growth_threshold_pct:
            item["hint"] = f"Growing +{mom:.0f}% MoM: propose scaling up order volume."
        items.append(item)

    return {
        "outlet_code": outlet_code,
        "outlet_type": outlet_type,
        "assumed": bool(tpl.get("assumed", False)),
        "assumption_note": tpl.get("assumption_note"),
        "items": items,
    }
