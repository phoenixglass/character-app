"""Targeted Rewrite Engine — surgical, span-level revision.

Instead of regenerating the whole scene, rewrites only flagged spans.

Rules:
  - Prefer deleting over adding.
  - Prefer replacing with control-consistent or voice-consistent alternatives.
  - Keep 80–90% of text stable per iteration to avoid drift.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from harness.critic.models import (
    CriticReport,
    RewriteOp,
    RewritePlan,
    SentenceFlag,
)

if TYPE_CHECKING:
    from harness.models import ContinuityLedger, StyleRules


# How many ops to include per iteration (keeps rewrites focused)
_MAX_OPS_CONSERVATIVE = 5    # stability >= 0.85
_MAX_OPS_MODERATE = 10       # stability >= 0.65
_MAX_OPS_AGGRESSIVE = 20     # stability < 0.65

# Op type priority ordering (lower index = attempt first)
_OP_PRIORITY: dict[str, int] = {
    "delete": 0,
    "de-romanticize": 1,
    "harden-dialogue": 2,
    "replace": 3,
    "de-explain": 4,
    "tighten": 5,
    "swap-detail": 6,
}


def _max_ops_for_stability(stability: float) -> int:
    if stability >= 0.85:
        return _MAX_OPS_CONSERVATIVE
    if stability >= 0.65:
        return _MAX_OPS_MODERATE
    return _MAX_OPS_AGGRESSIVE


def _op_instruction(flag: SentenceFlag) -> str:
    """Generate a concise one-line directive for a flagged span."""
    stype = flag.suggestion_type
    term_hint = f" (contains: '{flag.span[:60].strip()}')" if flag.span else ""

    instructions = {
        "delete": f"Delete this sentence entirely{term_hint}. It adds nothing.",
        "de-romanticize": (
            f"Rewrite{term_hint} without romantic staging. Use observation or "
            f"procedural language instead. No sensation, no swoon."
        ),
        "de-explain": (
            f"Remove the interior explanation{term_hint}. Show the situation; "
            f"do not name the feeling or insight."
        ),
        "harden-dialogue": (
            f"Rewrite this dialogue line{term_hint} in clipped, literal, precise "
            f"voice. No thriller filler. No meta-commentary."
        ),
        "replace": (
            f"Replace{term_hint} with a concrete, specific observation. "
            f"No metaphors, no power-dynamics fanfic language."
        ),
        "tighten": (
            f"Tighten{term_hint}: remove the filler word or adverb. "
            f"Prefer the shorter, plainer phrasing."
        ),
        "swap-detail": (
            f"Swap the generic sensory cliché{term_hint} for one specific, "
            f"non-symbolic physical fact appropriate to this location."
        ),
    }
    return instructions.get(stype, f"Revise{term_hint}. Reason: {flag.reason}")


def build_rewrite_plan(
    report: CriticReport,
    text: str,
    stability: float = 0.85,
) -> RewritePlan:
    """Build a targeted RewritePlan from a CriticReport.

    Selects the highest-priority flagged sentences and generates
    surgical instructions, capped to keep the text stable.

    Parameters
    ----------
    report:
        CriticReport from run_critic().
    text:
        The scene text being revised.
    stability:
        0.5=aggressive (rewrite many sentences), 0.9=conservative (few).
    """
    # Sort flags: hard-block first, then by suggestion_type priority
    sorted_flags = sorted(
        report.sentences_to_fix,
        key=lambda f: (
            0 if f.severity == "block" else 1,
            _OP_PRIORITY.get(f.suggestion_type, 99),
        ),
    )

    max_ops = _max_ops_for_stability(stability)

    # De-duplicate: skip flags whose span is already covered by a previous op
    seen_spans: set[str] = set()
    ops: list[RewriteOp] = []

    for flag in sorted_flags:
        if len(ops) >= max_ops:
            break
        span_key = flag.span[:80].strip().lower()
        if span_key in seen_spans or not span_key:
            continue
        seen_spans.add(span_key)

        constraints = ["preserve all plot facts, beats, and character actions"]
        if report.required_beats_found:
            constraints.append(
                f"must keep: {', '.join(report.required_beats_found[:2])}"
            )

        ops.append(RewriteOp(
            type=flag.suggestion_type,
            target_span=flag.span,
            instruction=_op_instruction(flag),
            constraints=constraints,
        ))

    # Add ops for missing required beats if any
    for beat in report.missing_required_beats[:2]:
        ops.append(RewriteOp(
            type="replace",
            target_span="[anywhere appropriate]",
            instruction=(
                f"Insert a brief, specific manifestation of this required beat: "
                f"'{beat}'. Do not explain it; dramatise it."
            ),
            constraints=["do not displace existing beats"],
        ))

    return RewritePlan(operations=ops, stability_target=stability)


def _build_rewrite_prompt(
    text: str,
    plan: RewritePlan,
    ledger: "ContinuityLedger | None" = None,
    rules: "StyleRules | None" = None,
    world_bible: str = "",
) -> tuple[str, str]:
    """Build the LLM prompt pair for a targeted rewrite pass."""
    from harness.prompt_builder import PromptBuilder

    stability_pct = int(plan.stability_target * 100)

    builder = PromptBuilder()
    builder.add_system(
        f"""You are a prose surgeon. Your task: apply a precise list of edits to the scene draft below.

CRITICAL RULES:
- Keep {stability_pct}–{min(stability_pct + 10, 99)}% of the text EXACTLY as written.
- Only touch the flagged sentences. Leave everything else unchanged.
- Do NOT rewrite whole paragraphs unless a flagged sentence forces it.
- Do NOT add new scenes, beats, or characters.
- Do NOT add romantic staging, melodrama, or genre filler.
- Prefer deleting over adding.
- Output the full revised prose. No commentary, no headers, no annotations."""
    )

    if ledger:
        builder.add_continuity_ledger(ledger)
    if rules:
        builder.add_style_rules(rules)
    if world_bible:
        builder.add_world_bible(world_bible)

    # Build the operations block
    ops_block = "## SURGICAL REWRITE INSTRUCTIONS\n\n"
    ops_block += f"Apply ALL of the following edits. Keep everything else unchanged.\n\n"

    for i, op in enumerate(plan.operations, 1):
        ops_block += f"**Edit {i}** [{op.type.upper()}]\n"
        if op.target_span and op.target_span != "[anywhere appropriate]":
            ops_block += f"Target: `{op.target_span[:120]}`\n"
        else:
            ops_block += f"Target: {op.target_span}\n"
        ops_block += f"Instruction: {op.instruction}\n"
        if op.constraints:
            ops_block += f"Preserve: {'; '.join(op.constraints)}\n"
        ops_block += "\n"

    builder.sections["REWRITE_INSTRUCTIONS"] = ops_block
    builder.sections["DRAFT_TO_REVISE"] = f"```\n{text}\n```"
    builder.add_task(
        "Apply the surgical edits above. Output ONLY the revised prose. "
        "No preamble, no explanation, no markdown annotations."
    )

    return builder.build_split()


def apply_rewrites(
    text: str,
    plan: RewritePlan,
    provider,
    max_tokens: int = 4000,
    ledger: "ContinuityLedger | None" = None,
    rules: "StyleRules | None" = None,
    world_bible: str = "",
) -> str:
    """Apply a RewritePlan to scene text using the LLM.

    Parameters
    ----------
    text:
        The current scene draft.
    plan:
        RewritePlan from build_rewrite_plan().
    provider:
        LLM provider (Anthropic or OpenAI).
    max_tokens:
        Max tokens for the revision call.
    ledger, rules, world_bible:
        Context for the prompt.

    Returns
    -------
    str
        The revised scene text.
    """
    if not plan.operations:
        return text

    system_msg, user_msg = _build_rewrite_prompt(
        text, plan, ledger=ledger, rules=rules, world_bible=world_bible,
    )

    revised = provider.generate(
        user_msg,
        max_tokens=max_tokens,
        system=system_msg,
        temperature=0.55,  # lower temp for surgical edits
    )

    return revised.strip()
