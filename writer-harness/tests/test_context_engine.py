"""Tests for the Geopolitical Context Engine (Kremlin Context Module v1).

Coverage:
  1. GeopoliticalContextState — model validation, clamping, derived metrics.
  2. build_baseline() — correct preset values and derived metric ranges.
  3. update_geopolitical_context() — drift and event-driven spikes.
  4. apply_gcs_to_trajectory() — CostBalances + HimState integration.
  5. MustEvent generation — correct threshold triggering.
  6. tick_context() — end-to-end convenience helper.
  7. TrajectoryState — new fields round-trip through storage.
"""

from __future__ import annotations

import random
import json
import pytest
from pathlib import Path

from harness.consequence.models import (
    GeopoliticalContextState,
    OffscreenEvent,
    MustEvent,
    TrajectoryState,
    CostBalances,
    HimState,
)
from harness.consequence.context_engine import (
    MODERN_RUSSIA_BASELINE,
    build_baseline,
    update_geopolitical_context,
    apply_gcs_to_trajectory,
    tick_context,
)
from harness.consequence.storage import save_trajectory_state, load_trajectory_state


# ---------------------------------------------------------------------------
# 1. GeopoliticalContextState — model validation and derived metrics
# ---------------------------------------------------------------------------

class TestGeopoliticalContextState:

    def test_raw_values_are_clamped_above_one(self):
        gcs = GeopoliticalContextState(war_intensity=2.5)
        assert gcs.war_intensity == 1.0

    def test_raw_values_are_clamped_below_zero(self):
        gcs = GeopoliticalContextState(public_stability=-0.3)
        assert gcs.public_stability == 0.0

    def test_derived_opsec_strictness_formula(self):
        gcs = GeopoliticalContextState(
            foreign_intel_attention=0.8,
            internal_security_paranoia=0.8,
            war_intensity=0.8,
        )
        expected = round(0.35 * 0.8 + 0.35 * 0.8 + 0.30 * 0.8, 4)
        assert gcs.opsec_strictness == pytest.approx(expected, abs=1e-4)

    def test_derived_protocol_pressure_formula(self):
        gcs = GeopoliticalContextState(
            internal_security_paranoia=1.0,
            media_control_intensity=0.5,
            war_intensity=0.5,
        )
        expected = round(0.50 * 1.0 + 0.30 * 0.5 + 0.20 * 0.5, 4)
        assert gcs.protocol_pressure == pytest.approx(expected, abs=1e-4)

    def test_derived_optics_sensitivity_formula(self):
        gcs = GeopoliticalContextState(
            media_control_intensity=0.9,
            public_stability=0.7,
            sanctions_pressure=0.75,
        )
        expected = round(0.50 * 0.9 + 0.30 * 0.7 + 0.20 * 0.75, 4)
        assert gcs.optics_sensitivity == pytest.approx(expected, abs=1e-4)

    def test_derived_scheduling_volatility_formula(self):
        gcs = GeopoliticalContextState(
            war_intensity=0.8,
            logistics_strain=0.55,
            internal_security_paranoia=0.85,
        )
        expected = round(0.45 * 0.8 + 0.30 * 0.55 + 0.25 * 0.85, 4)
        assert gcs.scheduling_volatility == pytest.approx(expected, abs=1e-4)

    def test_derived_leak_risk_formula(self):
        gcs = GeopoliticalContextState(
            elite_fragmentation=0.6,
            corruption_friction=0.65,
            foreign_intel_attention=0.8,
        )
        expected = round(0.45 * 0.6 + 0.35 * 0.65 + 0.20 * 0.8, 4)
        assert gcs.leak_risk == pytest.approx(expected, abs=1e-4)

    def test_derived_loyalty_test_frequency_formula(self):
        gcs = GeopoliticalContextState(
            elite_fragmentation=0.6,
            internal_security_paranoia=0.85,
            legal_repression_level=0.8,
        )
        expected = round(0.50 * 0.6 + 0.30 * 0.85 + 0.20 * 0.8, 4)
        assert gcs.internal_loyalty_test_frequency == pytest.approx(expected, abs=1e-4)

    def test_all_derived_in_unit_range(self):
        gcs = GeopoliticalContextState(**{k: v for k, v in MODERN_RUSSIA_BASELINE.items()
                                         if k != "war_active"})
        for attr in (
            "opsec_strictness", "protocol_pressure", "optics_sensitivity",
            "scheduling_volatility", "leak_risk", "internal_loyalty_test_frequency",
        ):
            val = getattr(gcs, attr)
            assert 0.0 <= val <= 1.0, f"{attr}={val} out of range"

    def test_zero_inputs_give_zero_derived(self):
        gcs = GeopoliticalContextState()
        assert gcs.opsec_strictness == 0.0
        assert gcs.protocol_pressure == 0.0
        assert gcs.leak_risk == 0.0

    def test_model_roundtrip_via_dict(self):
        original = GeopoliticalContextState(**{k: v for k, v in MODERN_RUSSIA_BASELINE.items()
                                               if k != "war_active"})
        dumped = original.model_dump()
        restored = GeopoliticalContextState(**dumped)
        assert restored.opsec_strictness == pytest.approx(original.opsec_strictness, abs=1e-6)
        assert restored.leak_risk == pytest.approx(original.leak_risk, abs=1e-6)


# ---------------------------------------------------------------------------
# 2. build_baseline() — preset initialisation
# ---------------------------------------------------------------------------

class TestBuildBaseline:

    def test_returns_gcs_instance(self):
        gcs = build_baseline()
        assert isinstance(gcs, GeopoliticalContextState)

    def test_war_active_is_true(self):
        assert build_baseline().war_active is True

    def test_war_intensity_matches_baseline(self):
        gcs = build_baseline()
        assert gcs.war_intensity == pytest.approx(MODERN_RUSSIA_BASELINE["war_intensity"])

    def test_derived_metrics_are_high_for_baseline(self):
        gcs = build_baseline()
        # With paranoia 0.85 and intel attention 0.80, opsec must be well above 0.5
        assert gcs.opsec_strictness > 0.50
        assert gcs.protocol_pressure > 0.50
        assert gcs.leak_risk > 0.40


# ---------------------------------------------------------------------------
# 3. update_geopolitical_context() — drift and events
# ---------------------------------------------------------------------------

class TestUpdateGeopoliticalContext:

    def test_drift_stays_within_bounds(self):
        rng = random.Random(42)
        gcs = build_baseline()
        for _ in range(100):
            gcs = update_geopolitical_context(gcs, dt_hours=24, rng=rng)
        for field in (
            "war_intensity", "sanctions_pressure", "elite_fragmentation",
            "public_stability", "foreign_intel_attention", "media_control_intensity",
            "internal_security_paranoia", "legal_repression_level",
            "corruption_friction", "logistics_strain", "leadership_health_rumor_level",
        ):
            val = getattr(gcs, field)
            assert 0.0 <= val <= 1.0, f"{field}={val} drifted out of [0,1]"

    def test_drift_is_small_per_step(self):
        rng = random.Random(99)
        gcs = build_baseline()
        original_wi = gcs.war_intensity
        updated = update_geopolitical_context(gcs, dt_hours=1, rng=rng)
        # In 1 hour, drift is tiny (max ±0.02 * 1/24 ≈ 0.0008 + reversion)
        assert abs(updated.war_intensity - original_wi) < 0.05

    def test_battlefield_spike_raises_war_intensity(self):
        rng = random.Random(0)
        gcs = GeopoliticalContextState(war_intensity=0.4)
        event = OffscreenEvent(
            id="ev1",
            type="battlefield_spike",
            severity=1.0,
        )
        updated = update_geopolitical_context(gcs, dt_hours=0, offscreen_events=[event], rng=rng)
        assert updated.war_intensity > 0.4

    def test_elite_arrest_raises_fragmentation(self):
        rng = random.Random(0)
        gcs = GeopoliticalContextState(elite_fragmentation=0.3)
        event = OffscreenEvent(id="ev2", type="elite_arrest", severity=1.0)
        updated = update_geopolitical_context(gcs, dt_hours=0, offscreen_events=[event], rng=rng)
        assert updated.elite_fragmentation > 0.3

    def test_event_effects_override_defaults(self):
        rng = random.Random(0)
        gcs = GeopoliticalContextState(war_intensity=0.2)
        # Provide an explicit effects override for sanctions_update that
        # targets war_intensity instead of the normal sanctions fields
        event = OffscreenEvent(
            id="ev3",
            type="sanctions_update",
            severity=1.0,
            effects={"war_intensity": 0.5},
        )
        updated = update_geopolitical_context(gcs, dt_hours=0, offscreen_events=[event], rng=rng)
        # war_intensity should have jumped by ~0.5 * 1.0 = 0.5 (from 0.2)
        assert updated.war_intensity > 0.5

    def test_derived_recomputed_after_update(self):
        rng = random.Random(0)
        gcs = GeopoliticalContextState(
            elite_fragmentation=0.1,
            corruption_friction=0.1,
            foreign_intel_attention=0.1,
        )
        event = OffscreenEvent(id="ev4", type="leak", severity=1.0)
        updated = update_geopolitical_context(gcs, dt_hours=0, offscreen_events=[event], rng=rng)
        # leak event raises elite_fragmentation and foreign_intel_attention
        # so leak_risk should also rise
        assert updated.leak_risk > gcs.leak_risk

    def test_severity_zero_event_has_minimal_effect(self):
        rng = random.Random(0)
        gcs = GeopoliticalContextState(war_intensity=0.5)
        event = OffscreenEvent(id="ev5", type="battlefield_spike", severity=0.0)
        updated = update_geopolitical_context(gcs, dt_hours=0, offscreen_events=[event], rng=rng)
        # Zero severity → delta contribution is 0; only drift (also 0 at dt=0)
        assert abs(updated.war_intensity - 0.5) < 0.001

    def test_no_events_no_drift_at_zero_time(self):
        rng = random.Random(0)
        gcs = GeopoliticalContextState(war_intensity=0.5, elite_fragmentation=0.3)
        updated = update_geopolitical_context(gcs, dt_hours=0, rng=rng)
        # dt_hours=0 means drift_max=0 and reversion_rate=0 → values unchanged
        assert updated.war_intensity == pytest.approx(0.5, abs=1e-6)
        assert updated.elite_fragmentation == pytest.approx(0.3, abs=1e-6)


# ---------------------------------------------------------------------------
# 4. apply_gcs_to_trajectory() — CostBalances and HimState integration
# ---------------------------------------------------------------------------

class TestApplyGCSToTrajectory:

    def test_surveillance_raised_to_opsec_strictness(self):
        gcs = GeopoliticalContextState(
            foreign_intel_attention=0.9,
            internal_security_paranoia=0.9,
            war_intensity=0.9,
        )
        state = TrajectoryState()
        old_surv = state.cost_balances.surveillance_intensity
        apply_gcs_to_trajectory(gcs, state)
        assert state.cost_balances.surveillance_intensity >= gcs.opsec_strictness
        assert state.cost_balances.surveillance_intensity >= old_surv

    def test_protocol_strictness_raised_to_protocol_pressure(self):
        gcs = GeopoliticalContextState(
            internal_security_paranoia=1.0,
            media_control_intensity=1.0,
            war_intensity=1.0,
        )
        state = TrajectoryState()
        apply_gcs_to_trajectory(gcs, state)
        assert state.cost_balances.protocol_strictness >= gcs.protocol_pressure

    def test_resource_scarcity_raised_to_logistics_strain(self):
        gcs = GeopoliticalContextState(logistics_strain=0.9)
        state = TrajectoryState()
        apply_gcs_to_trajectory(gcs, state)
        assert state.cost_balances.resource_scarcity >= 0.9

    def test_gcs_never_lowers_existing_cost_balance(self):
        # Pre-set a high existing value; GCS lower value must not reduce it
        gcs = GeopoliticalContextState(logistics_strain=0.1)
        state = TrajectoryState()
        state.cost_balances = CostBalances(resource_scarcity=0.8)
        apply_gcs_to_trajectory(gcs, state)
        assert state.cost_balances.resource_scarcity == pytest.approx(0.8, abs=0.01)

    def test_him_operational_caution_raised_by_protocol_pressure(self):
        gcs = GeopoliticalContextState(
            internal_security_paranoia=1.0,
            media_control_intensity=1.0,
            war_intensity=1.0,
        )
        state = TrajectoryState()
        old_caution = state.him.operational_caution
        apply_gcs_to_trajectory(gcs, state)
        assert state.him.operational_caution >= old_caution

    def test_high_leak_risk_sharpens_suspicion(self):
        # Set fields so leak_risk >= 0.60
        gcs = GeopoliticalContextState(
            elite_fragmentation=0.9,
            corruption_friction=0.9,
            foreign_intel_attention=0.9,
        )
        assert gcs.leak_risk >= 0.60
        state = TrajectoryState()
        old_suspicion = state.him.curiosity_vs_suspicion
        apply_gcs_to_trajectory(gcs, state)
        # Suspicion should increase (curiosity_vs_suspicion goes more negative)
        assert state.him.curiosity_vs_suspicion <= old_suspicion

    def test_institutional_gravity_formula(self):
        gcs = GeopoliticalContextState(
            internal_security_paranoia=0.8,
            elite_fragmentation=0.6,
        )
        state = TrajectoryState()
        apply_gcs_to_trajectory(gcs, state)
        expected_floor = 0.6 * 0.8 + 0.4 * 0.6
        assert state.cost_balances.institutional_gravity >= expected_floor - 0.001


# ---------------------------------------------------------------------------
# 5. MustEvent generation — threshold triggering
# ---------------------------------------------------------------------------

class TestMustEventGeneration:

    def _gcs_with_high_leak_risk(self) -> GeopoliticalContextState:
        """Return a GCS whose leak_risk >= 0.75."""
        return GeopoliticalContextState(
            elite_fragmentation=1.0,
            corruption_friction=1.0,
            foreign_intel_attention=1.0,
        )

    def _gcs_with_high_optics(self) -> GeopoliticalContextState:
        """Return a GCS whose optics_sensitivity >= 0.80."""
        return GeopoliticalContextState(
            media_control_intensity=1.0,
            public_stability=1.0,
            sanctions_pressure=1.0,
        )

    def _gcs_with_high_loyalty(self) -> GeopoliticalContextState:
        """Return a GCS whose internal_loyalty_test_frequency >= 0.75."""
        return GeopoliticalContextState(
            elite_fragmentation=1.0,
            internal_security_paranoia=1.0,
            legal_repression_level=1.0,
        )

    def test_opsec_tightening_emitted_when_leak_risk_high(self):
        gcs = self._gcs_with_high_leak_risk()
        assert gcs.leak_risk >= 0.75
        state = TrajectoryState()
        events = apply_gcs_to_trajectory(gcs, state)
        types = [e.event_type for e in events]
        assert "OPSEC_TIGHTENING" in types

    def test_optics_containment_emitted_when_optics_high(self):
        gcs = self._gcs_with_high_optics()
        assert gcs.optics_sensitivity >= 0.80
        state = TrajectoryState()
        events = apply_gcs_to_trajectory(gcs, state)
        types = [e.event_type for e in events]
        assert "OPTICS_CONTAINMENT" in types

    def test_loyalty_signal_emitted_when_loyalty_freq_high(self):
        gcs = self._gcs_with_high_loyalty()
        assert gcs.internal_loyalty_test_frequency >= 0.75
        state = TrajectoryState()
        events = apply_gcs_to_trajectory(gcs, state)
        types = [e.event_type for e in events]
        assert "LOYALTY_SIGNAL" in types

    def test_no_must_events_when_all_metrics_low(self):
        gcs = GeopoliticalContextState()  # all zeros
        state = TrajectoryState()
        events = apply_gcs_to_trajectory(gcs, state)
        assert events == []

    def test_must_events_have_non_empty_constraint(self):
        gcs = self._gcs_with_high_leak_risk()
        state = TrajectoryState()
        events = apply_gcs_to_trajectory(gcs, state)
        for e in events:
            assert e.constraint.strip() != ""
            assert e.triggered_by.strip() != ""

    def test_must_event_triggered_by_names_metric(self):
        gcs = self._gcs_with_high_leak_risk()
        state = TrajectoryState()
        events = apply_gcs_to_trajectory(gcs, state)
        opsec_events = [e for e in events if e.event_type == "OPSEC_TIGHTENING"]
        assert opsec_events
        assert "leak_risk" in opsec_events[0].triggered_by


# ---------------------------------------------------------------------------
# 6. tick_context() — convenience helper
# ---------------------------------------------------------------------------

class TestTickContext:

    def test_initialises_gcs_if_none(self):
        state = TrajectoryState()
        assert state.geopolitical_context is None
        tick_context(state, dt_hours=0)
        assert state.geopolitical_context is not None

    def test_gcs_is_baseline_on_first_tick(self):
        state = TrajectoryState()
        tick_context(state, dt_hours=0, rng=random.Random(0))
        gcs = state.geopolitical_context
        assert gcs is not None
        assert gcs.war_intensity == pytest.approx(MODERN_RUSSIA_BASELINE["war_intensity"], abs=0.05)

    def test_must_events_appended_to_state(self):
        state = TrajectoryState()
        state.geopolitical_context = GeopoliticalContextState(
            elite_fragmentation=1.0,
            corruption_friction=1.0,
            foreign_intel_attention=1.0,
        )
        events = tick_context(state, dt_hours=0, rng=random.Random(0))
        assert "OPSEC_TIGHTENING" in [e.event_type for e in state.must_events_pending]
        assert events is not None

    def test_successive_ticks_accumulate_must_events(self):
        state = TrajectoryState()
        state.geopolitical_context = GeopoliticalContextState(
            elite_fragmentation=1.0,
            corruption_friction=1.0,
            foreign_intel_attention=1.0,
        )
        tick_context(state, dt_hours=0, rng=random.Random(0))
        tick_context(state, dt_hours=0, rng=random.Random(1))
        # At least 2 OPSEC events should be in pending
        opsec_count = sum(
            1 for e in state.must_events_pending if e.event_type == "OPSEC_TIGHTENING"
        )
        assert opsec_count >= 2

    def test_offscreen_event_propagates_through_tick(self):
        state = TrajectoryState()
        state.geopolitical_context = GeopoliticalContextState(elite_fragmentation=0.1)
        event = OffscreenEvent(id="x1", type="elite_arrest", severity=1.0)
        tick_context(state, dt_hours=0, offscreen_events=[event], rng=random.Random(0))
        # Elite fragmentation should have risen
        assert state.geopolitical_context.elite_fragmentation > 0.1


# ---------------------------------------------------------------------------
# 7. TrajectoryState — new fields round-trip through storage
# ---------------------------------------------------------------------------

class TestTrajectoryStorageGCS:

    def test_gcs_survives_save_load_round_trip(self, tmp_path):
        state = TrajectoryState(storyline_id="gcs_test")
        state.geopolitical_context = build_baseline()
        state.must_events_pending = [
            MustEvent(
                event_type="OPSEC_TIGHTENING",
                description="test",
                constraint="narrow window",
                triggered_by="leak_risk=0.80",
            )
        ]
        save_trajectory_state(state, tmp_path)
        loaded = load_trajectory_state(tmp_path, "gcs_test")

        assert loaded.geopolitical_context is not None
        assert loaded.geopolitical_context.war_active is True
        assert loaded.geopolitical_context.war_intensity == pytest.approx(
            MODERN_RUSSIA_BASELINE["war_intensity"], abs=1e-4
        )
        assert len(loaded.must_events_pending) == 1
        assert loaded.must_events_pending[0].event_type == "OPSEC_TIGHTENING"

    def test_missing_gcs_loads_as_none(self, tmp_path):
        """States saved before GCS was added load without error, gcs=None."""
        raw = {
            "schema_version": 2,
            "storyline_id": "legacy",
            "phoenix": {},
            "him": {},
            "last_scene_outcomes": [],
            "unresolved_threads": [],
            "debts": [],
            "boundaries_crossed": [],
            "outcome_window": 10,
        }
        path = tmp_path / ".trajectory_legacy.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        loaded = load_trajectory_state(tmp_path, "legacy")
        assert loaded.geopolitical_context is None
        assert loaded.must_events_pending == []

    def test_new_cost_balance_fields_default_to_zero(self):
        state = TrajectoryState()
        assert state.cost_balances.surveillance_intensity == 0.0
        assert state.cost_balances.media_cycle_pressure == 0.0
        assert state.cost_balances.institutional_gravity == 0.0
        assert state.cost_balances.resource_scarcity == 0.0

    def test_gcs_derived_metrics_recomputed_on_load(self, tmp_path):
        """Derived metrics in storage are ignored; they are recomputed on load."""
        state = TrajectoryState(storyline_id="regen_test")
        state.geopolitical_context = GeopoliticalContextState(
            foreign_intel_attention=1.0,
            internal_security_paranoia=1.0,
            war_intensity=1.0,
        )
        save_trajectory_state(state, tmp_path)
        loaded = load_trajectory_state(tmp_path, "regen_test")
        gcs = loaded.geopolitical_context
        assert gcs is not None
        # With all three at 1.0, opsec = 0.35+0.35+0.30 = 1.0
        assert gcs.opsec_strictness == pytest.approx(1.0, abs=1e-4)
