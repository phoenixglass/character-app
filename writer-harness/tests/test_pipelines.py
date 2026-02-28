"""Tests for harness.pipelines.draft and harness.pipelines.revise."""
import pytest
import yaml
from pathlib import Path
from unittest.mock import patch, MagicMock
from harness.pipelines.draft import (
    load_continuity_ledger,
    extract_seed_text,
    _apply_scene_setup_overrides,
)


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
