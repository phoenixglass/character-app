"""Tests for the Scene Tension Protocol (harness.tension)."""
import json
import pytest
import yaml
from pathlib import Path
from unittest.mock import patch, MagicMock
from dataclasses import asdict

from harness.models import (
    ContinuityLedger,
    LocationEcology,
    SceneIntent,
    SceneQualityChecks,
)
from harness.tension.planner import (
    build_planner_prompt,
    parse_planner_output,
    plan_scene,
    _extract_json,
)
from harness.tension.linter import (
    heuristic_lint,
    build_llm_lint_prompt,
    parse_llm_lint_output,
    llm_lint,
)
from harness.tension.prompts import (
    build_tension_writer_block,
    build_tension_rewrite_prompt,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_ledger():
    return ContinuityLedger(
        location_current="Pool Antechamber",
        time_of_day="late morning",
        date_or_day_count="Day 3",
        elapsed_time_since_last_scene="5 minutes",
        who_present=["Phoenix", "Putin"],
        scene_goal="Phoenix wants to watch him swim",
    )


@pytest.fixture
def office_ledger():
    return ContinuityLedger(
        location_current="Continuity Office",
        time_of_day="afternoon",
        date_or_day_count="Day 5",
        elapsed_time_since_last_scene="30 minutes",
        who_present=["Putin", "Patrushev"],
        scene_goal="Review the directive",
    )


@pytest.fixture
def pool_intent():
    return SceneIntent(
        wants_5min={
            "phoenix": "Watch him in the water, gain proximity",
            "putin": "Allow it while maintaining control",
        },
        obstacles={
            "phoenix": "Doesn't know if wife swims here",
            "putin": "Must conceal vulnerability of being watched",
        },
        exposure_risk="Secret wife may appear and discover them together",
        interruption_vector="Wife or security detail could arrive within minutes",
        power_axis="Proximity and physical exposure",
        planned_delta="Phoenix gains access to the pool area, shifting proximity upward",
        location_ecology=LocationEcology(
            allowed_sensory_cues=["humidity", "chlorine", "echo", "tile", "filtration hum"],
            banned_generic_items=["desk", "pen", "keyboard", "office phone", "paper cup", "waiting room"],
            must_include_physics=["humidity", "chlorine", "echo"],
        ),
        tension_beats=[
            "He pauses at the door, deciding whether to open it",
            "She registers the chlorine smell before seeing the water",
            "A sound from the corridor raises the interruption threat",
        ],
    )


@pytest.fixture
def office_intent():
    return SceneIntent(
        wants_5min={
            "putin": "Get Patrushev to sign off on the operation",
            "patrushev": "Extract more intel before committing",
        },
        obstacles={
            "putin": "Patrushev suspects a hidden motive",
            "patrushev": "Putin controls the information flow",
        },
        exposure_risk="Classified document could leak if handled carelessly",
        interruption_vector="Phone call from the foreign minister",
        power_axis="Information control",
        planned_delta="Patrushev agrees but extracts a concession",
        location_ecology=LocationEcology(
            allowed_sensory_cues=["pen scratch", "clock ticking", "paper rustle"],
            banned_generic_items=["pool", "chlorine", "swimsuit"],
            must_include_physics=["pen scratch", "fluorescent hum"],
        ),
        tension_beats=[
            "Patrushev reads the document slowly, testing patience",
            "Putin offers partial information to force a choice",
        ],
    )


# ── Data model tests ─────────────────────────────────────────────────────────

class TestDataModels:
    def test_location_ecology_defaults(self):
        ecology = LocationEcology()
        assert "desk" in ecology.banned_generic_items
        assert "pen" in ecology.banned_generic_items
        assert ecology.allowed_sensory_cues == []

    def test_scene_intent_defaults(self):
        intent = SceneIntent()
        assert intent.wants_5min == {}
        assert intent.planned_delta == ""
        assert len(intent.dialogue_subtext_rules) == 2

    def test_scene_quality_checks_defaults(self):
        checks = SceneQualityChecks()
        assert checks.delta_achieved is False
        assert checks.passed is False
        assert checks.generic_detail_violations == []

    def test_scene_intent_serialization(self, pool_intent):
        data = asdict(pool_intent)
        assert data["planned_delta"] == "Phoenix gains access to the pool area, shifting proximity upward"
        assert "desk" in data["location_ecology"]["banned_generic_items"]


# ── Planner tests ─────────────────────────────────────────────────────────────

class TestBuildPlannerPrompt:
    def test_prompt_contains_location(self, sample_ledger):
        system, user = build_planner_prompt(sample_ledger)
        assert "Pool Antechamber" in user

    def test_prompt_contains_characters(self, sample_ledger):
        system, user = build_planner_prompt(sample_ledger)
        assert "Phoenix" in user
        assert "Putin" in user

    def test_prompt_contains_scene_goal(self, sample_ledger):
        system, user = build_planner_prompt(sample_ledger)
        assert "watch him swim" in user

    def test_prompt_contains_constraints(self, sample_ledger):
        system, user = build_planner_prompt(
            sample_ledger,
            constraints="secret wife may appear; risk of interruption",
        )
        assert "secret wife" in user

    def test_system_is_json_only(self, sample_ledger):
        system, _ = build_planner_prompt(sample_ledger)
        assert "JSON" in system
        assert "No prose" in system


class TestExtractJson:
    def test_clean_json(self):
        raw = '{"key": "value"}'
        assert _extract_json(raw) == {"key": "value"}

    def test_json_with_markdown_fences(self):
        raw = '```json\n{"key": "value"}\n```'
        assert _extract_json(raw) == {"key": "value"}

    def test_json_embedded_in_prose(self):
        raw = 'Here is the plan:\n{"key": "value"}\nDone.'
        assert _extract_json(raw) == {"key": "value"}

    def test_invalid_json_returns_empty(self):
        raw = "not json at all"
        assert _extract_json(raw) == {}


class TestParsePlannerOutput:
    def test_full_output(self):
        raw = json.dumps({
            "wants_5min": {"phoenix": "Watch swim", "putin": "Allow it"},
            "obstacles": {"phoenix": "Wife risk", "putin": "Vulnerability"},
            "exposure_risk": "Wife may appear",
            "interruption_vector": "Security detail",
            "power_axis": "Proximity",
            "planned_delta": "Access to pool area",
            "location_ecology": {
                "allowed_sensory_cues": ["humidity", "chlorine"],
                "banned_generic_items": ["desk", "pen"],
                "must_include_physics": ["echo"],
            },
            "tension_beats": ["Beat 1", "Beat 2"],
            "dialogue_subtext_rules": ["Rule 1"],
        })
        intent = parse_planner_output(raw)
        assert intent.planned_delta == "Access to pool area"
        assert "humidity" in intent.location_ecology.allowed_sensory_cues
        assert "desk" in intent.location_ecology.banned_generic_items
        assert len(intent.tension_beats) == 2

    def test_partial_output_fills_defaults(self):
        raw = json.dumps({"planned_delta": "Something changes"})
        intent = parse_planner_output(raw)
        assert intent.planned_delta == "Something changes"
        assert intent.wants_5min == {}
        # Default banned items should be present
        assert "desk" in intent.location_ecology.banned_generic_items

    def test_empty_output_returns_default(self):
        intent = parse_planner_output("garbage")
        assert intent.planned_delta == ""
        assert intent.wants_5min == {}


class TestPlanScene:
    def test_plan_scene_calls_provider(self, sample_ledger):
        mock_provider = MagicMock()
        mock_provider.generate.return_value = json.dumps({
            "wants_5min": {"phoenix": "Test"},
            "obstacles": {},
            "exposure_risk": "none",
            "interruption_vector": "none",
            "power_axis": "control",
            "planned_delta": "something shifts",
            "location_ecology": {
                "allowed_sensory_cues": [],
                "banned_generic_items": ["desk"],
                "must_include_physics": [],
            },
            "tension_beats": ["beat 1"],
        })
        intent = plan_scene(sample_ledger, mock_provider)
        assert mock_provider.generate.called
        assert intent.planned_delta == "something shifts"
        # Verify temperature is lower for planner
        call_kwargs = mock_provider.generate.call_args
        assert call_kwargs.kwargs.get("temperature", call_kwargs[1].get("temperature")) == 0.5


# ── Linter tests ──────────────────────────────────────────────────────────────

class TestHeuristicLint:
    def test_clean_scene_passes(self, pool_intent):
        text = (
            'He opened the pool door. Humidity hit her face.\n\n'
            '"Why here?" she said.\n\n'
            '"Because I swim."\n\n'
            '"And if someone sees?"\n\n'
            'He didn\'t answer. She realized she had crossed a threshold.'
        )
        result = heuristic_lint(text, pool_intent)
        assert result.passed
        assert result.delta_achieved
        assert result.dialogue_vector_ok
        assert not result.generic_detail_violations

    def test_banned_item_detected(self, pool_intent):
        text = (
            'He sat at the desk and picked up his pen.\n\n'
            'She realized something had changed.'
        )
        result = heuristic_lint(text, pool_intent)
        assert not result.passed
        assert any("desk" in v for v in result.generic_detail_violations)
        assert any("pen" in v for v in result.generic_detail_violations)

    def test_no_delta_detected(self, pool_intent):
        text = (
            'They stood in the antechamber.\n\n'
            '"Nice place," she said.\n\n'
            '"Да." He looked at the tiles.\n\n'
            'The humidity was thick.\n\n'
            'They waited.'
        )
        result = heuristic_lint(text, pool_intent)
        assert not result.delta_achieved
        assert any("delta" in note.lower() for note in result.notes)

    def test_dialogue_vector_too_low(self, pool_intent):
        # Dialogue with no probing/conditional tokens
        text = (
            '"Hello."\n\n"Hello."\n\n"Good morning."\n\n"Good morning."\n\n'
            '"Nice weather."\n\n"Nice weather."\n\n"Thanks."\n\n"Thanks."\n\n'
            '"Fine."\n\n"Fine."\n\n'
            'She realized something had changed.'
        )
        result = heuristic_lint(text, pool_intent)
        assert not result.dialogue_vector_ok

    def test_office_scene_allows_desk(self, office_intent):
        text = (
            'Patrushev read the document. He scratched his pen across the margin.\n\n'
            '"And the American?"\n\n'
            '"She\'s not your concern."\n\n'
            'He agreed but extracted a concession.'
        )
        result = heuristic_lint(text, office_intent)
        # desk and pen are NOT banned in office scenes
        assert not any("desk" in v for v in result.generic_detail_violations)

    def test_no_dialogue_still_passes_vector(self, pool_intent):
        text = (
            'He opened the door. Chlorine hit the air.\n\n'
            'She stepped inside. The tiles were wet.\n\n'
            'He decided to let her watch.'
        )
        result = heuristic_lint(text, pool_intent)
        assert result.dialogue_vector_ok

    def test_hallway_scene(self):
        """Test 3: Hallway 'waiting' scene — stillness must have pressure."""
        hallway_intent = SceneIntent(
            wants_5min={"phoenix": "Find out what's behind the door"},
            obstacles={"phoenix": "Guard posted, timing unknown"},
            exposure_risk="Being caught outside restricted area",
            interruption_vector="Guard rotation in 3 minutes",
            power_axis="Access and timing",
            planned_delta="She discovers the guard rotation pattern",
            location_ecology=LocationEcology(
                allowed_sensory_cues=["fluorescent hum", "distant footsteps", "ventilation"],
                banned_generic_items=["desk", "pen", "keyboard", "office phone", "paper cup", "waiting room"],
                must_include_physics=["fluorescent hum", "footstep echo"],
            ),
            tension_beats=[
                "She counts seconds between guard passes",
                "A door opens somewhere down the corridor",
            ],
        )
        text = (
            'She stood in the hallway and counted.\n\n'
            'Fourteen seconds since the last footsteps. The fluorescent hum '
            'filled the silence.\n\n'
            'A door opened somewhere. She shifted her weight.\n\n'
            'The guard pattern clicked. She discovered the rotation ran '
            'every ninety seconds.'
        )
        result = heuristic_lint(text, hallway_intent)
        assert result.delta_achieved
        assert not result.generic_detail_violations


# ── Writer prompt tests ───────────────────────────────────────────────────────

class TestBuildTensionWriterBlock:
    def test_block_contains_planned_delta(self, pool_intent):
        block = build_tension_writer_block(pool_intent)
        assert "planned_delta" in block.lower() or pool_intent.planned_delta in block

    def test_block_contains_banned_items(self, pool_intent):
        block = build_tension_writer_block(pool_intent)
        assert "desk" in block
        assert "pen" in block

    def test_block_contains_tension_beats(self, pool_intent):
        block = build_tension_writer_block(pool_intent)
        for beat in pool_intent.tension_beats:
            assert beat in block

    def test_block_contains_protocol_rules(self, pool_intent):
        block = build_tension_writer_block(pool_intent)
        assert "ENVIRONMENT RULE" in block
        assert "STILLNESS RULE" in block
        assert "DIALOGUE RULE" in block
        assert "POWER SHIFT REQUIREMENT" in block
        assert "INTERRUPTION VECTOR" in block


# ── Rewrite prompt tests ─────────────────────────────────────────────────────

class TestBuildTensionRewritePrompt:
    def test_rewrite_prompt_contains_violations(self, pool_intent):
        system, user = build_tension_rewrite_prompt(
            "Some draft text.",
            pool_intent,
            ["Banned item: desk", "No delta found"],
        )
        assert "desk" in user
        assert "delta" in user.lower()

    def test_rewrite_prompt_contains_planner_json(self, pool_intent):
        system, user = build_tension_rewrite_prompt(
            "Some draft text.",
            pool_intent,
            ["violation"],
        )
        assert "planned_delta" in user
        assert pool_intent.planned_delta in user


# ── LLM lint tests ───────────────────────────────────────────────────────────

class TestLlmLint:
    def test_build_llm_lint_prompt(self, pool_intent):
        system, user = build_llm_lint_prompt("Scene text here.", pool_intent)
        assert "Scene Tension Protocol" in system
        assert "planned_delta" in user

    def test_parse_llm_lint_output_valid(self):
        raw = json.dumps({
            "passes": True,
            "generic_filler_found": [],
            "delta_achieved": True,
            "dialogue_vector_ok": True,
            "notes": [],
            "rewrite_instructions": [],
        })
        result = parse_llm_lint_output(raw)
        assert result["passes"] is True

    def test_parse_llm_lint_output_invalid(self):
        result = parse_llm_lint_output("garbage")
        assert result["passes"] is False

    def test_llm_lint_calls_provider(self, pool_intent):
        mock_provider = MagicMock()
        mock_provider.generate.return_value = json.dumps({
            "passes": True,
            "generic_filler_found": [],
            "delta_achieved": True,
            "dialogue_vector_ok": True,
            "notes": [],
            "rewrite_instructions": [],
        })
        result = llm_lint("Scene text.", pool_intent, mock_provider)
        assert mock_provider.generate.called
        assert result.passed
        assert result.delta_achieved


# ── PromptBuilder integration test ───────────────────────────────────────────

class TestPromptBuilderIntegration:
    def test_add_scene_intent(self, pool_intent):
        from harness.prompt_builder import PromptBuilder
        builder = PromptBuilder()
        builder.add_system("Test system.")
        builder.add_scene_intent(pool_intent)
        system, user = builder.build_split()
        assert "SCENE TENSION PROTOCOL" in system
        assert "planned_delta" in system.lower() or pool_intent.planned_delta in system

    def test_scene_intent_in_build(self, pool_intent):
        from harness.prompt_builder import PromptBuilder
        builder = PromptBuilder()
        builder.add_system("Test system.")
        builder.add_scene_intent(pool_intent)
        full = builder.build()
        assert "SCENE_TENSION_PROTOCOL" in full


# ── Integration tests (draft pipeline with mocked provider) ──────────────────

_rapidfuzz_available = True
try:
    import rapidfuzz  # noqa: F401
except ImportError:
    _rapidfuzz_available = False


@pytest.mark.skipif(not _rapidfuzz_available, reason="rapidfuzz not installed")
class TestDraftSceneWithTension:
    def _setup_workspace(self, tmp_path):
        workspace = tmp_path / "workspace"
        workspace.mkdir()
        (workspace / "lore").mkdir()
        (workspace / "scenes").mkdir()
        (workspace / "outputs").mkdir()

        state = {
            "location_current": "Pool Antechamber",
            "time_of_day": "late morning",
            "date_or_day_count": "Day 3",
            "elapsed_time_since_last_scene": "5 minutes",
            "who_present": ["Phoenix", "Putin"],
            "scene_goal": "Phoenix wants to watch him swim",
        }
        with open(workspace / "state.yaml", "w") as f:
            yaml.dump(state, f)

        rules = {"hard_rules": {}, "soft_preferences": {}}
        with open(workspace / "style_rules.yaml", "w") as f:
            yaml.dump(rules, f)

        banned = {"banned_regex": [], "warn_regex": []}
        with open(workspace / "banned_phrases.yaml", "w") as f:
            yaml.dump(banned, f)

        scene_path = workspace / "scenes" / "pool_test.md"
        scene_path.write_text("# Pool Test\n\nThe corridor ended at the pool door.")

        return workspace, scene_path

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_tension_protocol_adds_intent_and_lint(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        # The provider will be called:
        # 1) by plan_scene (planner)
        # 2) by build_draft_prompt + provider.generate (writer)
        mock_provider = MagicMock()
        planner_response = json.dumps({
            "wants_5min": {"phoenix": "Watch him swim"},
            "obstacles": {"phoenix": "Wife risk"},
            "exposure_risk": "Wife appears",
            "interruption_vector": "Security",
            "power_axis": "Proximity",
            "planned_delta": "She enters the pool area",
            "location_ecology": {
                "allowed_sensory_cues": ["humidity", "chlorine"],
                "banned_generic_items": ["desk", "pen", "keyboard"],
                "must_include_physics": ["echo"],
            },
            "tension_beats": ["He opens the door", "She steps inside"],
        })
        writer_response = (
            'He opened the pool door. Humidity hit her face.\n\n'
            '"Why here?" she said.\n\n'
            '"Because I swim."\n\n'
            '"And if someone sees?"\n\n'
            'He didn\'t answer. She realized she had crossed a threshold.'
        )
        # Provider may be called more than twice (planner, writer, possible
        # auto-revise/texture repair). Supply enough responses.
        _responses = [planner_response, writer_response] + [writer_response] * 5
        mock_provider.generate.side_effect = _responses
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        result = draft_scene(
            scene_path,
            workspace_root=workspace,
            use_lore=False,
            use_consequence_engine=False,
            use_tension_protocol=True,
        )

        assert "scene_intent" in result
        assert result["scene_intent"]["planned_delta"] == "She enters the pool area"
        assert "tension_lint" in result
        assert result["tension_lint"]["delta_achieved"] is True

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_tension_protocol_disabled(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "She stood in the pool antechamber."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        result = draft_scene(
            scene_path,
            workspace_root=workspace,
            use_lore=False,
            use_consequence_engine=False,
            use_tension_protocol=False,
        )

        # No planner call — all generate calls are writer/auto-revise/texture
        # but none should be the planner.  Just verify result lacks tension keys.
        assert "scene_intent" not in result
        assert "tension_lint" not in result

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_tension_lint_triggers_rewrite(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        planner_response = json.dumps({
            "wants_5min": {"phoenix": "Watch"},
            "obstacles": {},
            "exposure_risk": "none",
            "interruption_vector": "none",
            "power_axis": "control",
            "planned_delta": "She enters the pool",
            "location_ecology": {
                "allowed_sensory_cues": ["humidity"],
                "banned_generic_items": ["desk", "pen", "keyboard"],
                "must_include_physics": [],
            },
            "tension_beats": ["open door"],
        })
        # First draft has a banned item and no delta
        bad_draft = "She sat at the desk. He picked up a pen. They waited."
        # Rewrite is clean
        good_rewrite = (
            'He opened the pool door. Humidity filled the corridor.\n\n'
            '"Why?" she said.\n\n'
            'He didn\'t answer. She decided to follow him inside.'
        )
        mock_provider.generate.side_effect = [planner_response, bad_draft, good_rewrite]
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        result = draft_scene(
            scene_path,
            workspace_root=workspace,
            use_lore=False,
            use_consequence_engine=False,
            use_tension_protocol=True,
        )

        # Should have been called 3 times: planner, writer, rewrite
        assert mock_provider.generate.call_count == 3
        assert "desk" not in result["draft_text"]
        assert "pool" in result["draft_text"].lower()


# ── Fixture test cases (from spec) ──────────────────────────────────────────

class TestFixtureScenarios:
    """Test cases matching the specification's fixture requirements."""

    def test_pool_antechamber_no_office_filler(self):
        """Test 1: Pool antechamber — no desk/pen/keyboard."""
        intent = SceneIntent(
            wants_5min={"phoenix": "Watch him swim"},
            obstacles={"phoenix": "Secret wife risk"},
            exposure_risk="Wife may appear",
            interruption_vector="Wife sometimes swims here",
            power_axis="Proximity and physical exposure",
            planned_delta="Phoenix gains pool access OR he refuses OR he reveals wife risk",
            location_ecology=LocationEcology(
                allowed_sensory_cues=["humidity", "chlorine", "echo", "tile slip", "filtration hum"],
                banned_generic_items=["desk", "pen", "keyboard", "office phone", "paper cup", "waiting room"],
                must_include_physics=["humidity", "chlorine", "echo"],
            ),
            tension_beats=[
                "He decides whether to open the pool door",
                "She registers the chlorine before seeing water",
                "Corridor sound raises interruption threat",
            ],
        )
        good_scene = (
            'He paused at the door. The filtration hum vibrated through the handle.\n\n'
            'She smelled chlorine before she saw the water. Echo carried every sound.\n\n'
            '"If she comes—"\n\n'
            '"She won\'t."\n\n'
            '"How do you know?"\n\n'
            'He didn\'t answer. He opened the door. Humidity spilled out and she stepped through.'
        )
        result = heuristic_lint(good_scene, intent)
        assert result.passed, f"Expected pass but got notes: {result.notes}, violations: {result.generic_detail_violations}"

        bad_scene = (
            'She sat at the desk and picked up a pen. He reached for the keyboard.\n\n'
            'They waited.'
        )
        result = heuristic_lint(bad_scene, intent)
        assert not result.passed
        assert len(result.generic_detail_violations) >= 2

    def test_office_scene_allows_desk(self):
        """Test 2: Office scene — desk/pen/keyboard allowed."""
        intent = SceneIntent(
            planned_delta="Directive is signed",
            location_ecology=LocationEcology(
                allowed_sensory_cues=["pen scratch", "clock ticking"],
                banned_generic_items=["pool", "chlorine", "swimsuit"],
                must_include_physics=["pen scratch"],
            ),
        )
        scene = (
            'He picked up the pen and signed the desk copy.\n\n'
            '"Done."\n\n'
            'Patrushev nodded. Something had changed between them.'
        )
        result = heuristic_lint(scene, intent)
        # desk and pen are NOT banned in office ecology
        assert not any("desk" in v for v in result.generic_detail_violations)
        assert not any("pen" in v for v in result.generic_detail_violations)

    def test_hallway_waiting_has_pressure(self):
        """Test 3: Hallway 'waiting' — stillness with pressure + delta."""
        intent = SceneIntent(
            planned_delta="She discovers the guard rotation pattern",
            location_ecology=LocationEcology(
                allowed_sensory_cues=["fluorescent hum", "distant footsteps", "ventilation"],
                banned_generic_items=["desk", "pen", "keyboard", "office phone", "paper cup", "waiting room"],
            ),
            tension_beats=[
                "She counts seconds between guard passes",
                "A door opens down the corridor",
            ],
        )
        scene = (
            'She counted. Fourteen seconds since the last footsteps.\n\n'
            'The fluorescent hum filled the corridor.\n\n'
            'A door opened somewhere. She pressed her back against the wall.\n\n'
            'Ninety seconds. She discovered the pattern.'
        )
        result = heuristic_lint(scene, intent)
        assert result.delta_achieved
        assert not result.generic_detail_violations
