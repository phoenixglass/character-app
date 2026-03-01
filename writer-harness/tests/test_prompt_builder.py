"""Tests for harness.prompt_builder — prompt construction."""
import pytest
from harness.models import ContinuityLedger, StyleRules
from harness.prompt_builder import (
    PromptBuilder,
    build_draft_prompt,
    build_summary_prompt,
    build_revise_prompt,
)


def _ledger():
    return ContinuityLedger(
        location_current="Library",
        time_of_day="afternoon",
        date_or_day_count="Day 3",
        elapsed_time_since_last_scene="30 minutes",
        who_present=["Alice", "Bob"],
        scene_goal="Confrontation",
        tone_profile="cold",
    )


def _rules():
    return StyleRules(
        hard_rules={"pov": ["No second person", "Stay in third person"]},
        soft_preferences={"style": ["Clean prose"]},
        output_targets={"length_words": [600, 1200]},
    )


def _combined(result):
    """Join a (system, user) tuple into one string for content checks."""
    system, user = result
    return f"{system}\n\n{user}"


# ── PromptBuilder ───────────────────────────────────────────────────
class TestPromptBuilder:
    def test_empty_build(self):
        pb = PromptBuilder()
        result = pb.build()
        assert result == ""

    def test_add_system(self):
        pb = PromptBuilder()
        pb.add_system("You are a writer.")
        result = pb.build()
        assert "SYSTEM" in result
        assert "You are a writer." in result

    def test_add_continuity_ledger(self):
        pb = PromptBuilder()
        pb.add_continuity_ledger(_ledger())
        result = pb.build()
        assert "CONTINUITY_LEDGER" in result
        assert "Library" in result
        assert "Alice" in result

    def test_add_style_rules(self):
        pb = PromptBuilder()
        pb.add_style_rules(_rules())
        result = pb.build()
        assert "HARD RULES" in result
        assert "No second person" in result
        assert "SOFT PREFERENCES" in result
        assert "OUTPUT TARGETS" in result

    def test_add_lore_snippets_empty(self):
        pb = PromptBuilder()
        pb.add_lore_snippets([])
        result = pb.build()
        assert "No lore retrieved" in result

    def test_add_lore_snippets(self):
        pb = PromptBuilder()
        pb.add_lore_snippets(["**Alice**\nShe is the protagonist."])
        result = pb.build()
        assert "Alice" in result
        assert "[1]" in result

    def test_add_user_seed(self):
        pb = PromptBuilder()
        pb.add_user_seed("She opened the door.")
        result = pb.build()
        assert "She opened the door." in result

    def test_section_ordering(self):
        pb = PromptBuilder()
        pb.add_task("Generate prose.")
        pb.add_system("You are a writer.")
        result = pb.build()
        # SYSTEM should appear before TASK
        assert result.index("SYSTEM") < result.index("TASK")

    def test_chaining(self):
        pb = PromptBuilder()
        result = pb.add_system("sys").add_user_seed("seed").add_task("task")
        assert result is pb  # returns self for chaining

    def test_build_split_system_contains_system_text(self):
        pb = PromptBuilder()
        pb.add_system("You are a writer.")
        system, user = pb.build_split()
        assert "You are a writer." in system

    def test_build_split_style_rules_in_system(self):
        pb = PromptBuilder()
        pb.add_system("sys")
        pb.add_style_rules(_rules())
        system, user = pb.build_split()
        assert "HARD RULES" in system
        assert "No second person" in system

    def test_build_split_user_contains_task(self):
        pb = PromptBuilder()
        pb.add_task("Generate prose.")
        system, user = pb.build_split()
        assert "TASK" in user
        assert "Generate prose." in user


# ── build_draft_prompt ──────────────────────────────────────────────
class TestBuildDraftPrompt:
    def test_contains_all_sections(self):
        system, user = build_draft_prompt(_ledger(), _rules(), "She entered the room.")
        combined = f"{system}\n\n{user}"
        assert "writing assistant" in combined
        assert "CONTINUITY_LEDGER" in combined
        assert "HARD RULES" in combined
        assert "SEED" in combined
        assert "TASK" in combined

    def test_contains_location(self):
        combined = _combined(build_draft_prompt(_ledger(), _rules(), "She looked around."))
        assert "Library" in combined

    def test_with_lore(self):
        combined = _combined(build_draft_prompt(
            _ledger(), _rules(), "seed text",
            lore_snippets=["**Note**\nSome lore"],
        ))
        assert "Some lore" in combined

    def test_without_lore(self):
        combined = _combined(build_draft_prompt(_ledger(), _rules(), "seed text"))
        assert "No lore retrieved" in combined

    def test_contains_anti_meta_rules(self):
        combined = _combined(build_draft_prompt(_ledger(), _rules(), "seed"))
        assert "ANTI-META" in combined

    def test_contains_anti_bloat_rules(self):
        combined = _combined(build_draft_prompt(_ledger(), _rules(), "seed"))
        assert "ANTI-BLOAT" in combined

    def test_contains_register_lock_rules(self):
        combined = _combined(build_draft_prompt(_ledger(), _rules(), "seed"))
        assert "Register lock: restrained, forensic, close-third narration with quiet dread." in combined
        assert "Keep stakes implicit and bureaucratic" in combined

    def test_system_separate_from_user(self):
        system, user = build_draft_prompt(_ledger(), _rules(), "seed")
        assert "writing assistant" in system
        assert "SEED" in user
        assert "TASK" in user

    def test_style_rules_in_system(self):
        system, user = build_draft_prompt(_ledger(), _rules(), "seed")
        assert "HARD RULES" in system

    def test_control_field_block_injected_when_putin_present(self):
        ledger = _ledger().model_copy(update={"who_present": ["Putin", "Phoenix"]})
        system, user = build_draft_prompt(ledger, _rules(), "seed")
        combined = f"{system}\n\n{user}"
        assert "CONTROL FIELD RULE (HARD)" in combined
        assert "Planner MUST add to location_ecology.banned_generic_items" in combined

    def test_control_field_block_not_injected_for_memory_scene(self):
        ledger = _ledger().model_copy(
            update={"who_present": ["Putin", "Phoenix"], "memory_flag": True}
        )
        system, user = build_draft_prompt(ledger, _rules(), "seed")
        combined = f"{system}\n\n{user}"
        assert "CONTROL FIELD RULE (HARD)" not in combined

    def test_texture_instructions_disallow_front_loaded_list_behavior(self):
        from harness.models import SceneTexture, TexturePolicy

        texture = SceneTexture(
            ambient_sounds=["a door closing"],
            minor_objects=["a pen on the table"],
            irrelevant_detail="the clock was two minutes fast",
        )
        system, user = build_draft_prompt(
            _ledger(),
            _rules(),
            "seed",
            texture=texture,
            texture_policy=TexturePolicy(texture_strength=2),
        )
        combined = f"{system}\n\n{user}"
        assert "Do NOT cluster texture in the opening paragraph" in combined
        assert "Distribute texture naturally across the scene" in combined



    def test_scene_goal_and_goal_enforcement_in_task(self):
        ledger = _ledger().model_copy(update={"scene_goal": "Secure the package before sunrise"})
        combined = _combined(build_draft_prompt(ledger, _rules(), "seed"))
        assert "SCENE GOAL (MANDATORY): Secure the package before sunrise" in combined
        assert "GOAL ENFORCEMENT:" in combined

    def test_scene_setup_constraints_promoted_to_mandatory_task_block(self):
        ledger = _ledger().model_copy(
            update={
                "physical_constraints": {
                    "scene_setup_constraints": "No firearms discharged; keep all dialogue whispered."
                }
            }
        )
        combined = _combined(build_draft_prompt(ledger, _rules(), "seed"))
        assert "SCENE CONSTRAINTS (USER-SPECIFIED, MANDATORY):" in combined
        assert "No firearms discharged; keep all dialogue whispered." in combined

    def test_texture_instructions_enforce_control_grade_details(self):
        from harness.models import SceneTexture, TexturePolicy

        texture = SceneTexture(
            ambient_sounds=["a door closing"],
            minor_objects=["a pen on the table"],
            irrelevant_detail="the clock was two minutes fast",
        )
        combined = _combined(build_draft_prompt(
            _ledger(),
            _rules(),
            "seed",
            texture=texture,
            texture_policy=TexturePolicy(texture_strength=2),
        ))
        assert "no civilian-wear cues" in combined
        assert "no squeaky/broken/bent/dusty" in combined





    def test_revise_prompt_includes_scene_goal_and_constraint_enforcement(self):
        ledger = _ledger().model_copy(
            update={
                "scene_goal": "Extract a clear admission",
                "physical_constraints": {"scene_setup_constraints": "No physical contact."},
            }
        )
        system, user = build_revise_prompt(
            "Draft text",
            ["Fix passive voice"],
            [],
            ledger,
            _rules(),
        )
        combined = f"{system}\n\n{user}"
        assert "SCENE GOAL (MUST PRESERVE AND ADVANCE): Extract a clear admission" in combined
        assert "GOAL & CONSTRAINT ENFORCEMENT:" in combined
# ── build_summary_prompt ───────────────────────────────────────────
class TestBuildSummaryPrompt:
    def test_contains_all_sections(self):
        beats = "Pick her up from house\nDrive to airport\nFly to Russia"
        combined = _combined(build_summary_prompt(_ledger(), _rules(), beats))
        assert "writing assistant" in combined
        assert "CONTINUITY_LEDGER" in combined
        assert "HARD RULES" in combined
        assert "SEED" in combined
        assert "TASK" in combined

    def test_contains_beats(self):
        beats = "Pick her up from house\nDrive to airport"
        combined = _combined(build_summary_prompt(_ledger(), _rules(), beats))
        assert "Pick her up from house" in combined
        assert "Drive to airport" in combined

    def test_mentions_montage(self):
        beats = "Some beat"
        combined = _combined(build_summary_prompt(_ledger(), _rules(), beats))
        assert "MONTAGE" in combined or "montage" in combined

    def test_mentions_word_target(self):
        beats = "Some beat"
        combined = _combined(build_summary_prompt(_ledger(), _rules(), beats))
        assert "600" in combined and "1200" in combined

    def test_with_lore(self):
        beats = "Some beat"
        combined = _combined(build_summary_prompt(
            _ledger(), _rules(), beats,
            lore_snippets=["**Note**\nSome lore"],
        ))
        assert "Some lore" in combined

    def test_without_lore(self):
        beats = "Some beat"
        combined = _combined(build_summary_prompt(_ledger(), _rules(), beats))
        assert "No lore retrieved" in combined

    def test_with_start_and_end_locations(self):
        beats = "Drive to airport\nFly to Moscow"
        combined = _combined(build_summary_prompt(
            _ledger(), _rules(), beats,
            start_location="Norwalk, CT",
            end_location="Valdai compound",
        ))
        assert "STARTS AT: Norwalk, CT" in combined
        assert "ENDS AT: Valdai compound" in combined
        assert "Multiple locations" in combined

    def test_with_end_location_only(self):
        beats = "Drive to compound"
        combined = _combined(build_summary_prompt(
            _ledger(), _rules(), beats,
            end_location="Interrogation room",
        ))
        assert "ENDS AT: Interrogation room" in combined
        assert "STARTS AT" not in combined

    def test_without_locations(self):
        beats = "Some beat"
        combined = _combined(build_summary_prompt(_ledger(), _rules(), beats))
        assert "JOURNEY" not in combined


# ── build_revise_prompt ─────────────────────────────────────────────
class TestBuildRevisePrompt:
    def test_contains_violations(self):
        combined = _combined(build_revise_prompt(
            "draft text here",
            ["Banned: breath hitch"],
            ["Location missing"],
            _ledger(),
            _rules(),
        ))
        assert "breath hitch" in combined
        assert "Location missing" in combined

    def test_no_violations(self):
        combined = _combined(build_revise_prompt(
            "clean draft", [], [], _ledger(), _rules(),
        ))
        assert "No violations found" in combined

    def test_contains_draft_text(self):
        combined = _combined(build_revise_prompt(
            "She looked out the window.",
            [], [], _ledger(), _rules(),
        ))
        assert "She looked out the window." in combined

    def test_system_mentions_revision(self):
        system, user = build_revise_prompt("draft", [], [], _ledger(), _rules())
        assert "revision assistant" in system

    def test_task_mentions_location(self):
        combined = _combined(build_revise_prompt("draft", [], [], _ledger(), _rules()))
        assert "Library" in combined

    def test_task_mentions_anti_meta(self):
        combined = _combined(build_revise_prompt("draft", [], [], _ledger(), _rules()))
        assert "ANTI-META" in combined

    def test_section_ordering(self):
        system, user = build_revise_prompt(
            "draft text",
            ["some violation"],
            [],
            _ledger(),
            _rules(),
        )
        # VIOLATIONS should appear before TASK in user message
        assert user.index("VIOLATIONS") < user.index("TASK")
        # DRAFT_TEXT should appear before TASK in user message
        assert user.index("DRAFT_TEXT") < user.index("TASK")
