"""Configuration defaults and override helpers for BeatWise domain logic."""

from __future__ import annotations

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class BeatConfig:
    """Immutable configuration for beat planning, priority scoring, and visit rules."""

    as_of_date: str = "2026-08-01"
    default_beat_size: int = 8

    # Value tiers based on 6-month billing value rank percentile
    tier_a_min_pct: float = 0.80  # Top 20%
    tier_b_min_pct: float = 0.50  # Next 30%

    # Target visit cadence in days per tier
    cadence_days: dict[str, int] = field(
        default_factory=lambda: {"A": 7, "B": 14, "C": 30, "D": 60}
    )

    # Beat composition constraints
    reactivation_slots: int = 1
    recent_effective_cooldown_days: int = 3

    # Behavioral & performance thresholds
    decline_threshold_pct: float = -30.0
    growth_threshold_pct: float = 15.0
    short_visit_minutes: int = 10

    # Effective visit definition
    failed_visit_remarks: tuple[str, ...] = ("shop closed", "owner not available")
    exclude_odd_hour_from_effective: bool = True

    # Priority scoring weights (0-100 scale)
    weight_value: float = 35.0
    weight_risk: float = 30.0
    weight_overdue: float = 25.0
    weight_opportunity: float = 10.0

    # Penalties
    penalty_recent_effective: float = 40.0
    penalty_dormant_inactive: float = 20.0

    def with_overrides(self, **kwargs) -> "BeatConfig":
        """Return a new BeatConfig with the specified fields overridden."""
        return replace(self, **kwargs)


DEFAULT_CONFIG = BeatConfig()
