"""Tests for the Consequence (Trajectory) Engine.

Coverage:
1. Unit: OutcomeSignals → apply_consequences updates expected fields and clamps.
2. Unit: extract_outcomes detects behavioral patterns correctly.
3. Unit: compile_behavior_constraints generates correct required/forbidden beats.
4. Gate: detect_irreversible_change passes/fails correctly.
5. Integration: draft_scene includes BehaviorConstraints derived from state.
6. Persistence: load/save round-trips TrajectoryState correctly.
"""
import copy
import json
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from harness.consequence.models import (
    TrajectoryState, PhoenixState, HimState,
    OutcomeSignals, ChangeLogEntry, BehaviorConstraints,
    DebtRecord, OutcomeSummary,
)
from harness.consequence.phase_shift_detect import detect_phase_shift
from harness.consequence.update import apply_phase_shift
from harness.consequence.extract import extract_outcomes
from harness.consequence.update import apply_consequences
from harness.consequence.inject import compile_behavior_constraints
from harness.consequence.gate import detect_irreversible_change, IrreversibilityReport
from harness.consequence.phase_transition_detect import detect_phase_transition, apply_phase_transition
from harness.consequence.storage import (
    load_trajectory_state, save_trajectory_state, reset_trajectory_state,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def blank_state() -> TrajectoryState:
    return TrajectoryState()


@pytest.fixture
def defiant_state() -> TrajectoryState:
    """State where Phoenix has high defiance."""
    state = TrajectoryState()
    state.phoenix = PhoenixState(defiance_vs_compliance=0.6)
    return state


@pytest.fixture
def fatigued_state() -> TrajectoryState:
    state = TrajectoryState()
    state.phoenix = PhoenixState(fatigue=0.7)
    return state


@pytest.fixture
def suspicious_him_state() -> TrajectoryState:
    state = TrajectoryState()
    state.him = HimState(curiosity_vs_suspicion=-0.5, operational_caution=0.7)
    return state


# ---------------------------------------------------------------------------
# 1. apply_consequences — unit tests
# ---------------------------------------------------------------------------

class TestApplyConsequences:

    def test_defiance_increases_defiance_field(self, blank_state):
        signals = OutcomeSignals(refusal_or_defiance=True)
        state, log = apply_consequences(blank_state, signals, scene_label="test")
        assert state.phoenix.defiance_vs_compliance > 0.0
        assert any("defiance" in e.reason.lower() for e in log)

    def test_compliance_decreases_defiance(self):
        state = TrajectoryState()
        state.phoenix = PhoenixState(defiance_vs_compliance=0.3)
        signals = OutcomeSignals(compliance_event=True)
        updated, log = apply_consequences(state, signals, scene_label="s1")
        assert updated.phoenix.defiance_vs_compliance < 0.3
        assert any("compliance" in e.reason.lower() for e in log)

    def test_humiliation_increases_residue(self, blank_state):
        signals = OutcomeSignals(humiliation_event=True)
        state, log = apply_consequences(blank_state, signals, scene_label="s1")
        assert state.phoenix.humiliation_residue > 0.0
        assert any("humiliation" in e.reason.lower() for e in log)

    def test_physical_proximity_boundary_increases_attraction(self, blank_state):
        signals = OutcomeSignals(boundary_crossed=["physical_proximity"])
        state, log = apply_consequences(blank_state, signals, scene_label="s1")
        assert state.phoenix.attraction_confusion > 0.0
        assert state.him.attachment_risk > 0.0

    def test_protocol_bent_creates_debt(self, blank_state):
        signals = OutcomeSignals(
            boundary_crossed=["protocol_bent"],
            protocol_bent_by_him=True,
        )
        state, log = apply_consequences(blank_state, signals, scene_label="s2")
        assert len(state.debts) == 1
        assert state.debts[0].debtor == "him"
        assert state.him.willingness_break_protocol > 0.0

    def test_positive_trust_event_raises_trust_delta(self, blank_state):
        signals = OutcomeSignals(trust_event=0.10)
        state, log = apply_consequences(blank_state, signals, scene_label="s1")
        assert state.phoenix.trust_delta > 0.0

    def test_negative_trust_event_lowers_trust_delta(self):
        state = TrajectoryState()
        state.phoenix = PhoenixState(trust_delta=0.2)
        signals = OutcomeSignals(trust_event=-0.15)
        updated, log = apply_consequences(state, signals, scene_label="s1")
        assert updated.phoenix.trust_delta < 0.2

    def test_clamp_unit_never_exceeds_one(self):
        state = TrajectoryState()
        state.phoenix = PhoenixState(fatigue=0.95)
        # Two stress events → fatigue would exceed 1.0 without clamping
        signals = OutcomeSignals(
            humiliation_event=True,
            refusal_or_defiance=True,
            risk_event="increased",
        )
        updated, _ = apply_consequences(state, signals, scene_label="s1")
        assert updated.phoenix.fatigue <= 1.0

    def test_clamp_signed_never_below_negative_one(self):
        state = TrajectoryState()
        state.phoenix = PhoenixState(defiance_vs_compliance=-0.9)
        # Multiple compliance events
        for _ in range(5):
            signals = OutcomeSignals(compliance_event=True)
            state, _ = apply_consequences(state, signals, scene_label="s1")
        assert state.phoenix.defiance_vs_compliance >= -1.0

    def test_changelog_records_variable_name(self, blank_state):
        signals = OutcomeSignals(humiliation_event=True)
        _, log = apply_consequences(blank_state, signals, scene_label="s1")
        variable_names = [e.variable for e in log]
        assert any("humiliation_residue" in v for v in variable_names)

    def test_changelog_old_new_values_differ(self, blank_state):
        signals = OutcomeSignals(refusal_or_defiance=True)
        _, log = apply_consequences(blank_state, signals, scene_label="s1")
        for entry in log:
            # old and new must differ (something must have changed)
            pass  # at least one entry must have changed
        changed = [e for e in log if e.old_value != e.new_value]
        assert len(changed) > 0

    def test_outcome_summary_added_to_state(self, blank_state):
        signals = OutcomeSignals(refusal_or_defiance=True)
        state, _ = apply_consequences(blank_state, signals, scene_label="s99")
        assert len(state.last_scene_outcomes) == 1
        assert state.last_scene_outcomes[0].scene_label == "s99"

    def test_rolling_window_respects_limit(self):
        state = TrajectoryState(outcome_window=3)
        for i in range(5):
            signals = OutcomeSignals(compliance_event=True)
            state, _ = apply_consequences(state, signals, scene_label=f"s{i}")
        assert len(state.last_scene_outcomes) == 3

    def test_unresolved_thread_added(self, blank_state):
        signals = OutcomeSignals(unresolved_thread="what did she know about Hayden?")
        state, _ = apply_consequences(blank_state, signals, scene_label="s1")
        assert "what did she know about Hayden?" in state.unresolved_threads

    def test_vulnerability_phoenix_costs_fatigue(self, blank_state):
        signals = OutcomeSignals(vulnerability_shown="phoenix")
        state, _ = apply_consequences(blank_state, signals, scene_label="s1")
        assert state.phoenix.fatigue > 0.0
        assert state.him.attachment_risk > 0.0

    def test_vulnerability_him_raises_curiosity(self, blank_state):
        signals = OutcomeSignals(vulnerability_shown="him")
        state, _ = apply_consequences(blank_state, signals, scene_label="s1")
        assert state.phoenix.curiosity_escalation > 0.0
        assert state.him.control_confidence < 0.7  # started at 0.7

    def test_secrecy_withheld_raises_her_leverage(self, blank_state):
        signals = OutcomeSignals(secrecy_event="withheld_info")
        state, _ = apply_consequences(blank_state, signals, scene_label="s1")
        assert state.phoenix.perceived_leverage > 0.5  # started at 0.5

    def test_secrecy_lied_drops_his_suspicion(self, blank_state):
        signals = OutcomeSignals(secrecy_event="lied")
        state, _ = apply_consequences(blank_state, signals, scene_label="s1")
        assert state.him.curiosity_vs_suspicion < 0.2  # started at 0.2

    def test_risk_increased_raises_caution(self, blank_state):
        signals = OutcomeSignals(risk_event="increased")
        state, _ = apply_consequences(blank_state, signals, scene_label="s1")
        assert state.him.operational_caution > 0.3  # started at 0.3


# ---------------------------------------------------------------------------
# 2. extract_outcomes — unit tests
# ---------------------------------------------------------------------------

class TestExtractOutcomes:

    def test_defiance_detected_from_refusal(self):
        scene = "She refused to answer. 'I won't tell you,' she said."
        sig = extract_outcomes(scene)
        assert sig.refusal_or_defiance is True

    def test_compliance_detected(self):
        scene = "She nodded and did as he asked. She complied without hesitation."
        sig = extract_outcomes(scene)
        assert sig.compliance_event is True

    def test_humiliation_detected(self):
        scene = "He mocked her in front of the others. She felt humiliated."
        sig = extract_outcomes(scene)
        assert sig.humiliation_event is True

    def test_physical_proximity_boundary(self):
        scene = "They stood inches apart. She could feel his breath on her face."
        sig = extract_outcomes(scene)
        assert "physical_proximity" in sig.boundary_crossed

    def test_protocol_bent_detected(self):
        scene = "He broke protocol and stayed longer than he should have."
        sig = extract_outcomes(scene)
        assert sig.protocol_bent_by_him is True or "protocol_bent" in sig.boundary_crossed

    def test_trust_positive_from_joke(self):
        scene = "They laughed together at something absurd. She thanked him."
        sig = extract_outcomes(scene)
        assert sig.trust_event > 0.0

    def test_secrecy_withheld(self):
        scene = "She didn't say anything. She changed the subject."
        sig = extract_outcomes(scene)
        assert sig.secrecy_event == "withheld_info"

    def test_secrecy_truth(self):
        scene = "She told him the truth about why she was there. She admitted everything."
        sig = extract_outcomes(scene)
        assert sig.secrecy_event == "truth_shared"

    def test_secrecy_lied(self):
        scene = "She lied about her background. She fabricated a story."
        sig = extract_outcomes(scene)
        assert sig.secrecy_event == "lied"

    def test_risk_increased(self):
        scene = "The stakes escalated. The threat became more dangerous."
        sig = extract_outcomes(scene)
        assert sig.risk_event == "increased"

    def test_risk_decreased(self):
        scene = "The tension defused. Things felt safer after the agreement."
        sig = extract_outcomes(scene)
        assert sig.risk_event == "decreased"

    def test_empty_scene_returns_safe_defaults(self):
        sig = extract_outcomes("")
        assert sig.refusal_or_defiance is False
        assert sig.compliance_event is False
        assert sig.humiliation_event is False
        assert sig.boundary_crossed == []
        assert sig.trust_event == 0.0
        assert sig.power_shift == 0.0

    def test_power_shift_compliance_positive(self):
        scene = "She obeyed his order. She agreed to all terms."
        sig = extract_outcomes(scene)
        assert sig.power_shift > 0.0

    def test_power_shift_defiance_negative(self):
        scene = "She refused. She pushed back against every instruction."
        sig = extract_outcomes(scene)
        assert sig.power_shift < 0.0


# ---------------------------------------------------------------------------
# 3. compile_behavior_constraints — unit tests
# ---------------------------------------------------------------------------

class TestCompileBehaviorConstraints:

    def test_high_defiance_requires_defiant_beat(self, defiant_state):
        bc = compile_behavior_constraints(defiant_state)
        assert not bc.is_empty()
        assert any("defiant" in b.lower() or "noncompliance" in b.lower()
                   for b in bc.required_beats)

    def test_high_fatigue_requires_slowed_response(self, fatigued_state):
        bc = compile_behavior_constraints(fatigued_state)
        assert any("fatigue" in b.lower() or "slowed" in b.lower()
                   for b in bc.required_beats)

    def test_high_caution_requires_protocol_behavior(self, suspicious_him_state):
        bc = compile_behavior_constraints(suspicious_him_state)
        assert any("protocol" in b.lower() or "distance" in b.lower()
                   for b in bc.required_beats)

    def test_high_suspicion_requires_probing(self, suspicious_him_state):
        bc = compile_behavior_constraints(suspicious_him_state)
        assert any("suspicion" in b.lower() or "probes" in b.lower() or "probe" in b.lower()
                   for b in bc.required_beats)

    def test_neutral_state_returns_empty_constraints(self, blank_state):
        bc = compile_behavior_constraints(blank_state)
        assert bc.is_empty()

    def test_high_humiliation_residue_requires_defense(self):
        state = TrajectoryState()
        state.phoenix = PhoenixState(humiliation_residue=0.6)
        bc = compile_behavior_constraints(state)
        assert any("humiliation" in b.lower() or "avoidance" in b.lower() or "humor" in b.lower()
                   for b in bc.required_beats)

    def test_high_attraction_forbids_open_acknowledgment(self):
        state = TrajectoryState()
        state.phoenix = PhoenixState(attraction_confusion=0.6)
        bc = compile_behavior_constraints(state)
        assert any("attraction" in b.lower() for b in bc.forbidden_beats)

    def test_unresolved_threads_injected_into_required(self):
        state = TrajectoryState()
        state.unresolved_threads = ["what did she know about Hayden?"]
        bc = compile_behavior_constraints(state)
        assert any("Hayden" in b for b in bc.required_beats)

    def test_rationale_populated_when_constraints_exist(self, defiant_state):
        bc = compile_behavior_constraints(defiant_state)
        assert bc.raw_rationale != ""

    def test_behavior_constraints_is_empty_method(self):
        bc = BehaviorConstraints()
        assert bc.is_empty() is True
        bc.required_beats.append("do something")
        assert bc.is_empty() is False

    def test_intimacy_phase_injects_phase_rules(self):
        state = TrajectoryState()
        state.phase.current_phase = "intimacy"
        bc = compile_behavior_constraints(state)
        assert any("altered proximity norms" in b for b in bc.required_beats)
        assert any("purely formal tone" in b for b in bc.forbidden_beats)


# ---------------------------------------------------------------------------
# 4. Irreversibility gate — unit tests
# ---------------------------------------------------------------------------

class TestIrreversibilityGate:

    def test_gate_passes_when_boundary_crossed(self):
        before = TrajectoryState()
        after = copy.deepcopy(before)
        after.boundaries_crossed.append("physical_proximity")
        signals = OutcomeSignals(boundary_crossed=["physical_proximity"])
        report = detect_irreversible_change("scene text", before, after, signals)
        assert report.accepted is True
        assert len(report.triggered_by) > 0

    def test_gate_passes_when_debt_created(self):
        before = TrajectoryState()
        after = copy.deepcopy(before)
        after.debts.append(DebtRecord(
            creditor="phoenix", debtor="him",
            description="bent protocol", scene_label="s1",
        ))
        report = detect_irreversible_change("scene text", before, after)
        assert report.accepted is True

    def test_gate_passes_when_state_delta_large_enough(self):
        before = TrajectoryState()
        after = copy.deepcopy(before)
        after.phoenix = PhoenixState(defiance_vs_compliance=0.15)  # delta = 0.15 > 0.05
        report = detect_irreversible_change("scene text", before, after)
        assert report.accepted is True

    def test_gate_fails_when_nothing_changed(self):
        before = TrajectoryState()
        after = copy.deepcopy(before)
        # Tiny delta below threshold
        after.phoenix = PhoenixState(defiance_vs_compliance=0.02)
        report = detect_irreversible_change("", before, after)
        assert report.accepted is False
        assert report.failed_because != ""

    def test_gate_passes_when_new_thread_seeded(self):
        before = TrajectoryState()
        after = copy.deepcopy(before)
        after.unresolved_threads.append("why did he look twice?")
        report = detect_irreversible_change("", before, after)
        assert report.accepted is True

    def test_gate_passes_with_humiliation_signal(self):
        before = TrajectoryState()
        after = copy.deepcopy(before)
        signals = OutcomeSignals(humiliation_event=True)
        report = detect_irreversible_change("", before, after, signals)
        assert report.accepted is True

    def test_gate_report_lists_triggers(self):
        before = TrajectoryState()
        after = copy.deepcopy(before)
        after.boundaries_crossed.append("joke_shared")
        report = detect_irreversible_change("", before, after)
        assert report.accepted is True
        assert any("joke_shared" in t for t in report.triggered_by)


class TestPhaseShiftDetection:

    def test_first_protocol_breach_sets_crackdown(self):
        before = TrajectoryState()
        sig = OutcomeSignals(boundary_crossed=["protocol_bent"])
        result = detect_phase_shift(before, sig, decisions=["protocol_bent"])
        assert result is not None
        assert result.phase_shift_type == "FIRST_PROTOCOL_BREACH"
        assert result.to_phase == "crackdown"

    def test_first_intimacy_updates_state_and_next_constraints(self):
        before = TrajectoryState()
        after = copy.deepcopy(before)
        sig = OutcomeSignals(boundary_crossed=["intimacy_crossed"])

        shift = apply_phase_shift(before, after, sig, scene_id="s10")
        assert shift is not None
        assert after.phase.current_phase == "intimacy"
        assert after.milestones.first_intimacy.occurred is True

        bc = compile_behavior_constraints(after)
        assert any("altered proximity norms" in b for b in bc.required_beats)

    def test_phase_shift_detection_is_deterministic(self):
        before = TrajectoryState()
        sig = OutcomeSignals(boundary_crossed=["protocol_bent"])
        decisions = [{"decision_type": "protocol_bent", "actor": "him"}]
        context = {"location": "security corridor"}

        r1 = detect_phase_shift(before, sig, decisions=decisions, scene_context=context)
        r2 = detect_phase_shift(before, sig, decisions=decisions, scene_context=context)

        assert r1 is not None and r2 is not None
        assert r1.model_dump() == r2.model_dump()


# ---------------------------------------------------------------------------
# 5. Persistence — load/save round-trip
# ---------------------------------------------------------------------------

class TestTrajectoryStorage:

    def test_save_and_load_round_trip(self, tmp_path):
        state = TrajectoryState(storyline_id="test_story")
        state.phoenix = PhoenixState(defiance_vs_compliance=0.4, fatigue=0.3)
        state.him = HimState(control_confidence=0.8)
        state.boundaries_crossed = ["physical_proximity"]
        state.unresolved_threads = ["thread one"]

        save_trajectory_state(state, tmp_path)
        loaded = load_trajectory_state(tmp_path, storyline_id="test_story")

        assert loaded.phoenix.defiance_vs_compliance == pytest.approx(0.4, abs=0.001)
        assert loaded.phoenix.fatigue == pytest.approx(0.3, abs=0.001)
        assert loaded.him.control_confidence == pytest.approx(0.8, abs=0.001)
        assert "physical_proximity" in loaded.boundaries_crossed
        assert "thread one" in loaded.unresolved_threads

    def test_missing_file_returns_defaults(self, tmp_path):
        state = load_trajectory_state(tmp_path, storyline_id="nonexistent")
        assert state.phoenix.trust_delta == pytest.approx(0.0)
        assert state.him.control_confidence == pytest.approx(0.7)

    def test_corrupted_file_returns_defaults(self, tmp_path):
        path = tmp_path / ".trajectory_default.json"
        path.write_text("not valid json!!!", encoding="utf-8")
        state = load_trajectory_state(tmp_path)
        assert state.phoenix.trust_delta == pytest.approx(0.0)

    def test_reset_clears_state(self, tmp_path):
        state = TrajectoryState()
        state.phoenix = PhoenixState(fatigue=0.9)
        save_trajectory_state(state, tmp_path)

        fresh = reset_trajectory_state(tmp_path)
        assert fresh.phoenix.fatigue == pytest.approx(0.0)

        # File should be gone
        path = tmp_path / ".trajectory_default.json"
        assert not path.exists()

    def test_multiple_storylines_isolated(self, tmp_path):
        state_a = TrajectoryState(storyline_id="story_a")
        state_a.phoenix = PhoenixState(fatigue=0.5)
        save_trajectory_state(state_a, tmp_path)

        state_b = TrajectoryState(storyline_id="story_b")
        state_b.phoenix = PhoenixState(fatigue=0.1)
        save_trajectory_state(state_b, tmp_path)

        loaded_a = load_trajectory_state(tmp_path, "story_a")
        loaded_b = load_trajectory_state(tmp_path, "story_b")
        assert loaded_a.phoenix.fatigue == pytest.approx(0.5, abs=0.001)
        assert loaded_b.phoenix.fatigue == pytest.approx(0.1, abs=0.001)

    def test_schema_migration_v0_to_v1(self, tmp_path):
        """Ensure state without schema_version is migrated cleanly."""
        raw = {
            "phoenix": {"trust_delta": 0.2},
            "him": {},
        }
        path = tmp_path / ".trajectory_default.json"
        path.write_text(json.dumps(raw), encoding="utf-8")

        state = load_trajectory_state(tmp_path)
        assert state.phoenix.trust_delta == pytest.approx(0.2, abs=0.001)


# ---------------------------------------------------------------------------
# 6. Integration: draft_scene includes behavior constraints from state
# ---------------------------------------------------------------------------

class TestDraftSceneIntegration:

    def _setup_workspace(self, tmp_path):
        workspace = tmp_path / "workspace"
        workspace.mkdir()
        (workspace / "lore").mkdir()
        (workspace / "scenes").mkdir()
        (workspace / "outputs").mkdir()

        import yaml
        state = {
            "location_current": "Continuity Office",
            "time_of_day": "afternoon",
            "date_or_day_count": "Day 3",
            "elapsed_time_since_last_scene": "30 minutes",
            "who_present": ["Phoenix", "Him"],
        }
        with open(workspace / "state.yaml", "w") as f:
            yaml.dump(state, f)

        rules = {"hard_rules": {}, "soft_preferences": {}}
        with open(workspace / "style_rules.yaml", "w") as f:
            yaml.dump(rules, f)

        banned = {"banned_regex": [], "warn_regex": []}
        with open(workspace / "banned_phrases.yaml", "w") as f:
            yaml.dump(banned, f)

        scene_path = workspace / "scenes" / "test_scene.md"
        scene_path.write_text("# Test Scene\n\nShe looked at him.")
        return workspace, scene_path

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_consequence_result_in_return(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)
        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 500
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = (
            "She refused to answer. He stayed longer than he should have."
        )
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        result = draft_scene(
            scene_path,
            workspace_root=workspace,
            use_lore=False,
            use_consequence_engine=True,
        )

        assert "consequence" in result
        ce = result["consequence"]
        assert "trajectory_state" in ce
        assert "outcome_signals" in ce
        assert "changelog" in ce
        assert "gate_report" in ce

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_trajectory_state_saved_after_draft(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)
        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 500
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "She nodded and complied with the order."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        draft_scene(scene_path, workspace_root=workspace, use_lore=False, use_consequence_engine=True)

        # State file should exist
        state_file = workspace / ".trajectory_default.json"
        assert state_file.exists()

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_consequence_engine_disabled_skips_trajectory(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)
        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 500
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "She sat down."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        result = draft_scene(
            scene_path,
            workspace_root=workspace,
            use_lore=False,
            use_consequence_engine=False,
        )

        assert "consequence" not in result
        state_file = workspace / ".trajectory_default.json"
        assert not state_file.exists()

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_behavior_constraints_injected_in_prompt(self, mock_settings, mock_get_provider, tmp_path):
        """Verify that non-empty BehaviorConstraints appear in the prompt."""
        workspace, scene_path = self._setup_workspace(tmp_path)
        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 500
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        # Pre-set a state with high defiance so constraints are generated
        from harness.consequence.storage import save_trajectory_state
        state = TrajectoryState()
        state.phoenix = PhoenixState(defiance_vs_compliance=0.6)
        save_trajectory_state(state, workspace)

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "She refused to answer."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        draft_scene(scene_path, workspace_root=workspace, use_lore=False, use_consequence_engine=True)

        # Check the system message sent to the provider contains constraint text
        system_messages = []
        for call in mock_provider.generate.call_args_list:
            msg = call[1].get("system", "") or (call[0][0] if call[0] else "")
            system_messages.append(msg)
        assert any(
            ("TRAJECTORY CONSTRAINTS" in msg) or ("defiant" in msg.lower())
            for msg in system_messages
        )
        systems = []
        for call in mock_provider.generate.call_args_list:
            kwargs = call.kwargs if hasattr(call, "kwargs") else call[1]
            args = call.args if hasattr(call, "args") else call[0]
            systems.append(kwargs.get("system", "") or (args[0] if args else ""))
        joined = "\n".join(systems)
        assert "TRAJECTORY CONSTRAINTS" in joined or "defiant" in joined.lower()


# ---------------------------------------------------------------------------
# 7. Model validation and clamping
# ---------------------------------------------------------------------------

class TestModelValidation:

    def test_phoenix_unit_field_clamped_above_one(self):
        phx = PhoenixState(fatigue=2.0)
        assert phx.fatigue == 1.0

    def test_phoenix_unit_field_clamped_below_zero(self):
        phx = PhoenixState(fatigue=-0.5)
        assert phx.fatigue == 0.0

    def test_phoenix_signed_field_clamped_above_one(self):
        phx = PhoenixState(defiance_vs_compliance=1.5)
        assert phx.defiance_vs_compliance == 1.0

    def test_phoenix_signed_field_clamped_below_neg_one(self):
        phx = PhoenixState(defiance_vs_compliance=-1.5)
        assert phx.defiance_vs_compliance == -1.0

    def test_him_unit_field_clamped(self):
        him = HimState(attachment_risk=3.0)
        assert him.attachment_risk == 1.0

    def test_him_signed_field_clamped(self):
        him = HimState(curiosity_vs_suspicion=-2.0)
        assert him.curiosity_vs_suspicion == -1.0

    def test_trajectory_state_add_boundary_deduplicates(self):
        state = TrajectoryState()
        state.add_boundary("physical_proximity")
        state.add_boundary("physical_proximity")
        assert state.boundaries_crossed.count("physical_proximity") == 1

    def test_trajectory_state_add_thread_deduplicates(self):
        state = TrajectoryState()
        state.add_thread("some thread")
        state.add_thread("some thread")
        assert state.unresolved_threads.count("some thread") == 1


class TestPhaseTransitions:

    def test_power_inversion_changes_regime(self):
        before = TrajectoryState()
        before.him = HimState(control_confidence=0.8)
        before.phoenix = PhoenixState(perceived_leverage=0.2)

        after = copy.deepcopy(before)
        after.him = HimState(control_confidence=0.2)
        after.phoenix = PhoenixState(perceived_leverage=0.8)
        after.add_outcome(OutcomeSummary(scene_label="s10"))

        transition = detect_phase_transition(before, after, after)
        assert transition is not None
        assert transition.transition_type == "POWER_INVERSION"
        apply_phase_transition(after, transition)
        assert after.meta_phase.regime == "negotiation"

    def test_transition_updates_rule_overrides_for_future_scenes(self):
        before = TrajectoryState()
        before.meta_phase.regime = "containment"

        after = copy.deepcopy(before)
        # trigger normalization through repeated crossings
        for i in range(3):
            after.add_outcome(
                OutcomeSummary(
                    scene_label=f"s{i}",
                    boundary_crossed=["physical_proximity", "protocol_bent"],
                )
            )

        transition = detect_phase_transition(before, after, after)
        assert transition is not None
        apply_phase_transition(after, transition)
        assert after.meta_phase.rule_overrides
        assert "scene_contract_defaults" in after.meta_phase.rule_overrides
from harness.consequence.counterfactual_activate import (
    CFEPolicy,
    activate_counterfactual_intrusions,
)
from harness.consequence.misread_validate import validate_misread
from harness.consequence.models import CounterfactualRecord, RequiredMisread


class TestCounterfactualActivation:

    def test_activation_sets_perception_bias_slot_from_stored_bias(self):
        state = TrajectoryState()
        state.counterfactuals = [
            CounterfactualRecord(
                cf_id="cf-1",
                owner="phoenix",
                residue_type="paranoia",
                residue_intensity=0.72,
                perception_bias="threat_overread",
            )
        ]

        updated, contract = activate_counterfactual_intrusions(state, CFEPolicy())

        assert updated.perception_bias_active.phoenix.bias == "threat_overread"
        assert updated.perception_bias_active.phoenix.source_cf_id == "cf-1"
        assert contract.required_misread is not None
        assert contract.required_misread.owner == "phoenix"

    def test_activation_derives_bias_from_residue_mapping(self):
        state = TrajectoryState()
        state.counterfactuals = [
            CounterfactualRecord(
                cf_id="cf-2",
                owner="him",
                residue_type="relief",
                residue_intensity=0.8,
            )
        ]

        updated, contract = activate_counterfactual_intrusions(state)

        assert updated.perception_bias_active.him.bias == "threat_underread"
        assert contract.required_misread is not None
        assert contract.required_misread.bias == "threat_underread"


class TestMisreadValidation:

    def test_validate_misread_passes_with_bias_markers(self):
        required = RequiredMisread(
            owner="phoenix",
            bias="attachment_minimize",
            intensity=0.7,
            constraint="test",
            allowed_cues=["tone"],
            forbid_plot_breaking=True,
        )
        scene = (
            "Phoenix kept her tone flat and said it was just protocol. "
            "The closeness was temporary, irrelevant, and she moved on."
        )

        result = validate_misread(scene, required)

        assert result.passed is True
        assert result.repair_instruction == ""

    def test_validate_misread_fails_and_returns_repair_instruction(self):
        required = RequiredMisread(
            owner="him",
            bias="control_overcompensate",
            intensity=0.9,
            constraint="test",
            allowed_cues=["pause"],
            forbid_plot_breaking=True,
        )

        result = validate_misread("He answered and waited.", required)

        assert result.passed is False
        assert "Insert one small misread" in result.repair_instruction


class TestMisreadConstraintInjection:

    def test_compile_constraints_includes_required_misread(self):
        state = TrajectoryState()
        state.required_misread_next_scene = RequiredMisread(
            owner="phoenix",
            bias="threat_overread",
            intensity=0.77,
            constraint="Owner must interpret ambiguous cue as threat.",
            allowed_cues=["tone", "pause"],
            forbid_plot_breaking=True,
        )

        constraints = compile_behavior_constraints(state)

        assert any("Exactly one small, in-the-moment misread" in b for b in constraints.required_beats)

# ---------------------------------------------------------------------------
# 8. Counterfactual engine tests
# ---------------------------------------------------------------------------

from harness.consequence.models import DecisionRecord, CounterfactualRecord, AlternativePath
from harness.consequence.counterfactual_select import select_fork_decisions
from harness.consequence.counterfactual_generate import generate_counterfactuals
from harness.consequence.counterfactual_activate import (
    update_counterfactual_pressure,
    select_counterfactual_intrusions,
)
from harness.consequence.counterfactual_inject import compile_counterfactual_beats


class TestCounterfactualEngine:

    def test_fork_decision_creates_counterfactual_record(self):
        state = TrajectoryState()
        decision = DecisionRecord(
            decision_id="d1",
            scene_id="s10",
            owner="phoenix",
            decision_summary="She disclosed partial truth.",
            cost_item_magnitude=0.2,
        )
        forks = select_fork_decisions([decision])
        assert len(forks) == 1
        cf = generate_counterfactuals(forks[0], state, {"room_id": "interview room"})
        assert isinstance(cf, CounterfactualRecord)
        assert 1 <= len(cf.alternatives) <= 3

    def test_trigger_cue_activates_intensity(self):
        state = TrajectoryState()
        cf = CounterfactualRecord(
            cf_id="cf_1",
            created_scene_id="s1",
            owner="him",
            decision_id="d1",
            decision_summary="He waived a check.",
            alternatives=[
                AlternativePath(
                    alt_id="a1",
                    alt_action="Run full verification first.",
                    predicted_immediate_outcome="Delay.",
                    predicted_long_term_outcome="Higher certainty.",
                    risk_delta=-0.2,
                    leverage_delta=0.1,
                    plausibility=0.8,
                    why_not_chosen="Urgency.",
                )
            ],
            imagined_best_case="Lower risk.",
            imagined_worst_case="Compromise.",
            residue_type="paranoia",
            residue_intensity=0.5,
            trigger_cues=["protocol chamber"],
        )
        state.counterfactuals = [cf]
        update_counterfactual_pressure(state, {"location_current": "Protocol Chamber", "scene_id": "s2"})
        assert state.counterfactuals[0].status == "active"
        assert state.counterfactuals[0].residue_intensity > 0.5

    def test_active_counterfactual_injects_behavioral_beat(self):
        state = TrajectoryState()
        state.cfe_policy.min_intensity_to_intrude = 0.4
        cf = CounterfactualRecord(
            cf_id="cf_2",
            created_scene_id="s2",
            owner="phoenix",
            decision_id="d2",
            decision_summary="She stayed silent.",
            alternatives=[],
            imagined_best_case="Would have been cleaner.",
            imagined_worst_case="Would have blown up.",
            residue_type="regret",
            residue_intensity=0.8,
            trigger_cues=["silence"],
            status="active",
        )
        state.counterfactuals = [cf]
        selected = select_counterfactual_intrusions(state, {}, state.cfe_policy)
        beats = compile_counterfactual_beats(state, selected)
        assert any("hesitation" in b.lower() or "deflection" in b.lower() for b in beats.required_beats)

    def test_resolution_reduces_indexes(self):
        state = TrajectoryState()
        state.counterfactuals = [
            CounterfactualRecord(
                cf_id="cf_3",
                created_scene_id="s3",
                owner="phoenix",
                decision_id="d3",
                decision_summary="She withheld.",
                alternatives=[],
                imagined_best_case="Better trust.",
                imagined_worst_case="Exposure.",
                residue_type="regret",
                residue_intensity=0.9,
                status="resolved",
                trigger_cues=["hall"],
            )
        ]
        update_counterfactual_pressure(state, {"location_current": "hall"})
        assert state.regret_index_phoenix == pytest.approx(0.0)
        assert state.paranoia_index_phoenix == pytest.approx(0.0)
