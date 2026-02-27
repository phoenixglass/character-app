"""Writing Simulator Mode — Generator + Editor Loop.

Adds an internal editorial loop on top of draft_scene():
  1. Draft v0
  2. Score v0 with Critic Suite
  3. If pass → finalize
  4. If fail → run targeted rewrites (not full regen)
  5. Repeat up to N iterations (default 3)
  6. Return: final text + critic reports + changelog

Key principle: a writing simulator must be allowed to say "This draft is
unacceptable." Then revise.  That's the difference between a generator
and a writer.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import harness.config as _cfg
from harness.models import TexturePolicy
from harness.critic.models import (
    IterationRecord,
    SimulatorConfig,
    SimulatorResult,
)
from harness.critic.suite import run_critic
from harness.critic.rewrite import build_rewrite_plan, apply_rewrites
from harness.lint.rules import load_style_rules, load_banned_phrases, load_world_bible
from harness.lint.style import lint_style
from harness.lint.continuity import lint_continuity
from harness.pipelines.draft import draft_scene, load_continuity_ledger
from harness.providers import get_provider

logger = logging.getLogger(__name__)


def simulate_scene(
    scene_path: Path,
    workspace_root: Path = _cfg.settings.workspace_root,
    simulator_config: SimulatorConfig | None = None,
    lore_k: int = 8,
    use_lore: bool = True,
    use_consequence_engine: bool = True,
    texture_policy: TexturePolicy | None = None,
) -> dict[str, Any]:
    """Generate a scene draft with an internal editorial loop.

    Wraps draft_scene() with an N-iteration Critic Suite + Targeted Rewrite
    loop.  Consequences are applied to v0 (the original draft) and remain
    unchanged across rewrite iterations — the prose is refined, not the
    narrative state.

    Parameters
    ----------
    scene_path:
        Path to the ``.md`` scene seed file.
    workspace_root:
        Workspace directory.
    simulator_config:
        Controls the editorial loop (iterations, stability).  If None or
        disabled, falls back to single-pass draft_scene().
    lore_k:
        Number of lore snippets to retrieve.
    use_lore:
        Whether to run lore retrieval.
    use_consequence_engine:
        Whether to apply the consequence engine.
    texture_policy:
        Controls the Imagination Layer.

    Returns
    -------
    dict
        Same keys as draft_scene(), plus ``"simulator"`` → SimulatorResult.
    """
    if simulator_config is None:
        simulator_config = SimulatorConfig()

    # Fast path: simulator disabled → single-pass generation
    if not simulator_config.enabled:
        result = draft_scene(
            scene_path,
            workspace_root,
            lore_k=lore_k,
            use_lore=use_lore,
            use_consequence_engine=use_consequence_engine,
            texture_policy=texture_policy,
        )
        result["simulator"] = None
        return result

    # ------------------------------------------------------------------ #
    # Phase 1: Generate v0 via standard draft_scene()                     #
    # (Consequences are applied here and saved to disk)                   #
    # ------------------------------------------------------------------ #
    logger.info("[simulator] Generating v0 via draft_scene()…")
    v0_result = draft_scene(
        scene_path,
        workspace_root,
        lore_k=lore_k,
        use_lore=use_lore,
        use_consequence_engine=use_consequence_engine,
        texture_policy=texture_policy,
    )
    draft_text = v0_result["draft_text"]

    # Load context for rewrite prompts
    state_path = workspace_root / "state.yaml"
    ledger = load_continuity_ledger(state_path)

    rules_path = workspace_root / "style_rules.yaml"
    rules = load_style_rules(rules_path)

    banned_path = workspace_root / "banned_phrases.yaml"
    banned = load_banned_phrases(banned_path)

    world_bible = load_world_bible(workspace_root)

    # Behaviour constraints (for critic beat-compliance check)
    behavior_constraints = None
    gate_report = None
    if v0_result.get("consequence"):
        gate_report = v0_result["consequence"].get("gate_report")
        # Re-derive constraints (trajectory was already updated; this is for
        # the critic's beat-compliance check of the *current* text, not future)
        try:
            from harness.consequence import (
                load_trajectory_state,
                compile_behavior_constraints,
            )
            traj = load_trajectory_state(workspace_root)
            behavior_constraints = compile_behavior_constraints(traj)
        except Exception:
            pass

    # LLM provider for rewrite calls
    _cfg.settings.validate_provider()
    provider = get_provider(
        _cfg.settings.provider,
        _cfg.settings.anthropic_api_key or _cfg.settings.openai_api_key,
        _cfg.settings.model_name,
    )

    # ------------------------------------------------------------------ #
    # Phase 2: Critic Suite + Targeted Rewrite Loop                       #
    # ------------------------------------------------------------------ #
    versions: list[IterationRecord] = []
    current_text = draft_text
    passed_on_iteration = -1
    max_iters = max(1, simulator_config.max_iterations)

    for iteration in range(max_iters):
        logger.info(f"[simulator] Critic pass iteration {iteration}…")

        critic_report = run_critic(
            current_text,
            iteration=iteration,
            behavior_constraints=behavior_constraints,
            gate_report=gate_report,
            ledger=ledger,
            banned=banned,
        )

        if critic_report.passed:
            versions.append(IterationRecord(
                version=iteration,
                text=current_text,
                critic_report=critic_report,
                rewrite_plan=None,
            ))
            passed_on_iteration = iteration
            logger.info(f"[simulator] Passed on iteration {iteration}.")
            break

        # Build rewrite plan
        rewrite_plan = build_rewrite_plan(
            critic_report, current_text,
            stability=simulator_config.stability,
        )

        versions.append(IterationRecord(
            version=iteration,
            text=current_text,
            critic_report=critic_report,
            rewrite_plan=rewrite_plan,
        ))

        if not rewrite_plan.operations:
            logger.info("[simulator] No rewrite ops generated; halting loop.")
            break

        # Apply targeted rewrites
        logger.info(
            f"[simulator] Applying {len(rewrite_plan.operations)} rewrite ops…"
        )
        try:
            revised_text = apply_rewrites(
                current_text,
                rewrite_plan,
                provider=provider,
                max_tokens=_cfg.settings.max_tokens,
                ledger=ledger,
                rules=rules,
                world_bible=world_bible,
            )
            current_text = revised_text
        except Exception as e:
            logger.warning(f"[simulator] Rewrite failed: {e}; keeping current text.")
            break

    else:
        # Loop exhausted without passing — record final state
        logger.info("[simulator] Max iterations reached without passing.")
        final_report = run_critic(
            current_text,
            iteration=max_iters,
            behavior_constraints=behavior_constraints,
            gate_report=gate_report,
            ledger=ledger,
            banned=banned,
        )
        versions.append(IterationRecord(
            version=max_iters,
            text=current_text,
            critic_report=final_report,
            rewrite_plan=None,
        ))

    # ------------------------------------------------------------------ #
    # Phase 3: Re-lint the final text                                      #
    # ------------------------------------------------------------------ #
    final_text = current_text
    style_violations = lint_style(
        final_text, banned, scene_location=ledger.location_current
    )
    continuity_violations = lint_continuity(final_text, ledger)

    # ------------------------------------------------------------------ #
    # Phase 4: Persist versions to disk                                    #
    # ------------------------------------------------------------------ #
    _persist_simulator_versions(
        versions, scene_path, workspace_root
    )

    # ------------------------------------------------------------------ #
    # Phase 5: Assemble result                                             #
    # ------------------------------------------------------------------ #
    sim_result = SimulatorResult(
        final_text=final_text,
        versions=versions,
        passed_on_iteration=passed_on_iteration,
        total_iterations=len(versions),
    )

    result = dict(v0_result)
    result["draft_text"] = final_text
    result["style_violations"] = style_violations
    result["continuity_violations"] = continuity_violations
    result["simulator"] = sim_result

    return result


def _persist_simulator_versions(
    versions: list[IterationRecord],
    scene_path: Path,
    workspace_root: Path,
) -> None:
    """Save each simulator version and critic report to the outputs directory."""
    output_dir = workspace_root / "outputs"
    output_dir.mkdir(exist_ok=True)
    stem = scene_path.stem

    for record in versions:
        suffix = f"_v{record.version}"
        text_path = output_dir / f"{stem}{suffix}.md"
        try:
            text_path.write_text(record.text, encoding="utf-8")
        except Exception as e:
            logger.warning(f"[simulator] Could not persist {text_path}: {e}")

        # Persist critic report as a compact YAML sidecar
        report_path = output_dir / f"{stem}{suffix}_critic.yaml"
        try:
            import yaml
            cr = record.critic_report
            report_dict = {
                "iteration": cr.iteration,
                "passed": cr.passed,
                "fail_reasons": cr.fail_reasons,
                "scores": {
                    "voice_score": cr.voice_score,
                    "anti_cheese_score": cr.anti_cheese_score,
                    "character_plausibility": cr.character_plausibility,
                    "environmental_plausibility": cr.environmental_plausibility,
                    "subtext_density": cr.subtext_density,
                    "exposition_leak": cr.exposition_leak,
                    "constraint_compliance": cr.constraint_compliance,
                },
                "genre_leakage": {
                    "romance": cr.genre_leakage.romance,
                    "thriller": cr.genre_leakage.thriller,
                    "mfa_workshop": cr.genre_leakage.mfa_workshop,
                },
                "hard_gates": {
                    "irreversibility": cr.irreversibility,
                    "required_beats_found": cr.required_beats_found,
                    "missing_required_beats": cr.missing_required_beats,
                    "prohibited_moves_found": cr.prohibited_moves_found,
                },
                "sentences_to_fix": [
                    {
                        "span": sf.span[:100],
                        "reason": sf.reason,
                        "suggestion_type": sf.suggestion_type,
                        "severity": sf.severity,
                    }
                    for sf in cr.sentences_to_fix[:20]
                ],
            }
            report_path.write_text(
                yaml.dump(report_dict, default_flow_style=False, allow_unicode=True),
                encoding="utf-8",
            )
        except Exception as e:
            logger.warning(f"[simulator] Could not persist critic report {report_path}: {e}")
