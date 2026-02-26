from pathlib import Path

import harness.config as _cfg
from harness.prompt_builder import build_revise_prompt
from harness.providers import get_provider
from harness.lint.rules import load_style_rules, load_banned_phrases, load_world_bible
from harness.lint.style import lint_style
from harness.lint.continuity import lint_continuity
from harness.pipelines.draft import load_continuity_ledger
from harness.feedback import (
    load_recent_corrections,
    format_corrections_for_prompt,
    load_recent_memory_notes,
    format_memory_notes_for_prompt,
    load_recent_scene_examples,
    format_scene_examples_for_prompt,
)


def revise_draft(
    draft_text: str,
    workspace_root: Path = _cfg.settings.workspace_root,
) -> dict:
    """Revise a draft to fix violations."""
    state_path = workspace_root / "state.yaml"
    ledger = load_continuity_ledger(state_path)

    rules_path = workspace_root / "style_rules.yaml"
    rules = load_style_rules(rules_path)

    banned_path = workspace_root / "banned_phrases.yaml"
    banned = load_banned_phrases(banned_path)

    world_bible = load_world_bible(workspace_root)

    style_violations = lint_style(draft_text, banned, scene_location=ledger.location_current)
    continuity_violations = lint_continuity(draft_text, ledger)

    style_msgs = [v.message for v in style_violations]
    continuity_msgs = [v.message for v in continuity_violations]

    corrections_text = format_corrections_for_prompt(
        load_recent_corrections(workspace_root)
    )
    memory_notes_text = format_memory_notes_for_prompt(
        load_recent_memory_notes(workspace_root)
    )
    scene_examples_text = format_scene_examples_for_prompt(
        load_recent_scene_examples(workspace_root)
    )
    guidance_text = "\n\n".join(
        part for part in (corrections_text, memory_notes_text, scene_examples_text) if part
    )

    system_msg, user_msg = build_revise_prompt(
        draft_text, style_msgs, continuity_msgs, ledger, rules,
        world_bible=world_bible,
        corrections=guidance_text,
    )

    _cfg.settings.validate_provider()
    provider = get_provider(
        _cfg.settings.provider,
        _cfg.settings.anthropic_api_key or _cfg.settings.openai_api_key,
        _cfg.settings.model_name,
    )
    revised_text = provider.generate(
        user_msg, max_tokens=_cfg.settings.max_tokens,
        system=system_msg, temperature=0.6,
    )

    style_violations_after = lint_style(revised_text, banned, scene_location=ledger.location_current)
    continuity_violations_after = lint_continuity(revised_text, ledger)

    return {
        "revised_text": revised_text,
        "style_violations": style_violations_after,
        "continuity_violations": continuity_violations_after,
    }
