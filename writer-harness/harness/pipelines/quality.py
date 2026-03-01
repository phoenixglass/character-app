from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from harness.consequence import compile_behavior_constraints, load_trajectory_state
from harness.lint.rules import load_banned_phrases
from harness.lint.style import lint_style
from harness.pipelines.draft import (
    draft_scene,
    extract_seed_text,
    load_continuity_ledger,
    _apply_scene_setup_overrides,
    _load_scene_setup,
)
from harness.pipelines.revise import revise_draft
from harness.quality.models import JudgeReport, PlanSchema, RequiredMisread, VoiceHit
from harness.scene_texture import infer_site_type


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    parsed = yaml.safe_load(path.read_text(encoding="utf-8", errors="replace"))
    return parsed if isinstance(parsed, dict) else {}


def _keywords(text: str) -> set[str]:
    return {token.strip(".,:;!?()[]{}\"'").lower() for token in text.split() if len(token) > 3}


def _retrieve_voice_hits(query: str, quality_root: Path, limit: int = 3) -> list[VoiceHit]:
    payload = _read_yaml(quality_root / "voice_bank.yaml")
    items = payload.get("voice_bank", []) if isinstance(payload.get("voice_bank"), list) else []
    q = _keywords(query)
    scored: list[tuple[int, dict[str, Any]]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        tags = [str(t) for t in item.get("tags", []) if t]
        text = str(item.get("text", ""))
        score = len(q.intersection(_keywords(" ".join(tags) + " " + text + " " + str(item.get("title", "")))) )
        scored.append((score, item))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    hits: list[VoiceHit] = []
    for _, item in scored[:limit]:
        excerpt = str(item.get("text", "")).strip()[:240]
        hits.append(
            VoiceHit(
                id=str(item.get("id", "voice_unknown")),
                title=str(item.get("title", "Untitled voice reference")),
                tags=[str(tag) for tag in item.get("tags", []) if tag],
                excerpt=excerpt,
            )
        )
    return hits


def _retrieve_canon_hits(query: str, workspace_root: Path, limit: int = 4) -> list[dict[str, str]]:
    lore_dir = workspace_root / "lore"
    if not lore_dir.exists():
        return []
    q = _keywords(query)
    scored: list[tuple[int, Path, str]] = []
    for file in lore_dir.rglob("*.txt"):
        text = file.read_text(encoding="utf-8", errors="replace")
        if not text.strip():
            continue
        score = len(q.intersection(_keywords(text)))
        if score > 0:
            scored.append((score, file, text))
    scored.sort(key=lambda row: row[0], reverse=True)
    results: list[dict[str, str]] = []
    for _, file, text in scored[:limit]:
        results.append(
            {
                "id": file.stem,
                "title": file.stem.replace("_", " "),
                "tags": "canon",
                "excerpt": text.strip()[:240],
            }
        )
    return results


def _resolve_required_misread(trajectory_state: Any) -> RequiredMisread | None:
    raw = getattr(trajectory_state, "required_misread_next_scene", None)
    if raw is None:
        return None
    return RequiredMisread(
        actor=getattr(raw, "owner", "phoenix"),
        bias=getattr(raw, "bias", "threat_overread"),
        instruction=getattr(raw, "constraint", "Insert one subtle required misread beat."),
        scope="beat",
        intensity=float(getattr(raw, "intensity", 0.5)),
        source_cf_id=getattr(getattr(raw, "source_cf_id", None), "source_cf_id", None),
    )


def _build_plan(seed_text: str, constraints: list[str], trajectory_state: Any) -> PlanSchema:
    beats = [line.strip() for line in seed_text.splitlines() if line.strip()][:3]
    beats.extend(constraints[:2])
    if not beats:
        beats = ["Open on concrete movement before dialogue.", "Escalate pressure through a procedural action."]
    unsaid = {
        "phoenix": [item.item for item in getattr(trajectory_state, "unsaid_track", [])[:2]],
        "him": ["Maintain operational intent through action."],
    }
    return PlanSchema(
        beats=beats,
        unsaid_track=unsaid,
        aborted_actions=[],
        point_of_no_return=getattr(getattr(trajectory_state, "phase", None), "current_phase", None),
        irreversibility=None,
    )


def _judge_text(
    text: str,
    plan: PlanSchema,
    required_misread: RequiredMisread | None,
    workspace_root: Path,
    ledger_location: str,
) -> JudgeReport:
    rubric = _read_yaml(workspace_root / "quality" / "judge_rubric.yaml")
    minimum_composite = float(rubric.get("minimum_composite", 7.5))
    banned = load_banned_phrases(workspace_root / "banned_phrases.yaml")
    style_violations = lint_style(text, banned, scene_location=ledger_location)
    warning_rules = _read_yaml(workspace_root / "quality" / "voice_warnings.yaml")
    warnings = warning_rules.get("voice_warnings", []) if isinstance(warning_rules.get("voice_warnings"), list) else []

    lowered = text.lower()
    violations: list[dict[str, Any]] = []
    for item in warnings:
        pattern = str(item.get("pattern", "")).strip()
        if pattern and pattern.lower() in lowered:
            violations.append({"type": "voice_warning", "pattern": pattern, "fix": item.get("fix", "")})

    violations.extend({"type": "lint", "message": v.message, "severity": v.severity} for v in style_violations)

    plan_hits = sum(1 for beat in plan.beats if any(word in lowered for word in _keywords(beat)))
    plan_ratio = (plan_hits / len(plan.beats)) if plan.beats else 1.0

    misread_ok = True
    if required_misread is not None:
        key_terms = _keywords(required_misread.instruction)
        matched = sum(1 for token in key_terms if token in lowered)
        misread_ok = matched >= 1
        if not misread_ok:
            violations.append(
                {
                    "type": "required_misread",
                    "message": "Required misread not detected.",
                }
            )

    scores = {
        "voice_match": max(0.0, 8.0 - len(violations) * 0.5),
        "character_integrity": 8.0,
        "environment_plausibility": 8.0 if ledger_location.lower() in lowered else 7.0,
        "plan_adherence": round(plan_ratio * 10, 2),
        "cheese": max(0.0, 10 - len([v for v in violations if v.get("type") == "voice_warning"])),
    }
    weights = rubric.get("weights", {}) if isinstance(rubric.get("weights"), dict) else {}
    composite = (
        scores["voice_match"] * float(weights.get("voice_match", 0.4))
        + scores["character_integrity"] * float(weights.get("character_integrity", 0.3))
        + scores["environment_plausibility"] * float(weights.get("environment_plausibility", 0.2))
        + scores["plan_adherence"] * float(weights.get("plan_adherence", 0.1))
    )

    rewrite_targets = [
        {
            "start": 0,
            "end": min(220, len(text)),
            "reason": v.get("message") or v.get("pattern", "issue"),
            "suggestion": v.get("fix", "Tighten wording and preserve voice."),
        }
        for v in violations
    ]

    if required_misread is not None and not misread_ok:
        rewrite_targets.append(
            {
                "start": max(0, len(text) // 4),
                "end": max(0, len(text) // 4) + 200,
                "reason": "Missing required misread beat",
                "suggestion": required_misread.instruction,
            }
        )

    blocked = bool(violations) or composite < minimum_composite
    if blocked and not rewrite_targets:
        rewrite_targets.append({"start": 0, "end": min(240, len(text)), "reason": "Low composite", "suggestion": "Micro-edit for voice fidelity."})

    return JudgeReport(
        scores=scores,
        composite=round(composite, 2),
        violations=violations,
        rewrite_targets=rewrite_targets,
        plan_adherence={"ratio": plan_ratio, "matched": plan_hits, "total": len(plan.beats)},
        required_misread_respected=misread_ok,
    )


def _rewrite_text(text: str, judge: JudgeReport, required_misread: RequiredMisread | None, workspace_root: Path) -> str:
    rewritten = text
    warnings = _read_yaml(workspace_root / "quality" / "voice_warnings.yaml")
    for item in warnings.get("voice_warnings", []) if isinstance(warnings.get("voice_warnings"), list) else []:
        pattern = str(item.get("pattern", "")).strip()
        if pattern:
            rewritten = rewritten.replace(pattern, "they went still")

    if required_misread is not None and not judge.required_misread_respected:
        rewritten += f"\n\n{required_misread.actor.title()} reads a routine motion as pressure and adjusts without comment."

    return rewritten


def produce_gold(
    scene_path: Path,
    workspace_root: Path,
    *,
    mode: str = "STANDARD",
    setup_override: dict[str, Any] | None = None,
    use_tension_protocol: bool = True,
    use_llm_lint: bool = False,
) -> dict:
    """
    Orchestrates:
      - load setup/context/trajectory
      - retrieve voice + canon
      - plan
      - draft
      - judge
      - rewrite (optional single pass)
    Returns dict with keys: text, plan, judge, rewrite, bundle

    Parameters
    ----------
    setup_override:
        Optional runtime scene setup (location_current, time_of_day, who_present,
        scene_goal, tone, constraints) supplied by the UI.  Takes precedence over
        both ``state.yaml`` and the per-scene ``.setup.yaml`` file for both
        planning/judging AND draft generation.
    """
    scene_seed = extract_seed_text(scene_path.read_text(encoding="utf-8", errors="replace"))

    # Apply effective setup: file-based then runtime override.
    ledger = load_continuity_ledger(workspace_root / "state.yaml")
    file_setup = _load_scene_setup(scene_path)
    effective_setup: dict[str, Any] = {**file_setup, **(setup_override or {})}
    if effective_setup:
        ledger = _apply_scene_setup_overrides(ledger, effective_setup)

    setup_source = (
        "runtime_override" if setup_override else
        "per-scene setup file" if file_setup else
        "state.yaml"
    )

    trajectory = load_trajectory_state(workspace_root)
    behavior = compile_behavior_constraints(
        trajectory,
        scene_context={
            "scene_id": scene_path.stem,
            "location_current": ledger.location_current,
            "seed_text": scene_seed,
        },
    )
    required_misread = _resolve_required_misread(trajectory)

    texture_profiles = _read_yaml(workspace_root / "quality" / "texture_profiles.yaml")
    site_type = infer_site_type(ledger.location_current)
    texture_profile = (texture_profiles.get("profiles", {}) or {}).get(site_type, {})

    query = " ".join([scene_seed, ledger.location_current, " ".join(ledger.who_present)])
    voice_hits = _retrieve_voice_hits(query, workspace_root / "quality")
    canon_hits = _retrieve_canon_hits(query, workspace_root)

    plan = _build_plan(scene_seed, behavior.required_beats, trajectory)
    draft_result = draft_scene(
        scene_path,
        workspace_root=workspace_root,
        setup_override=effective_setup or None,
        use_tension_protocol=use_tension_protocol,
        use_llm_lint=use_llm_lint,
    )
    draft_text = str(draft_result.get("draft_text") or "")

    judge = _judge_text(draft_text, plan, required_misread, workspace_root, ledger.location_current)

    should_rewrite = mode.upper() == "HARDCORE" or bool(judge.rewrite_targets)
    rewrite_payload: dict[str, Any] = {}
    final_text = draft_text
    final_judge = judge

    if should_rewrite:
        candidate = _rewrite_text(draft_text, judge, required_misread, workspace_root)
        if candidate == draft_text:
            revised = revise_draft(draft_text, workspace_root=workspace_root)
            candidate = str(revised.get("revised_text") or draft_text)
        rewrite_payload = {
            "before": draft_text,
            "after": candidate,
            "targets": judge.rewrite_targets,
        }
        final_text = candidate
        final_judge = _judge_text(final_text, plan, required_misread, workspace_root, ledger.location_current)

    bundle = {
        "mode": mode.upper(),
        "scene_id": scene_path.stem,
        "scene_seed": scene_seed,
        "ledger": ledger.model_dump(),
        "behavior_constraints": behavior.model_dump(),
        "required_misread": required_misread.model_dump() if required_misread else None,
        "voice_hits": [hit.model_dump() for hit in voice_hits],
        "canon_hits": canon_hits,
        "texture_profile": texture_profile,
        "setup_source": setup_source,
        "scene_intent": draft_result.get("scene_intent"),
        "tension_lint": draft_result.get("tension_lint"),
    }

    return {
        "text": final_text,
        "plan": plan.model_dump(),
        "judge": final_judge.model_dump(),
        "rewrite": rewrite_payload,
        "bundle": bundle,
    }
