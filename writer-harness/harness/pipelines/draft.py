from pathlib import Path
from typing import Optional, Any
import re
import yaml
from pydantic import ValidationError

import harness.config as _cfg
from harness.models import ContinuityLedger, TexturePolicy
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
from harness.feedback import (
    load_recent_corrections,
    format_corrections_for_prompt,
    load_recent_memory_notes,
    format_memory_notes_for_prompt,
    load_recent_scene_examples,
    format_scene_examples_for_prompt,
)
from harness.scene_texture import (
    generate_scene_texture,
    load_location_yaml,
    infer_site_type,
    TextureMemory,
)
from harness.scene_texture_validate import (
    validate_texture,
    check_texture_inclusion,
)
from harness.consequence import (
    load_trajectory_state,
    save_trajectory_state,
    extract_outcomes,
    apply_consequences,
    compile_behavior_constraints,
    detect_irreversible_change,
    validate_scene_against_regime,
    activate_counterfactual_intrusions,
)


def _control_field_applies(ledger: ContinuityLedger) -> bool:
    control = ledger.control_field
    if not control.enabled:
        return False
    present = {name.lower() for name in ledger.who_present}
    control_present = any(name.lower() in present for name in control.high_control_characters)
    if not control_present:
        return False
    if not control.exception_if_memory:
        return True
    if ledger.memory_flag:
        return False
    if "memory" in (ledger.tone_profile or "").lower():
        return False
    day_count = (ledger.date_or_day_count or "").lower()
    return not any(token in day_count for token in ("memory", "flashback", "past"))


def _find_control_field_banned_hits(text: str, ledger: ContinuityLedger) -> list[str]:
    terms = ledger.control_field.motel_token_ban + ledger.control_field.generic_office_ban
    lower = text.lower()
    return [term for term in terms if term.lower() in lower]


def _planned_delta_achieved(text: str, planned_delta: str) -> bool:
    if not planned_delta.strip():
        return True
    tail_chars = max(int(len(text) * 0.2), 1)
    tail = text[-tail_chars:].lower()
    keywords = [w.lower() for w in re.findall(r"[A-Za-z]{4,}", planned_delta)]
    if not keywords:
        return True
    return any(word in tail for word in keywords)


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
    default_ledger = ContinuityLedger(
        location_current="Unknown",
        time_of_day="unknown",
        date_or_day_count="unknown",
        elapsed_time_since_last_scene="unknown",
        who_present=[],
    )

    if not state_path.exists():
        return default_ledger

    try:
        with open(state_path, "r", encoding="utf-8", errors="replace") as f:
            data = yaml.safe_load(f) or {}
    except yaml.YAMLError:
        return default_ledger

    if not data or not isinstance(data, dict):
        return default_ledger

    def _coerce_list(value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, list):
            return [str(item) for item in value if item is not None]
        if isinstance(value, str):
            return [value]
        return []

    def _coerce_optional_dict(value: Any) -> dict[str, Any] | None:
        return value if isinstance(value, dict) else None

    def _coerce_int(value: Any, default: int = 0) -> int:
        if isinstance(value, bool):
            return default
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            try:
                return int(value.strip())
            except ValueError:
                return default
        return default

    normalized_data = dict(data)
    normalized_data["who_present"] = _coerce_list(data.get("who_present"))
    normalized_data["persistent_objects"] = _coerce_list(data.get("persistent_objects"))
    normalized_data["devices_and_objects_in_scene"] = _coerce_list(data.get("devices_and_objects_in_scene"))
    normalized_data["unresolved_objects"] = _coerce_list(data.get("unresolved_objects"))
    normalized_data["open_threads"] = _coerce_list(data.get("open_threads"))

    normalized_data["transport_last_leg"] = _coerce_optional_dict(data.get("transport_last_leg"))
    normalized_data["physical_constraints"] = _coerce_optional_dict(data.get("physical_constraints"))
    normalized_data["last_known_locations"] = _coerce_optional_dict(data.get("last_known_locations"))

    normalized_data["proximity_level"] = _coerce_int(data.get("proximity_level"), default=0)
    normalized_data["fatigue_strain"] = _coerce_int(data.get("fatigue_strain"), default=0)

    for field in (
        "location_current",
        "time_of_day",
        "date_or_day_count",
        "elapsed_time_since_last_scene",
    ):
        value = data.get(field)
        if value in (None, ""):
            normalized_data[field] = getattr(default_ledger, field)
        else:
            normalized_data[field] = str(value)

    try:
        return ContinuityLedger(**normalized_data)
    except ValidationError:
        return default_ledger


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


def _load_scene_setup(scene_path: Path) -> dict[str, Any]:
    """Load optional per-scene setup overrides from ``*.setup.yaml``."""
    setup_path = scene_path.with_name(f"{scene_path.stem}.setup.yaml")
    if not setup_path.exists():
        return {}
    try:
        with open(setup_path, "r", encoding="utf-8", errors="replace") as f:
            data = yaml.safe_load(f) or {}
    except yaml.YAMLError:
        return {}
    return data if isinstance(data, dict) else {}


def _apply_scene_setup_overrides(ledger: ContinuityLedger, setup: dict[str, Any]) -> ContinuityLedger:
    """Return a copy of ``ledger`` with scene setup values applied when provided."""
    if not setup:
        return ledger

    updates: dict[str, Any] = {}
    for field in ("location_current", "time_of_day", "date_or_day_count", "scene_goal"):
        value = setup.get(field)
        if isinstance(value, str) and value.strip():
            updates[field] = value.strip()

    who_present = setup.get("who_present")
    if isinstance(who_present, str):
        parsed = [name.strip() for name in who_present.split(",") if name.strip()]
        updates["who_present"] = parsed
    elif isinstance(who_present, list):
        parsed = [str(name).strip() for name in who_present if str(name).strip()]
        updates["who_present"] = parsed

    tone = setup.get("tone")
    if isinstance(tone, str) and tone.strip():
        updates["tone_profile"] = tone.strip()

    constraints = setup.get("constraints")
    if isinstance(constraints, str) and constraints.strip():
        base = ledger.physical_constraints if isinstance(ledger.physical_constraints, dict) else {}
        updates["physical_constraints"] = {
            **base,
            "scene_setup_constraints": constraints.strip(),
        }

    if not updates:
        return ledger

    return ledger.model_copy(update=updates)


def draft_scene(
    scene_path: Path,
    workspace_root: Path = _cfg.settings.workspace_root,
    lore_k: int = 8,
    use_lore: bool = True,
    use_consequence_engine: bool = True,
    texture_policy: TexturePolicy | None = None,
    setup_override: dict[str, Any] | None = None,
    use_tension_protocol: bool = True,
    use_llm_lint: bool = False,
) -> dict:
    """Generate a draft of a scene.

    Parameters
    ----------
    scene_path:
        Path to the ``.md`` scene seed file.
    workspace_root:
        Workspace directory.
    lore_k:
        Number of lore snippets to retrieve.
    use_lore:
        Whether to run lore retrieval.
    texture_policy:
        Controls the Imagination Layer.  Pass ``TexturePolicy(texture_strength=0)``
        to disable, or ``None`` to use default (strength 2).
    use_consequence_engine:
        If True, loads trajectory state, injects constraints pre-draft, and
        applies post-draft updates (including counterfactual generation).
    setup_override:
        Optional dict of scene setup fields (location_current, time_of_day,
        who_present, scene_goal, tone, constraints) that override both
        ``state.yaml`` and the per-scene ``.setup.yaml`` file.  Supplied by
        the UI when the writer has modified setup fields without saving them.
    use_tension_protocol:
        If True, runs the Scene Tension Protocol: planner (LLM call #1),
        tension-aware writer prompt, and post-generation heuristic lint
        with optional auto-rewrite.
    use_llm_lint:
        If True and ``use_tension_protocol`` is True, also runs an LLM-based
        lint pass after the heuristic lint.
    """
    with open(scene_path, "r", encoding="utf-8", errors="replace") as f:
        scene_content = f.read()

    seed_text = extract_seed_text(scene_content)

    state_path = workspace_root / "state.yaml"
    ledger = load_continuity_ledger(state_path)

    # Build effective setup: file-based per-scene setup, then runtime override.
    file_setup = _load_scene_setup(scene_path)
    effective_setup: dict[str, Any] = {**file_setup, **(setup_override or {})}
    if effective_setup:
        ledger = _apply_scene_setup_overrides(ledger, effective_setup)

    # Track setup provenance for the prompt contract.
    if setup_override:
        _setup_source = "runtime_override"
    elif file_setup:
        _setup_source = "per-scene setup file"
    else:
        _setup_source = "state.yaml"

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

    # ------------------------------------------------------------------ #
    # Consequence Engine — single canonical load                           #
    # ------------------------------------------------------------------ #
    trajectory_state = None
    behavior_constraints = None
    regime = ""
    regime_overrides = {}
    if use_consequence_engine:
        trajectory_state = load_trajectory_state(workspace_root)
        trajectory_state, _ = activate_counterfactual_intrusions(trajectory_state)
        behavior_constraints = compile_behavior_constraints(
            trajectory_state,
            scene_context={
                "scene_id": scene_path.stem,
                "location_current": ledger.location_current,
                "seed_text": seed_text,
                "room_id": ledger.location_current,
            },
        )
        regime = trajectory_state.meta_phase.regime
        regime_overrides = trajectory_state.meta_phase.rule_overrides

    # ------------------------------------------------------------------ #
    # Imagination Layer — generate scene texture                           #
    # ------------------------------------------------------------------ #
    if texture_policy is None:
        texture_policy = TexturePolicy()

    texture = None
    texture_report = None
    if texture_policy.texture_strength > 0:
        scene_id = scene_path.stem
        room_id = ledger.location_current
        time_of_day = ledger.time_of_day
        site_type = infer_site_type(room_id)
        location_yaml = load_location_yaml(room_id, workspace_root)

        mem = TextureMemory(workspace_root)
        _tex_regime: Optional[str] = regime if regime else None
        _tex_security_posture: Optional[float] = None
        _tex_protocol_strictness: Optional[float] = None
        if trajectory_state is not None:
            _tex_security_posture = trajectory_state.cost_balances.security_posture
            _tex_protocol_strictness = trajectory_state.cost_balances.protocol_strictness
        texture = generate_scene_texture(
            scene_id=scene_id,
            room_id=room_id,
            time_of_day=time_of_day,
            site_type=site_type,
            location_yaml=location_yaml,
            policy=texture_policy,
            texture_memory=mem,
            regime=_tex_regime,
            security_posture=_tex_security_posture,
            protocol_strictness=_tex_protocol_strictness,
        )
        texture_report = validate_texture(texture, texture_policy)
        # If structural validation fails, downgrade to no texture rather than
        # propagating broken data.
        if not texture_report.passed:
            texture = None

    # ------------------------------------------------------------------ #
    # Scene Tension Protocol — Planner (LLM Call #1)                       #
    # ------------------------------------------------------------------ #
    _cfg.settings.validate_provider()
    provider = get_provider(
        _cfg.settings.provider,
        _cfg.settings.anthropic_api_key or _cfg.settings.openai_api_key,
        _cfg.settings.model_name,
    )

    scene_intent = None
    if use_tension_protocol:
        from harness.tension.planner import plan_scene
        # Build constraints text from setup + physical_constraints
        _constraints_parts = []
        if effective_setup.get("constraints"):
            _constraints_parts.append(str(effective_setup["constraints"]))
        if ledger.physical_constraints and isinstance(ledger.physical_constraints, dict):
            for _k, _v in ledger.physical_constraints.items():
                _constraints_parts.append(f"{_k}: {_v}")
        _constraints_text = "; ".join(_constraints_parts) if _constraints_parts else ""

        # Build continuity notes from recent scene snippets
        _continuity_text = "\n".join(
            snippet[:300] for snippet in recent_scene_snippets
        )[:600]

        scene_intent = plan_scene(
            ledger,
            provider,
            ecology_hint=effective_setup.get("location_current", ledger.location_current),
            constraints=_constraints_text,
            continuity_notes=_continuity_text,
        )

    # ------------------------------------------------------------------ #
    # Prompt assembly                                                      #
    # ------------------------------------------------------------------ #
    system_msg, user_msg = build_draft_prompt(
        ledger, rules, seed_text, lore_snippets,
        world_bible=world_bible,
        corrections=guidance_text,
        behavior_constraints=behavior_constraints,
        regime=regime,
        regime_overrides=regime_overrides,
        texture=texture,
        texture_policy=texture_policy,
        scene_intent=scene_intent,
    )
    draft_text = provider.generate(
        user_msg, max_tokens=_cfg.settings.max_tokens,
        system=system_msg, temperature=0.7,
    )

    style_violations = lint_style(draft_text, banned, scene_location=ledger.location_current)
    continuity_violations = lint_continuity(draft_text, ledger)

    regime_violations = []
    if use_consequence_engine and regime:
        regime_violations = validate_scene_against_regime(draft_text, regime)

    # Auto-revise: if violations found, run one revision pass automatically
    errors = [v for v in style_violations if v.severity == "error"]
    if errors or regime_violations:
        style_msgs = [v.message for v in style_violations]
        style_msgs.extend(regime_violations)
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

    # ------------------------------------------------------------------ #
    # Texture inclusion check + targeted repair loop                       #
    # ------------------------------------------------------------------ #
    if texture is not None and texture_policy.texture_strength > 0:
        inclusion = check_texture_inclusion(draft_text, texture, texture_policy)
        if not inclusion.passed:
            # Targeted repair: inject texture block and ask for rewrite
            # of opening + one mid-scene insertion only.
            repair_system, repair_user = _build_texture_repair_prompt(
                draft_text, texture, inclusion.missing_texture_items, ledger, rules,
                world_bible=world_bible,
                behavior_constraints=behavior_constraints,
            )
            draft_text = provider.generate(
                repair_user, max_tokens=_cfg.settings.max_tokens,
                system=repair_system, temperature=0.55,
            )
            # Re-lint after repair
            style_violations = lint_style(draft_text, banned, scene_location=ledger.location_current)
            continuity_violations = lint_continuity(draft_text, ledger)

    # ------------------------------------------------------------------ #
    # Control Field tripwire + auto-rewrite                              #
    # ------------------------------------------------------------------ #
    if _control_field_applies(ledger):
        banned_hits = _find_control_field_banned_hits(draft_text, ledger)
        planned_delta_failed = not _planned_delta_achieved(draft_text, ledger.planned_delta)
        if banned_hits or planned_delta_failed:
            control_msgs: list[str] = []
            if banned_hits:
                control_msgs.append(
                    "Control Field tripwire hit banned tokens/items: "
                    + ", ".join(sorted(set(banned_hits)))
                )
                control_msgs.append(
                    "Remove motel/noir/office filler; re-render environment using Control Field cues; "
                    "maintain continuity; implement planned_delta."
                )
            if planned_delta_failed:
                control_msgs.append(
                    "planned_delta not visibly achieved in final 20% of text; make the change explicit by scene end."
                )

            rev_system, rev_user = build_revise_prompt(
                draft_text,
                [*control_msgs],
                [v.message for v in continuity_violations],
                ledger,
                rules,
                world_bible=world_bible,
            )
            draft_text = provider.generate(
                rev_user,
                max_tokens=_cfg.settings.max_tokens,
                system=rev_system,
                temperature=0.55,
            )
            style_violations = lint_style(draft_text, banned, scene_location=ledger.location_current)
            continuity_violations = lint_continuity(draft_text, ledger)

    # Persist texture to memory on success
    if texture is not None and texture_policy.texture_strength > 0:
        mem = TextureMemory(workspace_root)
        mem.record_texture(texture, scene_path.stem)
        mem.save()

    # ------------------------------------------------------------------ #
    # Scene Tension Protocol — Heuristic lint + auto-rewrite               #
    # ------------------------------------------------------------------ #
    tension_lint_result = None
    if use_tension_protocol and scene_intent is not None:
        from harness.tension.linter import heuristic_lint as _tension_heuristic_lint
        from harness.tension.linter import llm_lint as _tension_llm_lint
        from harness.tension.prompts import build_tension_rewrite_prompt

        tension_lint_result = _tension_heuristic_lint(draft_text, scene_intent)

        # Optional LLM lint for stronger validation
        if use_llm_lint and not tension_lint_result.passed:
            llm_result = _tension_llm_lint(draft_text, scene_intent, provider)
            # Merge LLM findings into the result
            tension_lint_result.notes.extend(llm_result.notes)
            if llm_result.generic_detail_violations:
                tension_lint_result.generic_detail_violations.extend(
                    llm_result.generic_detail_violations
                )
            tension_lint_result.passed = (
                tension_lint_result.passed and llm_result.passed
            )

        # Auto-rewrite if tension lint fails
        if not tension_lint_result.passed:
            all_violations = (
                tension_lint_result.generic_detail_violations
                + tension_lint_result.notes
            )
            rewrite_system, rewrite_user = build_tension_rewrite_prompt(
                draft_text, scene_intent, all_violations,
            )
            draft_text = provider.generate(
                rewrite_user,
                max_tokens=_cfg.settings.max_tokens,
                system=rewrite_system,
                temperature=0.6,
            )
            # Re-lint after rewrite
            style_violations = lint_style(
                draft_text, banned, scene_location=ledger.location_current,
            )
            continuity_violations = lint_continuity(draft_text, ledger)
            tension_lint_result = _tension_heuristic_lint(draft_text, scene_intent)

    consequence_result = None
    if use_consequence_engine:
        if trajectory_state is None:
            trajectory_state = load_trajectory_state(workspace_root)
        state_before = trajectory_state.model_copy(deep=True)
        outcome_signals = extract_outcomes(draft_text)
        updated_state, changelog = apply_consequences(
            trajectory_state,
            outcome_signals,
            scene_label=scene_path.stem,
        )
        save_trajectory_state(updated_state, workspace_root)
        gate_report = detect_irreversible_change(
            draft_text,
            state_before,
            updated_state,
            outcome_signals,
        )
        consequence_result = {
            "trajectory_state": updated_state,
            "outcome_signals": outcome_signals,
            "changelog": changelog,
            "gate_report": gate_report,
        }

    result = {
        "draft_text": draft_text,
        "style_violations": style_violations,
        "continuity_violations": continuity_violations,
        "texture": texture,
        "setup_source": _setup_source,
        "effective_location": ledger.location_current,
        "effective_who_present": ledger.who_present,
    }
    if consequence_result is not None:
        result["consequence"] = consequence_result
    if scene_intent is not None:
        from dataclasses import asdict
        result["scene_intent"] = asdict(scene_intent)
    if tension_lint_result is not None:
        from dataclasses import asdict as _asdict
        result["tension_lint"] = _asdict(tension_lint_result)

    return result


def _build_tension_repair_prompt(
    draft_text: str,
    scenario,
    ledger,
    rules,
    world_bible: str = "",
) -> tuple[str, str]:
    """Build targeted repair prompt for missing required tension beat manifestation."""
    from harness.prompt_builder import PromptBuilder

    builder = PromptBuilder()
    builder.add_system(
        """You are a prose repair assistant.
Your ONLY job: revise the opening paragraph and one mid-scene paragraph so the required predictive tension appears.

CRITICAL:
- Keep plot, POV, and dialogue intent intact.
- Do not add tidy closure.
- Output full revised prose only."""
    )
    builder.add_continuity_ledger(ledger)
    builder.add_style_rules(rules)
    if world_bible:
        builder.add_world_bible(world_bible)

    req_block = "## REQUIRED TENSION BEATS (must appear):\n\n"
    for beat in scenario.required_beats[:2]:
        req_block += f"- {beat}\n"
    if scenario.prohibited_moves:
        req_block += "\n## PROHIBITED MOVES:\n\n"
        for move in scenario.prohibited_moves:
            req_block += f"- {move}\n"

    builder.sections["VIOLATIONS"] = req_block
    builder.sections["DRAFT_TEXT"] = f"```\n{draft_text}\n```"
    builder.add_task(
        "Revise only the opening and one mid-scene paragraph to manifest at least one required beat. Return full revised prose."
    )
    return builder.build_split()


def _build_texture_repair_prompt(
    draft_text: str,
    texture,
    missing_items: list,
    ledger,
    rules,
    world_bible: str = "",
    behavior_constraints=None,
) -> tuple[str, str]:
    """Build a targeted repair prompt to insert missing texture items."""
    from harness.prompt_builder import PromptBuilder

    builder = PromptBuilder()
    builder.add_system(
        """You are a prose repair assistant.
Your ONLY job: insert the listed physical details into the existing draft.

CRITICAL:
- Do NOT rewrite the plot, dialogue, or character actions.
- Add the missing details as brief physical observations within existing paragraphs,
  or as short standalone sentences inserted into the opening or a mid-scene paragraph.
- Use plain, concrete language. No metaphors, no mood naming.
- Maintain the existing tense and POV.
- Output the complete revised prose only. No commentary."""
    )
    builder.add_continuity_ledger(ledger)
    builder.add_style_rules(rules)
    if world_bible:
        builder.add_world_bible(world_bible)
    if behavior_constraints:
        builder.add_behavior_constraints(behavior_constraints)

    missing_block = "## MISSING TEXTURE ITEMS (insert into prose):\n\n"
    for item in missing_items:
        missing_block += f"- {item}\n"

    builder.sections["VIOLATIONS"] = missing_block
    builder.sections["DRAFT_TEXT"] = f"```\n{draft_text}\n```"

    builder.add_task(
        """Insert the missing texture items into the draft above.

Rules:
- Weave each item into the opening paragraph or a natural pause in the scene.
- Plain statement of physical fact. No symbolism, no mood.
- Keep all existing dialogue and action intact.
- Output the full revised prose. Nothing else."""
    )
    return builder.build_split()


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
