"""Simulation comparing historical BDM visits against the BeatWise planner."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from src.domain.beat import plan_beat
from src.domain.config import BeatConfig, DEFAULT_CONFIG
from src.domain.priority import assign_tier


def run_backtest_simulation(
    conn: sqlite3.Connection,
    config: BeatConfig = DEFAULT_CONFIG,
) -> dict[str, Any]:
    """Compare real visit logs (2026-05..2026-07) with simulated planner beats."""
    conn.row_factory = sqlite3.Row

    # Map outlet_code -> tier & billing_state
    outlet_info: dict[str, dict[str, Any]] = {}
    for r in conn.execute(
        """
        SELECT o.outlet_code, o.town, m.total_6m_value, m.value_rank_pct, m.billing_state
        FROM outlets o
        JOIN outlet_metrics m ON m.outlet_code = o.outlet_code
        """
    ).fetchall():
        tier = assign_tier(
            int(r["total_6m_value"] or 0),
            float(r["value_rank_pct"] or 0.0),
            r["billing_state"],
            config,
        )
        outlet_info[r["outlet_code"]] = {
            "tier": tier,
            "billing_state": r["billing_state"],
            "town": r["town"],
        }

    bdms = [dict(r) for r in conn.execute("SELECT bdm_code, name, territory FROM bdms ORDER BY bdm_code").fetchall()]
    months = ["2026-05", "2026-06", "2026-07"]

    monthly_rows: list[dict[str, Any]] = []
    real_total_all = 0
    real_ab_all = 0
    real_never_all = 0
    sim_total_all = 0
    sim_ab_all = 0
    sim_never_all = 0

    for m in months:
        real_visits = conn.execute(
            "SELECT bdm_code, outlet_code, visit_date FROM visits WHERE substr(visit_date, 1, 7) = ?",
            (m,),
        ).fetchall()
        r_total = len(real_visits)
        r_ab = sum(1 for v in real_visits if outlet_info[v["outlet_code"]]["tier"] in ("A", "B"))
        r_never = sum(1 for v in real_visits if outlet_info[v["outlet_code"]]["billing_state"] == "Never billed")

        # Simulate 4 weekly beats per BDM in month m (on days 01, 08, 15, 22)
        s_total = 0
        s_ab = 0
        s_never = 0
        for b in bdms:
            for day in ("01", "08", "15", "22"):
                sim_date = f"{m}-{day}"
                stops = plan_beat(
                    conn,
                    b["bdm_code"],
                    date=sim_date,
                    size=config.default_beat_size,
                    config=config,
                )
                s_total += len(stops)
                s_ab += sum(1 for st in stops if st["tier"] in ("A", "B"))
                s_never += sum(1 for st in stops if st["billing_state"] == "Never billed")

        real_total_all += r_total
        real_ab_all += r_ab
        real_never_all += r_never
        sim_total_all += s_total
        sim_ab_all += s_ab
        sim_never_all += s_never

        monthly_rows.append(
            {
                "month": m,
                "real_visits": r_total,
                "real_ab_pct": round((r_ab / r_total) * 100.0, 1) if r_total else 0.0,
                "real_never_pct": round((r_never / r_total) * 100.0, 1) if r_total else 0.0,
                "sim_stops": s_total,
                "sim_ab_pct": round((s_ab / s_total) * 100.0, 1) if s_total else 0.0,
                "sim_never_pct": round((s_never / s_total) * 100.0, 1) if s_total else 0.0,
            }
        )

    # July Lapsing outlets reached in real visits vs first beat of July (2026-07-01)
    lapsing_july = {
        oc for oc, info in outlet_info.items() if info["billing_state"] == "Lapsing"
    }
    real_july_outlets = {
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT outlet_code FROM visits WHERE substr(visit_date, 1, 7) = '2026-07'"
        ).fetchall()
    }
    sim_july_first_beat: set[str] = set()
    for b in bdms:
        stops = plan_beat(conn, b["bdm_code"], date="2026-07-01", size=config.default_beat_size, config=config)
        sim_july_first_beat.update(st["outlet_code"] for st in stops)

    return {
        "monthly": monthly_rows,
        "overall": {
            "real_visits": real_total_all,
            "real_ab_pct": round((real_ab_all / real_total_all) * 100.0, 1) if real_total_all else 0.0,
            "real_never_pct": round((real_never_all / real_total_all) * 100.0, 1) if real_total_all else 0.0,
            "sim_stops": sim_total_all,
            "sim_ab_pct": round((sim_ab_all / sim_total_all) * 100.0, 1) if sim_total_all else 0.0,
            "sim_never_pct": round((sim_never_all / sim_total_all) * 100.0, 1) if sim_total_all else 0.0,
        },
        "july_lapsing": {
            "total_lapsing": len(lapsing_july),
            "real_july_reached": len(lapsing_july & real_july_outlets),
            "sim_first_beat_reached": len(lapsing_july & sim_july_first_beat),
        },
    }


def render_backtest_markdown(sim: dict[str, Any]) -> str:
    """Format simulation results into reports/beat_backtest.md."""
    ov = sim["overall"]
    jl = sim["july_lapsing"]
    lines = [
        "# BeatWise Planner Backtest Simulation",
        "",
        "> **Simulation Notice:** This report is a **simulation** comparing historical BDM visit logs (`2026-05`–`2026-07`) against what the BeatWise priority planner would have recommended on weekly sample dates (`01`, `08`, `15`, `22` of each month) using 6-month outlet value tiers and July lapsing status. It is a directional talking point, not a causal measurement.",
        "",
        "## 1. Overall Comparison (May–Jul 2026)",
        "",
        "| Metric | Real Visit Log | Simulated Planner |",
        "|---|---:|---:|",
        f"| Total visits / stops evaluated | {ov['real_visits']:,} | {ov['sim_stops']:,} |",
        f"| Share to Tier A+B outlets | {ov['real_ab_pct']:.1f}% | {ov['sim_ab_pct']:.1f}% |",
        f"| Share to Never-Billed outlets | {ov['real_never_pct']:.1f}% | {ov['sim_never_pct']:.1f}% |",
        "",
        "## 2. Month-by-Month Breakdown",
        "",
        "| Month | Real Visits | Real A+B % | Real Never-Billed % | Sim Stops | Sim A+B % | Sim Never-Billed % |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in sim["monthly"]:
        lines.append(
            f"| {r['month']} | {r['real_visits']:,} | {r['real_ab_pct']:.1f}% | {r['real_never_pct']:.1f}% | "
            f"{r['sim_stops']:,} | {r['sim_ab_pct']:.1f}% | {r['sim_never_pct']:.1f}% |"
        )

    lines.extend(
        [
            "",
            "## 3. Lapsing Outlet Coverage in July",
            "",
            f"- **Total Lapsing outlets (as of `2026-07`):** `{jl['total_lapsing']}`",
            f"- **Reached by real visits across all of July:** `{jl['real_july_reached']}` / `{jl['total_lapsing']}`",
            f"- **Included in the planner's very first beat of July (`2026-07-01`, 12 BDMs × 8 stops):** `{jl['sim_first_beat_reached']}` / `{jl['total_lapsing']}`",
            "",
            "## 4. Key Takeaways",
            "",
            f"1. **Focus shifts to revenue-generating outlets:** The planner directs **{ov['sim_ab_pct']:.1f}%** of stops to Tier A+B outlets, compared with only **{ov['real_ab_pct']:.1f}%** in the historical visit log.",
            f"2. **Dramatic cut in wasted trips:** Visits to Never-Billed outlets drop from **{ov['real_never_pct']:.1f}%** in reality to **{ov['sim_never_pct']:.1f}%** under the `REACTIVATION_SLOTS = 1` cap.",
            f"3. **Immediate risk triage:** On day 1 of July alone, the planner puts **{jl['sim_first_beat_reached']}** of the **{jl['total_lapsing']}** lapsing outlets directly onto BDM beats.",
            "4. **Controlled reactivation:** Never-billed and dormant outlets are not ignored—each BDM still gets up to 1 reactivation slot per beat, keeping prospecting disciplined.",
            "",
        ]
    )
    return "\n".join(lines)


def write_backtest_report(
    db_path: Path | str = "data/processed/app.db",
    out_path: Path | str = "reports/beat_backtest.md",
    config: BeatConfig = DEFAULT_CONFIG,
) -> dict[str, Any]:
    """Run simulation against SQLite DB and write reports/beat_backtest.md."""
    conn = sqlite3.connect(db_path)
    try:
        sim = run_backtest_simulation(conn, config=config)
    finally:
        conn.close()
    md = render_backtest_markdown(sim)
    Path(out_path).write_text(md, encoding="utf-8", newline="\n")
    return sim
