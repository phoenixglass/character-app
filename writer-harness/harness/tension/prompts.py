"""Scene Tension Protocol — Writer prompt blocks and rewrite prompt builder.

These are injected into the existing PromptBuilder system so the writer LLM
call (Call #2) obeys the planner's structured plan.
"""
from __future__ import annotations

import json
from dataclasses import asdict

from harness.models import SceneIntent


def _intent_to_json(intent: SceneIntent) -> str:
    """Serialize a ``SceneIntent`` to compact JSON for prompt injection."""
    data = asdict(intent)
    return json.dumps(data, indent=2, ensure_ascii=False)


def build_tension_writer_block(intent: SceneIntent) -> str:
    """Build the NON-NEGOTIABLE RULES block injected into the writer prompt.

    Returns a markdown-formatted block that goes into the system message.
    """
    planner_json = _intent_to_json(intent)

    banned_list = ", ".join(
        f'"{item}"' for item in intent.location_ecology.banned_generic_items
    )

    lines = [
        "\nSCENE TENSION PROTOCOL (NON-NEGOTIABLE):",
        "",
        "Scene Planner JSON (authoritative, must obey):",
        f"```json\n{planner_json}\n```",
        "",
        "RULES:",
        "- Every scene is driven by immediate wants (5 minutes), obstacles, and exposure risk.",
        f"- ENVIRONMENT RULE: include only location-specific sensory/physics details. BANNED generic items: {banned_list}. Do not include any of these unless explicitly justified in one sentence.",
        "- STILLNESS RULE: if characters pause, the pause must be 'doing work' (listening, withholding, anticipating, timing, surveillance).",
        "- DIALOGUE RULE: every line must probe, conceal, test, shift power, or modulate tension. No NPC small talk.",
        f"- POWER SHIFT REQUIREMENT: by the end, implement this planned_delta clearly: {intent.planned_delta}",
        f"- INTERRUPTION VECTOR: thread the possibility of interruption into behavior and environment cues: {intent.interruption_vector}",
        "- Emotion must be shown via tactical behavior; avoid direct declarations.",
    ]

    if intent.tension_beats:
        lines.append("")
        lines.append("TENSION BEATS (hit at least 2):")
        for i, beat in enumerate(intent.tension_beats, 1):
            lines.append(f"  {i}. {beat}")

    if intent.dialogue_subtext_rules:
        lines.append("")
        lines.append("DIALOGUE SUBTEXT RULES:")
        for rule in intent.dialogue_subtext_rules:
            lines.append(f"  - {rule}")

    return "\n".join(lines) + "\n"


def build_tension_rewrite_prompt(
    draft_text: str,
    intent: SceneIntent,
    violations: list[str],
) -> tuple[str, str]:
    """Build a rewrite prompt (LLM Call #2b) for tension protocol failures.

    Parameters
    ----------
    draft_text:
        The scene text that failed lint.
    intent:
        The planner output (``SceneIntent``).
    violations:
        List of human-readable violation descriptions from the linter.

    Returns
    -------
    ``(system_message, user_message)``
    """
    planner_json = _intent_to_json(intent)

    system = (
        "You revise scenes to satisfy hard constraints. "
        "Preserve continuity and style. "
        "Implement the planned_delta and remove banned filler. "
        "Output the full revised prose only. No commentary."
    )

    violation_block = "\n".join(f"- {v}" for v in violations)

    user = f"""\
Here is the scene that failed tension protocol lint:

```
{draft_text}
```

VIOLATIONS:
{violation_block}

Scene Planner JSON (authoritative — must obey):
```json
{planner_json}
```

REQUIRED FIXES:
1. Remove or replace any banned generic items.
2. Ensure planned_delta is clearly implemented by the end: {intent.planned_delta}
3. Ensure dialogue probes/conceals/tests — no neutral small talk.
4. Thread the interruption vector into behavior/environment: {intent.interruption_vector}
5. If characters are still, stillness must do work (listening, withholding, anticipating).

Rewrite the full scene. Preserve plot continuity and character voice. Output prose only."""

    return system, user
