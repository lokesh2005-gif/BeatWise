"""Transparent, explainable 0-100 priority scoring for outlets."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Any

from src.domain.config import BeatConfig, DEFAULT_CONFIG
from src.domain.visits import days_since_effective_visit


@dataclass(frozen=True)
class PriorityResult:
    outlet_code: str
    score: float
    tier: str
    billing_state: str
    days_since_effective: int | None
    cadence_target_days: int
    components: dict[str, float]
    reasons: list[str]
    is_reactivation_candidate: bool
    recently_visited_effectively: bool


def assign_tier(
    total_6m_value: int,
    value_rank_pct: float,
    billing_state: str,
    config: BeatConfig = DEFAULT_CONFIG,
) -> str:
    """Assign value tier A/B/C/D using 6-month billing value and rank percentile."""
    if billing_state == "Never billed" or total_6m_value <= 0:
        return "D"
    if value_rank_pct >= config.tier_a_min_pct:
        return "A"
    if value_rank_pct >= config.tier_b_min_pct:
        return "B"
    return "C"


def _fmt_inr(value: float | int) -> str:
    """Format INR values cleanly in Lakhs or thousands for BDM-readable reasons."""
    v = float(value)
    if v >= 100000:
        return f"Rs {v / 100000:.1f}L"
    if v >= 1000:
        return f"Rs {v / 1000:.0f}K"
    return f"Rs {int(round(v))}"


def _territory_value_percentiles(
    conn: sqlite3.Connection,
    town: str,
) -> dict[str, float]:
    """Compute within-territory percentile rank of blended value (0.6*avg_3m + 0.4*last_month)."""
    rows = conn.execute(
        """
        SELECT o.outlet_code, m.avg_3m_value, m.last_month_value
        FROM outlets o
        JOIN outlet_metrics m ON m.outlet_code = o.outlet_code
        WHERE o.town = ?
        """,
        (town,),
    ).fetchall()
    if not rows:
        return {}
    blended = [
        (r[0], 0.6 * float(r[1] or 0.0) + 0.4 * float(r[2] or 0.0))
        for r in rows
    ]
    n = len(blended)
    sorted_vals = sorted(v for _, v in blended)
    # Use average rank for ties, normalized to [0, 1]
    pct_map: dict[str, float] = {}
    for oc, val in blended:
        if val <= 0:
            pct_map[oc] = 0.0
            continue
        less_count = sum(1 for v in sorted_vals if v < val)
        eq_count = sum(1 for v in sorted_vals if v == val)
        rank = less_count + (eq_count + 1) / 2.0
        pct_map[oc] = rank / n
    return pct_map


def score_outlet(
    conn: sqlite3.Connection,
    outlet_code: str,
    as_of: str | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
    territory_pct_cache: dict[str, dict[str, float]] | None = None,
) -> PriorityResult:
    """Compute a 0-100 explainable priority score and human-readable reasons for one outlet."""
    ref_date = as_of or config.as_of_date
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        """
        SELECT o.*, m.last_month_value, m.prev_month_value, m.last_month_units,
               m.prev_month_units, m.mom_change_pct, m.avg_3m_value,
               m.months_billed_of_6, m.months_since_last_bill, m.billing_state,
               m.total_6m_value, m.value_rank_pct
        FROM outlets o
        JOIN outlet_metrics m ON m.outlet_code = o.outlet_code
        WHERE o.outlet_code = ?
        """,
        (outlet_code,),
    ).fetchone()
    if row is None:
        raise ValueError(f"Unknown outlet_code: {outlet_code!r}")
    data = dict(row)

    town = data["town"]
    if territory_pct_cache is not None:
        if town not in territory_pct_cache:
            territory_pct_cache[town] = _territory_value_percentiles(conn, town)
        terr_pct = territory_pct_cache[town].get(outlet_code, 0.0)
    else:
        terr_pct = _territory_value_percentiles(conn, town).get(outlet_code, 0.0)

    tier = assign_tier(
        total_6m_value=int(data["total_6m_value"] or 0),
        value_rank_pct=float(data["value_rank_pct"] or 0.0),
        billing_state=data["billing_state"],
        config=config,
    )
    cadence = config.cadence_days[tier]
    days_since = days_since_effective_visit(conn, outlet_code, ref_date, config)

    reasons: list[str] = []

    # 1. Value at stake
    value_score = round(config.weight_value * terr_pct, 2)
    if terr_pct >= 0.70 and (data["total_6m_value"] or 0) > 0:
        top_pct = max(1, int(round((1.0 - terr_pct) * 100)))
        reasons.append(f"Top {top_pct}% of {town} by recent billing value")

    # 2. Risk
    risk_score = 0.0
    b_state = data["billing_state"]
    last_val = int(data["last_month_value"] or 0)
    prev_val = int(data["prev_month_value"] or 0)
    mom = data["mom_change_pct"]
    months_billed = int(data["months_billed_of_6"] or 0)

    if b_state == "Lapsing":
        # Higher risk if it had strong prior billing
        risk_score = config.weight_risk * (0.7 + 0.3 * terr_pct)
        if prev_val > 0:
            reasons.append(f"Billed {_fmt_inr(prev_val)} in prev month, Rs 0 in latest (Lapsing)")
        else:
            reasons.append(f"Lapsing: billed {months_billed}/6 months but Rs 0 in latest month")
    elif b_state == "Active" and mom is not None and float(mom) <= config.decline_threshold_pct:
        # Scale from 50% to 100% of weight_risk based on severity
        severity = min(1.0, abs(float(mom)) / 80.0)
        risk_score = config.weight_risk * (0.5 + 0.4 * severity)
        reasons.append(
            f"Billing dropped {float(mom):.0f}% MoM ({_fmt_inr(prev_val)} -> {_fmt_inr(last_val)})"
        )
    elif months_billed >= 4 and last_val == 0:
        risk_score = max(risk_score, config.weight_risk * 0.85)
        reasons.append(f"Regular biller ({months_billed}/6 months) with Rs 0 in latest month")

    # 3. Overdue
    if days_since is None:
        overdue_ratio = 1.5
        overdue_score = config.weight_overdue
        reasons.append(f"No effective visit on record (target: every {cadence}d)")
    elif days_since <= config.recent_effective_cooldown_days:
        overdue_ratio = 0.0
        overdue_score = 0.0
    else:
        overdue_ratio = min(1.5, days_since / float(cadence))
        overdue_score = round(config.weight_overdue * min(1.0, overdue_ratio / 1.5), 2)
        if days_since >= cadence:
            reasons.append(f"Last real conversation {days_since} days ago (target: every {cadence}d)")

    # 4. Opportunity (rising billing)
    opp_score = 0.0
    if b_state == "Active" and mom is not None and float(mom) >= config.growth_threshold_pct:
        growth_factor = min(1.0, float(mom) / 100.0)
        opp_score = round(config.weight_opportunity * (0.5 + 0.5 * growth_factor), 2)
        reasons.append(f"Growing +{float(mom):.0f}% MoM ({_fmt_inr(prev_val)} -> {_fmt_inr(last_val)})")

    # 5. Penalties
    penalty = 0.0
    recently_visited = days_since is not None and days_since <= config.recent_effective_cooldown_days
    if recently_visited:
        penalty += config.penalty_recent_effective
        reasons.append(f"Visited effectively {days_since}d ago (within {config.recent_effective_cooldown_days}d cooldown)")

    is_reactivation = b_state in ("Never billed", "Dormant")
    if is_reactivation and data["recorded_status"] in ("Inactive", "Dormant"):
        penalty += config.penalty_dormant_inactive
        reasons.append(f"{b_state} & recorded {data['recorded_status']} (reactivation slot only)")
    elif is_reactivation and not reasons:
        reasons.append(f"{b_state} outlet (eligible via reactivation slot)")

    raw_total = value_score + risk_score + overdue_score + opp_score - penalty
    total = round(max(0.0, min(100.0, raw_total)), 2)

    if not reasons:
        reasons.append(f"Tier {tier} ({b_state}), {_fmt_inr(data['avg_3m_value'] or 0)} 3M avg")

    return PriorityResult(
        outlet_code=outlet_code,
        score=total,
        tier=tier,
        billing_state=b_state,
        days_since_effective=days_since,
        cadence_target_days=cadence,
        components={
            "value": round(value_score, 2),
            "risk": round(risk_score, 2),
            "overdue": round(overdue_score, 2),
            "opportunity": round(opp_score, 2),
            "penalty": round(penalty, 2),
        },
        reasons=reasons,
        is_reactivation_candidate=is_reactivation,
        recently_visited_effectively=recently_visited,
    )


def score_territory(
    conn: sqlite3.Connection,
    territory: str,
    as_of: str | None = None,
    config: BeatConfig = DEFAULT_CONFIG,
) -> list[PriorityResult]:
    """Score all outlets in a canonical territory, sorted by (-score, outlet_code)."""
    rows = conn.execute(
        "SELECT outlet_code FROM outlets WHERE town = ? ORDER BY outlet_code",
        (territory,),
    ).fetchall()
    cache: dict[str, dict[str, float]] = {}
    results = [
        score_outlet(conn, r[0], as_of=as_of, config=config, territory_pct_cache=cache)
        for r in rows
    ]
    return sorted(results, key=lambda x: (-x.score, x.outlet_code))
