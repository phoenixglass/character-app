"""context_engine — Geopolitical Context State update and integration.

Produces NUMBERS + RULES that feed existing engines.

No exposition is generated here about war, sanctions, or corruption.
Output is only:
  - constraint values (0..1 metrics)
  - MustEvents (binding scene beats)
  - modified CostBalances / HimState fields

The module does NOT narrate. It tightens.
"""

from __future__ import annotations

import random
from typing import List, Optional

from .models import (
    GeopoliticalContextState,
    OffscreenEvent,
    MustEvent,
    TrajectoryState,
    CostBalances,
    HimState,
)


# ---------------------------------------------------------------------------
# Baseline preset — "MODERN_RUSSIA_BASELINE"
# ---------------------------------------------------------------------------

MODERN_RUSSIA_BASELINE: dict = {
    "war_active": True,
    "war_intensity": 0.80,
    "sanctions_pressure": 0.75,
    "elite_fragmentation": 0.60,
    "public_stability": 0.70,
    "foreign_intel_attention": 0.80,
    "media_control_intensity": 0.90,
    "internal_security_paranoia": 0.85,
    "legal_repression_level": 0.80,
    "corruption_friction": 0.65,
    "logistics_strain": 0.55,
    "leadership_health_rumor_level": 0.20,
}

# Offscreen event type → which raw GCS fields it affects by default.
# Each entry is a dict of {field: base_delta}.  The delta is scaled by
# event.severity before being applied; individual events can override via
# their own effects dict.
_EVENT_DEFAULT_DELTAS: dict[str, dict[str, float]] = {
    "battlefield_spike": {
        "war_intensity": +0.12,
        "logistics_strain": +0.08,
        "internal_security_paranoia": +0.06,
        "foreign_intel_attention": +0.05,
    },
    "sanctions_update": {
        "sanctions_pressure": +0.10,
        "elite_fragmentation": +0.05,
        "corruption_friction": +0.04,
        "public_stability": -0.06,
    },
    "elite_arrest": {
        "elite_fragmentation": +0.12,
        "internal_security_paranoia": +0.08,
        "legal_repression_level": +0.06,
        "corruption_friction": -0.04,
    },
    "leak": {
        "elite_fragmentation": +0.10,
        "foreign_intel_attention": +0.10,
        "internal_security_paranoia": +0.08,
        "media_control_intensity": +0.06,
    },
    "public_unrest": {
        "public_stability": -0.12,
        "internal_security_paranoia": +0.08,
        "media_control_intensity": +0.06,
        "legal_repression_level": +0.05,
    },
    "intl_summit": {
        "foreign_intel_attention": +0.10,
        "media_control_intensity": +0.08,
        "public_stability": +0.04,
        "logistics_strain": +0.05,
    },
    "security_incident": {
        "internal_security_paranoia": +0.12,
        "foreign_intel_attention": +0.08,
        "logistics_strain": +0.06,
        "public_stability": -0.05,
    },
    "propaganda_cycle_shift": {
        "media_control_intensity": +0.08,
        "public_stability": +0.05,
        "elite_fragmentation": -0.03,
    },
}

# Raw float fields that can drift (excludes war_active bool)
_DRIFTABLE_FIELDS = (
    "war_intensity", "sanctions_pressure", "elite_fragmentation",
    "public_stability", "foreign_intel_attention", "media_control_intensity",
    "internal_security_paranoia", "legal_repression_level", "corruption_friction",
    "logistics_strain", "leadership_health_rumor_level",
)

# Derived fields that are recomputed, not drifted
_DERIVED_FIELDS = frozenset((
    "opsec_strictness", "protocol_pressure", "optics_sensitivity",
    "scheduling_volatility", "leak_risk", "internal_loyalty_test_frequency",
))

# Threshold for MustEvent generation
_MUST_OPSEC_THRESHOLD = 0.75
_MUST_OPTICS_THRESHOLD = 0.80
_MUST_LOYALTY_THRESHOLD = 0.75


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------

def build_baseline() -> GeopoliticalContextState:
    """Return a fresh GeopoliticalContextState initialised from MODERN_RUSSIA_BASELINE."""
    return GeopoliticalContextState(**MODERN_RUSSIA_BASELINE)


def update_geopolitical_context(
    state: GeopoliticalContextState,
    dt_hours: float,
    offscreen_events: Optional[List[OffscreenEvent]] = None,
    *,
    rng: Optional[random.Random] = None,
) -> GeopoliticalContextState:
    """Apply slow drift and any offscreen events; return updated GCS.

    Args:
        state:            Current GCS.
        dt_hours:         Time elapsed since last update (hours).
        offscreen_events: Events that happened off-page this interval.
        rng:              Optional seeded Random for deterministic tests.

    Returns:
        A new GeopoliticalContextState with raw values updated and derived
        metrics recomputed.

    Rules:
        A) Slow drift: each raw variable shifts by ±0–0.02 per 24 h, with
           weak mean-reversion toward MODERN_RUSSIA_BASELINE.
        B) Event-driven spikes: events scale their deltas by severity.
        C) All values are clamped to [0..1].
    """
    rng = rng or random.Random()
    raw = state.model_dump()

    # A) Slow drift — proportional to dt_hours
    day_fraction = dt_hours / 24.0
    drift_max = 0.02 * day_fraction
    reversion_rate = 0.01 * day_fraction

    for field in _DRIFTABLE_FIELDS:
        current = float(raw[field])
        noise = rng.uniform(-drift_max, drift_max)
        baseline = float(MODERN_RUSSIA_BASELINE.get(field, 0.5))
        reversion = reversion_rate * (baseline - current)
        raw[field] = max(0.0, min(1.0, current + noise + reversion))

    # B) Event-driven spikes
    for event in (offscreen_events or []):
        # Use event's own effects if provided; fall back to type defaults
        deltas = dict(_EVENT_DEFAULT_DELTAS.get(event.type, {}))
        deltas.update(event.effects)  # event.effects overrides defaults
        for field, base_delta in deltas.items():
            if field in raw and field in _DRIFTABLE_FIELDS:
                raw[field] = max(
                    0.0, min(1.0, float(raw[field]) + base_delta * event.severity)
                )

    # Rebuild model so model_validator recomputes derived metrics
    return GeopoliticalContextState(**raw)


def apply_gcs_to_trajectory(
    gcs: GeopoliticalContextState,
    state: TrajectoryState,
) -> List[MustEvent]:
    """Map GCS derived metrics onto the existing engines in TrajectoryState.

    Integration points:
      A) CostBalances — raises surveillance, protocol, optics, gravity, scarcity
      B) HimState — raises operational_caution and sharpens suspicion
      D) Institution Watchers proxy — suspicion + leverage drift via HimState
      E) MustEvents — emitted when thresholds trip

    Returns a list of MustEvents (may be empty).  The caller should append
    these to state.must_events_pending.
    """
    cb = state.cost_balances

    # A) CostBalances — GCS can only raise, never lower
    new_cb = CostBalances(
        security_posture=cb.security_posture,
        protocol_strictness=max(cb.protocol_strictness, gcs.protocol_pressure),
        intimacy_risk=cb.intimacy_risk,
        leverage_balance=cb.leverage_balance,
        political_capital_spent=cb.political_capital_spent,
        surveillance_intensity=max(cb.surveillance_intensity, gcs.opsec_strictness),
        media_cycle_pressure=max(cb.media_cycle_pressure, gcs.optics_sensitivity),
        institutional_gravity=max(
            cb.institutional_gravity,
            0.6 * gcs.internal_security_paranoia + 0.4 * gcs.elite_fragmentation,
        ),
        resource_scarcity=max(cb.resource_scarcity, gcs.logistics_strain),
    )
    state.cost_balances = new_cb

    # B) HimState — protocol pressure raises operational_caution
    him_dict = state.him.model_dump()
    if gcs.protocol_pressure > him_dict["operational_caution"]:
        him_dict["operational_caution"] = min(
            1.0, max(him_dict["operational_caution"], gcs.protocol_pressure * 0.70)
        )

    # D) Institution Watchers proxy — high leak_risk sharpens suspicion
    if gcs.leak_risk >= 0.60:
        him_dict["operational_caution"] = min(
            1.0, him_dict["operational_caution"] + 0.05 * gcs.leak_risk
        )
        # Suspicion grows (curiosity_vs_suspicion shifts negative)
        him_dict["curiosity_vs_suspicion"] = max(
            -1.0,
            him_dict["curiosity_vs_suspicion"]
            - 0.03 * gcs.legal_repression_level,
        )

    state.him = HimState(**him_dict)

    # E) MustEvents — emitted when thresholds trip
    must_events: List[MustEvent] = []

    if gcs.leak_risk >= _MUST_OPSEC_THRESHOLD:
        must_events.append(MustEvent(
            event_type="OPSEC_TIGHTENING",
            description="privacy collapses; protocols tighten",
            constraint=(
                "Privacy window narrows: unmonitored contact is shortened or eliminated. "
                "At least one protocol check must appear. "
                "No informal channels or off-record conversation this scene."
            ),
            triggered_by=f"leak_risk={gcs.leak_risk:.3f} >= {_MUST_OPSEC_THRESHOLD}",
        ))

    if gcs.optics_sensitivity >= _MUST_OPTICS_THRESHOLD:
        must_events.append(MustEvent(
            event_type="OPTICS_CONTAINMENT",
            description="avoid exposure; control narrative",
            constraint=(
                "Any action that could be visible externally is forbidden. "
                "At least one beat must show a character's choice being constrained "
                "by public-facing optics — not stated, only enacted."
            ),
            triggered_by=f"optics_sensitivity={gcs.optics_sensitivity:.3f} >= {_MUST_OPTICS_THRESHOLD}",
        ))

    if gcs.internal_loyalty_test_frequency >= _MUST_LOYALTY_THRESHOLD:
        must_events.append(MustEvent(
            event_type="LOYALTY_SIGNAL",
            description="a ritual action that reassures the institution",
            constraint=(
                "At least one character must perform a procedural loyalty signal: "
                "cite a formal authority, defer visibly to protocol over personal preference, "
                "or execute a check that demonstrates institutional compliance. "
                "No explanation — show through action."
            ),
            triggered_by=(
                f"internal_loyalty_test_frequency="
                f"{gcs.internal_loyalty_test_frequency:.3f} >= {_MUST_LOYALTY_THRESHOLD}"
            ),
        ))

    return must_events


def tick_context(
    state: TrajectoryState,
    dt_hours: float,
    offscreen_events: Optional[List[OffscreenEvent]] = None,
    *,
    rng: Optional[random.Random] = None,
) -> List[MustEvent]:
    """Convenience: update GCS stored in TrajectoryState, apply integration.

    If state.geopolitical_context is None, initialises from baseline first.

    Updates state in-place; returns newly generated MustEvents (also
    appended to state.must_events_pending).
    """
    if state.geopolitical_context is None:
        state.geopolitical_context = build_baseline()

    state.geopolitical_context = update_geopolitical_context(
        state.geopolitical_context,
        dt_hours=dt_hours,
        offscreen_events=offscreen_events,
        rng=rng,
    )

    must_events = apply_gcs_to_trajectory(state.geopolitical_context, state)
    state.must_events_pending.extend(must_events)
    return must_events
