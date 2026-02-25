from pathlib import Path
import re
import yaml

import harness.config as _cfg
from harness.models import ContinuityLedger
from harness.prompt_builder import build_draft_prompt, build_summary_prompt, build_revise_prompt
from harness.providers import get_provider
from harness.lore.retrieve import retrieve_lore, extract_keywords
from harness.lint.rules import load_style_rules, load_banned_phrases, load_world_bible
from harness.lint.style import lint_style
from harness.lint.continuity import lint_continuity
from harness.feedback import (
    load_recent_corrections,
    format_corrections_for_prompt,
    load_recent_memory_notes,
    format_memory_notes_for_prompt,
    load_recent_scene_examples,
    format_scene_examples_for_prompt,
)
from harness.consequence import (
    load_trajectory_state,
    save_trajectory_state,
    extract_outcomes,
    apply_consequences,
    compile_behavior_constraints,
    detect_irreversible_change,
    TrajectoryState,
)


def _load_recent_scene_context(
    workspace_root: Path,
    limit: int = 3,
    max_chars_per_scene: int = 1200,
    exclude_scene_stem: str | None = None,
) -> list[str]:
    """Load short snippets from recent scene outputs for continuity memory."""
    output_dir = workspace_root / "outputs"
    if not output_dir.exists():
        return []

    files = [p for p in output_dir.glob("*.md") if p.is_file()]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    snippets: list[str] = []
    for p in files:
        stem = p.stem
        if exclude_scene_stem and stem.startswith(exclude_scene_stem):
            continue
        if not any(tag in stem for tag in ("_revised", "_draft", "_edited", "_summary")):
            continue

        text = p.read_text(encoding="utf-8", errors="replace").strip()
        if not text:
            continue

        # Keep the tail to preserve the latest continuity facts.
        tail = text[-max_chars_per_scene:]
        snippets.append(f"**recent_scene::{stem}**\n{tail}")
        if len(snippets) >= limit:
            break

    return snippets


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

    with open(state_path, "r", encoding="utf-8", errors="replace") as f:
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
    text = scene_content.strip()

    # Remove one or more leading HTML comments (e.g., CURRENT STATE snapshots).
    while True:
        m = re.match(r"^\s*<!--.*?-->\s*", text, flags=re.DOTALL)
        if not m:
            break
        text = text[m.end():]

    lines = text.split('\n')
    seed_start = 0

    # If we find a markdown heading, seed starts after it.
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
    use_consequence_engine: bool = True,
    storyline_id: str = "default",
) -> dict:
    """Generate a draft of a scene.

    When use_consequence_engine=True (default), the Consequence Engine:
    1. Loads persisted TrajectoryState for this storyline.
    2. Compiles BehaviorConstraints from it and injects them into the prompt.
    3. After generation, extracts OutcomeSignals from the draft.
    4. Applies them to update TrajectoryState.
    5. Runs the Irreversibility Gate and flags if the scene changed nothing.
    6. Saves updated state to disk.
    """
    with open(scene_path, "r", encoding="utf-8", errors="replace") as f:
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
    recent_scene_snippets = _load_recent_scene_context(
        workspace_root,
        limit=3,
        max_chars_per_scene=1200,
        exclude_scene_stem=scene_path.stem,
    )
    lore_snippets = recent_scene_snippets + lore_snippets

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

    # ── Consequence Engine: load state + compile constraints ──────────────
    trajectory_state: TrajectoryState | None = None
    behavior_constraints = None
    if use_consequence_engine:
        trajectory_state = load_trajectory_state(workspace_root, storyline_id)
        behavior_constraints = compile_behavior_constraints(trajectory_state)

    system_msg, user_msg = build_draft_prompt(
        ledger, rules, seed_text, lore_snippets,
        world_bible=world_bible,
        corrections=guidance_text,
        behavior_constraints=behavior_constraints,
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

    # ── Consequence Engine: extract outcomes + update state + gate ────────
    consequence_result: dict = {}
    if use_consequence_engine and trajectory_state is not None:
        import copy
        state_before = copy.deepcopy(trajectory_state)
        scene_label = scene_path.stem

        outcome_signals = extract_outcomes(draft_text, scene_label=scene_label)
        updated_state, changelog = apply_consequences(
            trajectory_state, outcome_signals, scene_label=scene_label
        )
        gate_report = detect_irreversible_change(
            draft_text, state_before, updated_state, outcome_signals
        )

        save_trajectory_state(updated_state, workspace_root)

        consequence_result = {
            "trajectory_state": updated_state,
            "outcome_signals": outcome_signals,
            "changelog": changelog,
            "gate_report": gate_report,
            "behavior_constraints": behavior_constraints,
        }

    result = {
        "draft_text": draft_text,
        "style_violations": style_violations,
        "continuity_violations": continuity_violations,
    }
    if consequence_result:
        result["consequence"] = consequence_result

    return result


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
    recent_scene_snippets = _load_recent_scene_context(
        workspace_root,
        limit=3,
        max_chars_per_scene=1200,
    )
    lore_snippets = recent_scene_snippets + lore_snippets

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

    system_msg, user_msg = build_summary_prompt(
        ledger, rules, beats, lore_snippets,
        start_location=start_location,
        end_location=end_location,
        world_bible=world_bible,
        corrections=guidance_text,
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

    return {
        "draft_text": draft_text,
        "style_violations": style_violations,
        "continuity_violations": [],
    }
