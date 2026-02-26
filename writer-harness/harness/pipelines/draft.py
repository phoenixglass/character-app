from pathlib import Path
import yaml

import harness.config as _cfg
from harness.models import ContinuityLedger
from harness.prompt_builder import build_draft_prompt, build_summary_prompt, build_revise_prompt
from harness.providers import get_provider
from harness.lore.retrieve import retrieve_lore, extract_keywords
from harness.lint.rules import load_style_rules, load_banned_phrases, load_world_bible
from harness.lint.style import lint_style
from harness.lint.continuity import lint_continuity
from harness.feedback import load_recent_corrections, format_corrections_for_prompt
from harness.world_state import (
    load_world_state,
    save_world_state,
    apply_scene_delta,
    compute_scene_delta,
)


def load_continuity_ledger(state_path: Path) -> ContinuityLedger:
    """Load ledger from YAML."""
    if not state_path.exists():
        return ContinuityLedger(
            location_current="Unknown",
            time_of_day="unknown",
            date_or_day_count="unknown",
            elapsed_time_since_last_scene="unknown",
            who_present=[],
        )

    with open(state_path, "r") as f:
        data = yaml.safe_load(f) or {}

    if not data:
        return ContinuityLedger(
            location_current="Unknown",
            time_of_day="unknown",
            date_or_day_count="unknown",
            elapsed_time_since_last_scene="unknown",
            who_present=[],
        )

    return ContinuityLedger(**data)


def extract_seed_text(scene_content: str) -> str:
    """Extract seed text from scene file.

    Skips the HTML comment state block and the first ``# Heading`` line,
    returning everything after them as the seed text.  Works with any
    heading (not just ``# Scene NNNN``).
    """
    lines = scene_content.split('\n')
    seed_start = 0

    for i, line in enumerate(lines):
        if line.startswith('# '):
            seed_start = i + 1
            break

    return '\n'.join(lines[seed_start:]).strip()


def draft_scene(
    scene_path: Path,
    workspace_root: Path = _cfg.settings.workspace_root,
    lore_k: int = 8,
    use_lore: bool = True,
) -> dict:
    """Generate a draft of a scene."""
    with open(scene_path, "r") as f:
        scene_content = f.read()

    seed_text = extract_seed_text(scene_content)

    state_path = workspace_root / "state.yaml"
    ledger = load_continuity_ledger(state_path)

    rules_path = workspace_root / "style_rules.yaml"
    rules = load_style_rules(rules_path)

    banned_path = workspace_root / "banned_phrases.yaml"
    banned = load_banned_phrases(banned_path)

    world_bible = load_world_bible(workspace_root)

    lore_snippets = []
    if use_lore:
        keywords = extract_keywords(seed_text + " " + ledger.location_current)
        lore_dir = workspace_root / "lore"
        lore_snippets = retrieve_lore(keywords, lore_dir, top_k=lore_k)

    system_msg, user_msg = build_draft_prompt(
        ledger, rules, seed_text, lore_snippets,
        world_bible=world_bible,
        corrections=format_corrections_for_prompt(
            load_recent_corrections(workspace_root)
        ),
    )

    _cfg.settings.validate_provider()
    provider = get_provider(
        _cfg.settings.provider,
        _cfg.settings.anthropic_api_key or _cfg.settings.openai_api_key,
        _cfg.settings.model_name,
    )
    draft_text = provider.generate(
        user_msg, max_tokens=_cfg.settings.max_tokens,
        system=system_msg, temperature=0.7,
    )

    style_violations = lint_style(draft_text, banned, scene_location=ledger.location_current)
    continuity_violations = lint_continuity(draft_text, ledger)

    # Auto-revise: if violations found, run one revision pass automatically
    errors = [v for v in style_violations if v.severity == "error"]
    if errors:
        style_msgs = [v.message for v in style_violations]
        cont_msgs = [v.message for v in continuity_violations]
        rev_system, rev_user = build_revise_prompt(
            draft_text, style_msgs, cont_msgs, ledger, rules,
            world_bible=world_bible,
        )
        draft_text = provider.generate(
            rev_user, max_tokens=_cfg.settings.max_tokens,
            system=rev_system, temperature=0.6,
        )
        style_violations = lint_style(draft_text, banned, scene_location=ledger.location_current)
        continuity_violations = lint_continuity(draft_text, ledger)

    # Persist world-state delta after scene generation
    world_state = load_world_state("default")
    next_world_state = dict(world_state)
    next_world_state["current_scene_id"] = scene_path.stem
    delta = compute_scene_delta(world_state, next_world_state)
    if delta:
        updated_world_state = apply_scene_delta(world_state, delta)
        save_world_state("default", updated_world_state)

    return {
        "draft_text": draft_text,
        "style_violations": style_violations,
        "continuity_violations": continuity_violations,
    }


def draft_summary(
    beats: str,
    workspace_root: Path = _cfg.settings.workspace_root,
    lore_k: int = 8,
    use_lore: bool = True,
    start_location: str | None = None,
    end_location: str | None = None,
) -> dict:
    """Generate a compressed summary/montage from a list of beats."""
    state_path = workspace_root / "state.yaml"
    ledger = load_continuity_ledger(state_path)

    rules_path = workspace_root / "style_rules.yaml"
    rules = load_style_rules(rules_path)

    banned_path = workspace_root / "banned_phrases.yaml"
    banned = load_banned_phrases(banned_path)

    world_bible = load_world_bible(workspace_root)

    lore_snippets = []
    if use_lore:
        keywords = extract_keywords(beats + " " + ledger.location_current)
        lore_dir = workspace_root / "lore"
        lore_snippets = retrieve_lore(keywords, lore_dir, top_k=lore_k)

    system_msg, user_msg = build_summary_prompt(
        ledger, rules, beats, lore_snippets,
        start_location=start_location,
        end_location=end_location,
        world_bible=world_bible,
        corrections=format_corrections_for_prompt(
            load_recent_corrections(workspace_root)
        ),
    )

    _cfg.settings.validate_provider()
    provider = get_provider(
        _cfg.settings.provider,
        _cfg.settings.anthropic_api_key or _cfg.settings.openai_api_key,
        _cfg.settings.model_name,
    )
    draft_text = provider.generate(
        user_msg, max_tokens=_cfg.settings.max_tokens,
        system=system_msg, temperature=0.7,
    )

    # Skip scene_containment and continuity for summaries (location changes expected)
    style_violations = lint_style(
        draft_text, banned, scene_location=ledger.location_current,
        skip_categories=["scene_containment"],
    )

    # Auto-revise: if violations found, run one revision pass automatically
    errors = [v for v in style_violations if v.severity == "error"]
    if errors:
        style_msgs = [v.message for v in style_violations]
        rev_system, rev_user = build_revise_prompt(
            draft_text, style_msgs, [], ledger, rules,
            world_bible=world_bible,
        )
        draft_text = provider.generate(
            rev_user, max_tokens=_cfg.settings.max_tokens,
            system=rev_system, temperature=0.6,
        )
        style_violations = lint_style(
            draft_text, banned, scene_location=ledger.location_current,
            skip_categories=["scene_containment"],
        )

    # Persist world-state delta after summary generation
    world_state = load_world_state("default")
    next_world_state = dict(world_state)
    next_world_state["current_scene_id"] = "summary"
    delta = compute_scene_delta(world_state, next_world_state)
    if delta:
        updated_world_state = apply_scene_delta(world_state, delta)
        save_world_state("default", updated_world_state)

    return {
        "draft_text": draft_text,
        "style_violations": style_violations,
        "continuity_violations": [],
    }
