"""Tests for harness.pipelines.draft and harness.pipelines.revise."""
import pytest
import yaml
from pathlib import Path
from unittest.mock import patch, MagicMock
from harness.pipelines.draft import (
    load_continuity_ledger,
    extract_seed_text,
    _apply_scene_setup_overrides,
    _control_field_applies,
    _find_control_field_banned_hits,
    _planned_delta_achieved,
)
from harness.models import ContinuityLedger
from ui.pages.write import classify_text_payload


# ── load_continuity_ledger ──────────────────────────────────────────
class TestLoadContinuityLedger:
    def test_missing_file_returns_defaults(self, tmp_path):
        ledger = load_continuity_ledger(tmp_path / "missing.yaml")
        assert ledger.location_current == "Unknown"
        assert ledger.time_of_day == "unknown"
        assert ledger.date_or_day_count == "unknown"
        assert ledger.elapsed_time_since_last_scene == "unknown"
        assert ledger.who_present == []

    def test_valid_file(self, tmp_path):
        data = {
            "location_current": "Salon",
            "time_of_day": "evening",
            "date_or_day_count": "Day 5",
            "elapsed_time_since_last_scene": "1 hour",
            "who_present": ["He", "Phoenix"],
        }
        state_path = tmp_path / "state.yaml"
        with open(state_path, "w") as f:
            yaml.dump(data, f)
        ledger = load_continuity_ledger(state_path)
        assert ledger.location_current == "Salon"
        assert "Phoenix" in ledger.who_present

    def test_empty_file_returns_defaults(self, tmp_path):
        state_path = tmp_path / "state.yaml"
        state_path.write_text("")
        ledger = load_continuity_ledger(state_path)
        assert ledger.location_current == "Unknown"
        assert ledger.who_present == []

    def test_malformed_yaml_returns_defaults(self, tmp_path):
        state_path = tmp_path / "state.yaml"
        state_path.write_text("""who_present:
  - Alice
  bad: value""")
        ledger = load_continuity_ledger(state_path)
        assert ledger.location_current == "Unknown"
        assert ledger.who_present == []

    def test_legacy_scalar_fields_are_coerced(self, tmp_path):
        data = {
            "location_current": "Salon",
            "time_of_day": "evening",
            "date_or_day_count": "Day 3",
            "elapsed_time_since_last_scene": "20 minutes",
            "who_present": "Phoenix",
            "persistent_objects": "ring",
            "devices_and_objects_in_scene": None,
            "open_threads": "Find the letter",
            "proximity_level": "2",
            "fatigue_strain": "bad-int",
        }
        state_path = tmp_path / "state.yaml"
        with open(state_path, "w") as f:
            yaml.dump(data, f)

        ledger = load_continuity_ledger(state_path)

        assert ledger.who_present == ["Phoenix"]
        assert ledger.persistent_objects == ["ring"]
        assert ledger.devices_and_objects_in_scene == []
        assert ledger.open_threads == ["Find the letter"]
        assert ledger.proximity_level == 2
        assert ledger.fatigue_strain == 0

    def test_non_mapping_yaml_returns_defaults(self, tmp_path):
        state_path = tmp_path / "state.yaml"
        state_path.write_text("- just\n- a\n- list\n")

        ledger = load_continuity_ledger(state_path)

        assert ledger.location_current == "Unknown"
        assert ledger.who_present == []


# ── extract_seed_text ───────────────────────────────────────────────
class TestExtractSeedText:
    def test_with_scene_header(self):
        content = "<!-- state info -->\n\n# Scene 0001 — Test\n\nShe opened the door."
        seed = extract_seed_text(content)
        assert seed == "She opened the door."

    def test_without_scene_header(self):
        content = "Just plain text here."
        seed = extract_seed_text(content)
        assert seed == "Just plain text here."

    def test_multiline_seed(self):
        content = "# Scene 0002 — Title\n\nLine one.\nLine two.\nLine three."
        seed = extract_seed_text(content)
        assert "Line one." in seed
        assert "Line three." in seed

    def test_empty_seed(self):
        content = "# Scene 0001 — Title\n"
        seed = extract_seed_text(content)
        assert seed == ""


class TestSceneSetupOverrides:
    def test_scene_setup_overrides_location_cast_and_tone(self, tmp_path):
        state_path = tmp_path / "state.yaml"
        state_path.write_text(
            yaml.safe_dump(
                {
                    "location_current": "Office",
                    "time_of_day": "afternoon",
                    "date_or_day_count": "Day 8",
                    "elapsed_time_since_last_scene": "20 minutes",
                    "who_present": ["Phoenix"],
                    "scene_goal": "Talk",
                    "tone_profile": "neutral",
                }
            )
        )
        ledger = load_continuity_ledger(state_path)

        setup = {
            "location_current": "Pool Antechamber",
            "time_of_day": "Late morning",
            "who_present": ["Putin", "Phoenix"],
            "scene_goal": "Phoenix wants to watch him swim",
            "tone": "restrained and flirty",
        }

        overridden = _apply_scene_setup_overrides(ledger, setup)

        assert overridden.location_current == "Pool Antechamber"
        assert overridden.time_of_day == "Late morning"
        assert overridden.who_present == ["Putin", "Phoenix"]
        assert overridden.scene_goal == "Phoenix wants to watch him swim"
        assert overridden.tone_profile == "restrained and flirty"

    def test_scene_setup_constraints_merge_into_physical_constraints(self, tmp_path):
        state_path = tmp_path / "state.yaml"
        state_path.write_text(
            yaml.safe_dump(
                {
                    "location_current": "Pool",
                    "time_of_day": "morning",
                    "date_or_day_count": "Day 3",
                    "elapsed_time_since_last_scene": "5 minutes",
                    "who_present": ["Phoenix"],
                    "physical_constraints": {"restraint_type": "wrist cuffs"},
                }
            )
        )
        ledger = load_continuity_ledger(state_path)

        overridden = _apply_scene_setup_overrides(
            ledger,
            {"constraints": "Keep him restrained while she teases."},
        )

        assert overridden.physical_constraints == {
            "restraint_type": "wrist cuffs",
            "scene_setup_constraints": "Keep him restrained while she teases.",
        }


class TestControlFieldTripwireHelpers:
    def _ledger(self, **updates):
        base = ContinuityLedger(
            location_current="Room",
            time_of_day="night",
            date_or_day_count="Day 1",
            elapsed_time_since_last_scene="10 minutes",
            who_present=["Putin", "Phoenix"],
        )
        return base.model_copy(update=updates)

    def test_control_field_applies_when_putin_present(self):
        assert _control_field_applies(self._ledger()) is True

    def test_control_field_exempts_memory(self):
        assert _control_field_applies(self._ledger(memory_flag=True)) is False

    def test_tripwire_detects_banned_tokens_case_insensitive(self):
        hits = _find_control_field_banned_hits(
            "A Flickering bulb over a Desk.",
            self._ledger(),
        )
        assert "flickering" in hits
        assert "desk" in hits

    def test_planned_delta_must_appear_in_final_tail(self):
        text = (
            "Start. Middle section with no shift. End: she paused, then shifted control."
        )
        assert _planned_delta_achieved(text, "control shifted") is True
        assert _planned_delta_achieved(text, "knowledge transfer complete") is False


# ── draft_scene (integration with mocks) ────────────────────────────
class TestDraftScene:
    def _setup_workspace(self, tmp_path):
        """Create a minimal workspace for draft testing."""
        workspace = tmp_path / "workspace"
        workspace.mkdir()
        (workspace / "lore").mkdir()
        (workspace / "scenes").mkdir()
        (workspace / "outputs").mkdir()

        state = {
            "location_current": "Library",
            "time_of_day": "afternoon",
            "date_or_day_count": "Day 1",
            "elapsed_time_since_last_scene": "10 minutes",
            "who_present": ["Alice"],
        }
        with open(workspace / "state.yaml", "w") as f:
            yaml.dump(state, f)

        rules = {"hard_rules": {}, "soft_preferences": {}}
        with open(workspace / "style_rules.yaml", "w") as f:
            yaml.dump(rules, f)

        banned = {"banned_regex": [], "warn_regex": []}
        with open(workspace / "banned_phrases.yaml", "w") as f:
            yaml.dump(banned, f)

        scene_path = workspace / "scenes" / "0001_scene.md"
        scene_path.write_text("# Scene 0001 — Test\n\nAlice entered the Library.")

        return workspace, scene_path

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_draft_scene_returns_result(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "Alice sat in the Library and opened a book."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        result = draft_scene(scene_path, workspace_root=workspace, use_lore=False)

        assert "draft_text" in result
        assert "style_violations" in result
        assert "continuity_violations" in result
        assert result["draft_text"] == "Alice sat in the Library and opened a book."


# ── revise_draft (integration with mocks) ───────────────────────────
class TestReviseDraft:
    def _setup_workspace(self, tmp_path):
        workspace = tmp_path / "workspace"
        workspace.mkdir()

        state = {
            "location_current": "Library",
            "time_of_day": "afternoon",
            "date_or_day_count": "Day 1",
            "elapsed_time_since_last_scene": "10 minutes",
            "who_present": ["Alice"],
        }
        with open(workspace / "state.yaml", "w") as f:
            yaml.dump(state, f)

        rules = {"hard_rules": {}, "soft_preferences": {}}
        with open(workspace / "style_rules.yaml", "w") as f:
            yaml.dump(rules, f)

        banned = {"banned_regex": [], "warn_regex": []}
        with open(workspace / "banned_phrases.yaml", "w") as f:
            yaml.dump(banned, f)

        return workspace

    @patch("harness.pipelines.revise.get_provider")
    @patch("harness.config.settings")
    def test_revise_returns_result(self, mock_settings, mock_get_provider, tmp_path):
        workspace = self._setup_workspace(tmp_path)

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "Alice sat in the Library reading quietly."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.revise import revise_draft
        result = revise_draft(
            "Alice sat in the Library. Her breath hitched.",
            workspace_root=workspace,
        )

        assert "revised_text" in result
        assert "style_violations" in result
        assert "continuity_violations" in result


# ── draft_summary (integration with mocks) ────────────────────────
class TestDraftSummary:
    def _setup_workspace(self, tmp_path):
        workspace = tmp_path / "workspace"
        workspace.mkdir()
        (workspace / "lore").mkdir()
        (workspace / "outputs").mkdir()

        state = {
            "location_current": "Norwalk, CT",
            "time_of_day": "morning",
            "date_or_day_count": "Day 1",
            "elapsed_time_since_last_scene": "0 minutes",
            "who_present": ["Phoenix"],
        }
        with open(workspace / "state.yaml", "w") as f:
            yaml.dump(state, f)

        rules = {"hard_rules": {}, "soft_preferences": {}}
        with open(workspace / "style_rules.yaml", "w") as f:
            yaml.dump(rules, f)

        banned = {"banned_regex": [], "warn_regex": []}
        with open(workspace / "banned_phrases.yaml", "w") as f:
            yaml.dump(banned, f)

        return workspace

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_draft_summary_returns_result(self, mock_settings, mock_get_provider, tmp_path):
        workspace = self._setup_workspace(tmp_path)

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = (
            "The van pulled up at 6:14 a.m. Two men in utility vests. "
            "Phoenix was in the back seat before the engine cooled."
        )
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_summary
        result = draft_summary(
            "Pick her up in a fake work van\nDrive to private airport\nFly to Russia",
            workspace_root=workspace,
            use_lore=False,
        )

        assert "draft_text" in result
        assert "style_violations" in result
        assert "continuity_violations" in result
        assert result["continuity_violations"] == []
        assert "van" in result["draft_text"].lower()

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_draft_summary_skips_scene_containment(self, mock_settings, mock_get_provider, tmp_path):
        workspace = self._setup_workspace(tmp_path)

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        # Return text with a flashback-like pattern
        mock_provider = MagicMock()
        mock_provider.generate.return_value = "In a flashback she saw the house."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_summary
        result = draft_summary("Beat one", workspace_root=workspace, use_lore=False)

        # Flashback should NOT be flagged because scene_containment is skipped
        assert not any(
            "Flashback" in v.message for v in result["style_violations"]
        )

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_draft_summary_passes_locations_to_prompt(self, mock_settings, mock_get_provider, tmp_path):
        workspace = self._setup_workspace(tmp_path)

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "They drove east."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_summary
        result = draft_summary(
            "Drive to compound",
            workspace_root=workspace,
            use_lore=False,
            start_location="Norwalk, CT",
            end_location="Valdai compound",
        )

        # Verify the prompt sent to the provider includes location info
        call_args = mock_provider.generate.call_args
        prompt_sent = call_args[0][0]
        assert "Norwalk, CT" in prompt_sent
        assert "Valdai compound" in prompt_sent
        assert result["draft_text"] == "They drove east."


# ── classify_text_payload ────────────────────────────────────────────
class TestClassifyTextPayload:
    def test_empty_string_returns_unknown(self):
        assert classify_text_payload("") == "unknown"

    def test_plain_prose_returns_prose(self):
        assert classify_text_payload("She opened the door and stepped inside.") == "prose"

    def test_current_state_comment_returns_context_block(self):
        payload = "<!-- CURRENT STATE\nlocation: Library\n-->\n\n# Scene"
        assert classify_text_payload(payload) == "context_block"

    def test_yaml_with_scene_setup_keys_returns_setup_yaml(self):
        payload = "location_current: Pool Antechamber\nwho_present:\n  - Phoenix\n  - Putin\nscene_goal: Watch him swim"
        assert classify_text_payload(payload) == "setup_yaml"

    def test_yaml_without_setup_keys_is_prose(self):
        # YAML that parses but has no scene-setup keys
        payload = "arbitrary_key: some_value\nanother: one"
        assert classify_text_payload(payload) == "prose"

    def test_multiline_prose_not_confused_with_yaml(self):
        payload = "She crossed the room.\nHe did not look up.\nThe dossier lay unopened on the desk."
        assert classify_text_payload(payload) == "prose"

    def test_context_block_case_insensitive(self):
        payload = "<!-- current state summary -->"
        assert classify_text_payload(payload) == "context_block"


# ── draft_scene with setup_override ─────────────────────────────────
class TestDraftSceneSetupOverride:
    def _setup_workspace(self, tmp_path):
        workspace = tmp_path / "workspace"
        workspace.mkdir()
        (workspace / "lore").mkdir()
        (workspace / "scenes").mkdir()
        (workspace / "outputs").mkdir()

        state = {
            "location_current": "Library",
            "time_of_day": "afternoon",
            "date_or_day_count": "Day 1",
            "elapsed_time_since_last_scene": "10 minutes",
            "who_present": ["Alice"],
        }
        with open(workspace / "state.yaml", "w") as f:
            yaml.dump(state, f)

        rules = {"hard_rules": {}, "soft_preferences": {}}
        with open(workspace / "style_rules.yaml", "w") as f:
            yaml.dump(rules, f)

        banned = {"banned_regex": [], "warn_regex": []}
        with open(workspace / "banned_phrases.yaml", "w") as f:
            yaml.dump(banned, f)

        scene_path = workspace / "scenes" / "0002_scene.md"
        scene_path.write_text("# Scene 0002 — Override Test\n\nThe water was cold.")
        return workspace, scene_path

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_setup_override_changes_effective_location(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "She stood at the pool edge."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        result = draft_scene(
            scene_path,
            workspace_root=workspace,
            use_lore=False,
            setup_override={
                "location_current": "Pool Antechamber",
                "time_of_day": "Late morning",
                "who_present": ["Phoenix", "Putin"],
                "scene_goal": "Watch him swim",
            },
        )

        # Effective location should be overridden
        assert result["effective_location"] == "Pool Antechamber"
        assert result["effective_who_present"] == ["Phoenix", "Putin"]
        assert result["setup_source"] == "runtime_override"

        # The prompt sent to the provider must contain the overridden location
        call_args = mock_provider.generate.call_args
        prompt_sent = call_args[0][0]
        assert "Pool Antechamber" in prompt_sent

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_per_scene_setup_file_overrides_state_yaml(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)

        # Write a per-scene setup file
        setup_path = scene_path.with_name(f"{scene_path.stem}.setup.yaml")
        yaml.safe_dump(
            {
                "location_current": "Kremlin Office",
                "who_present": ["Putin"],
                "scene_goal": "Sign the directive",
            },
            setup_path.open("w"),
        )

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "He signed without reading it."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        result = draft_scene(scene_path, workspace_root=workspace, use_lore=False)

        # state.yaml has Library, but setup file says Kremlin Office
        assert result["effective_location"] == "Kremlin Office"
        assert result["setup_source"] == "per-scene setup file"

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_runtime_override_beats_setup_file(self, mock_settings, mock_get_provider, tmp_path):
        workspace, scene_path = self._setup_workspace(tmp_path)

        # Write a per-scene setup file
        setup_path = scene_path.with_name(f"{scene_path.stem}.setup.yaml")
        yaml.safe_dump(
            {"location_current": "Kremlin Office"},
            setup_path.open("w"),
        )

        mock_settings.workspace_root = workspace
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "She waited in the pool room."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene
        result = draft_scene(
            scene_path,
            workspace_root=workspace,
            use_lore=False,
            setup_override={"location_current": "Pool Antechamber"},
        )

        # Runtime override wins over both state.yaml and setup file
        assert result["effective_location"] == "Pool Antechamber"
        assert result["setup_source"] == "runtime_override"


# ── Setup validation ──────────────────────────────────────────────────
class TestSetupValidation:
    def test_missing_location_is_caught(self):
        from ui.pages.write import _validate_setup_for_draft
        errs = _validate_setup_for_draft({"location_current": "", "who_present": ["Alice"], "scene_goal": "Find the letter"})
        assert any("Location" in e for e in errs)

    def test_unknown_location_is_caught(self):
        from ui.pages.write import _validate_setup_for_draft
        errs = _validate_setup_for_draft({"location_current": "Unknown", "who_present": ["Alice"], "scene_goal": "Test"})
        assert any("Location" in e for e in errs)

    def test_empty_present_is_caught(self):
        from ui.pages.write import _validate_setup_for_draft
        errs = _validate_setup_for_draft({"location_current": "Library", "who_present": [], "scene_goal": "Test"})
        assert any("Present" in e for e in errs)

    def test_empty_goal_is_caught(self):
        from ui.pages.write import _validate_setup_for_draft
        errs = _validate_setup_for_draft({"location_current": "Library", "who_present": ["Alice"], "scene_goal": ""})
        assert any("goal" in e.lower() for e in errs)

    def test_valid_setup_returns_no_errors(self):
        from ui.pages.write import _validate_setup_for_draft
        errs = _validate_setup_for_draft({
            "location_current": "Kremlin Office",
            "who_present": ["Putin", "Phoenix"],
            "scene_goal": "Sign the directive",
        })
        assert errs == []
