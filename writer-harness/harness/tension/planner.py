"""Scene Tension Protocol — Planner (LLM Call #1).

Generates a structured scene plan with wants, obstacles, exposure risk,
interruption vectors, and a planned delta. Output is strict JSON.
"""
from __future__ import annotations

import json
import re
from typing import Any

from harness.models import ContinuityLedger, LocationEcology, SceneIntent


# ---------------------------------------------------------------------------
# Prompt templates
# ---------------------------------------------------------------------------

PLANNER_SYSTEM = (
    "You are a scene planner for tense, subtext-heavy fiction. "
    "You output only valid JSON. No prose. No markdown fences. No commentary."
)

PLANNER_USER_TEMPLATE = """\
Inputs:
- location: {location}
- setting_ecology_hint: {ecology_hint}
- characters_present: {characters}
- scene_goal: {scene_goal}
- constraints: {constraints}
- continuity_notes: {continuity_notes}

Task:
Return JSON with keys:
{{
  "wants_5min": {{ "<char>": "...", ... }},
  "obstacles": {{ "<char>": "...", ... }},
  "exposure_risk": "...",
  "interruption_vector": "...",
  "power_axis": "...",
  "planned_delta": "...",
  "location_ecology": {{
    "allowed_sensory_cues": ["..."],
    "banned_generic_items": ["desk","pen","keyboard","office phone","paper cup","waiting room"],
    "must_include_physics": ["..."]
  }},
  "tension_beats": [
    "beat 1 ...",
    "beat 2 ...",
    "beat 3 ..."
  ],
  "dialogue_subtext_rules": [
    "Dialogue probes/conceals/tests; no neutral small talk",
    "Emotion shown via tactical behavior"
  ]
}}

Important:
- "planned_delta" must be a concrete change by end of scene (knowledge, risk level, proximity, control).
- "banned_generic_items" must include common filler unless explicitly justified by location.
- "tension_beats" must be 2-4 concrete beats that advance the scene.
- Return only the JSON object. Nothing else."""


def build_planner_prompt(
    ledger: ContinuityLedger,
    *,
    ecology_hint: str = "",
    constraints: str = "",
    continuity_notes: str = "",
) -> tuple[str, str]:
    """Return ``(system, user)`` messages for the planner LLM call."""
    characters = ", ".join(ledger.who_present) if ledger.who_present else "unspecified"
    user_msg = PLANNER_USER_TEMPLATE.format(
        location=ledger.location_current,
        ecology_hint=ecology_hint or ledger.location_current,
        characters=characters,
        scene_goal=ledger.scene_goal or "unspecified",
        constraints=constraints or "none",
        continuity_notes=continuity_notes or "none",
    )
    return PLANNER_SYSTEM, user_msg


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def _extract_json(raw: str) -> dict[str, Any]:
    """Best-effort extraction of JSON from a potentially messy LLM response."""
    # Try direct parse first
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass

    # Try stripping markdown fences
    cleaned = re.sub(r"^```(?:json)?\s*", "", raw.strip(), flags=re.MULTILINE)
    cleaned = re.sub(r"\s*```$", "", cleaned.strip(), flags=re.MULTILINE)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Try extracting the first {...} block
    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    return {}


def parse_planner_output(raw: str) -> SceneIntent:
    """Parse LLM planner output into a ``SceneIntent``."""
    data = _extract_json(raw)
    if not data:
        return SceneIntent()

    ecology_data = data.get("location_ecology", {})
    if not isinstance(ecology_data, dict):
        ecology_data = {}

    ecology = LocationEcology(
        allowed_sensory_cues=ecology_data.get("allowed_sensory_cues", []),
        banned_generic_items=ecology_data.get("banned_generic_items", LocationEcology().banned_generic_items),
        must_include_physics=ecology_data.get("must_include_physics", []),
    )

    return SceneIntent(
        wants_5min=data.get("wants_5min", {}),
        obstacles=data.get("obstacles", {}),
        exposure_risk=str(data.get("exposure_risk", "")),
        interruption_vector=str(data.get("interruption_vector", "")),
        power_axis=str(data.get("power_axis", "")),
        planned_delta=str(data.get("planned_delta", "")),
        location_ecology=ecology,
        tension_beats=data.get("tension_beats", []),
        dialogue_subtext_rules=data.get("dialogue_subtext_rules", SceneIntent().dialogue_subtext_rules),
    )


# ---------------------------------------------------------------------------
# High-level entry point
# ---------------------------------------------------------------------------

def plan_scene(
    ledger: ContinuityLedger,
    provider,
    *,
    max_tokens: int = 1200,
    ecology_hint: str = "",
    constraints: str = "",
    continuity_notes: str = "",
) -> SceneIntent:
    """Run the planner LLM call and return a ``SceneIntent``.

    Parameters
    ----------
    ledger:
        Current continuity state.
    provider:
        An ``LLMProvider`` instance (Anthropic or OpenAI).
    max_tokens:
        Token budget for the planner response.
    ecology_hint:
        Optional description of the location ecology (what sensory details
        belong there). Falls back to ``ledger.location_current``.
    constraints:
        Free-text scene constraints from the user/setup.
    continuity_notes:
        Recent continuity facts to anchor the plan.
    """
    system_msg, user_msg = build_planner_prompt(
        ledger,
        ecology_hint=ecology_hint,
        constraints=constraints,
        continuity_notes=continuity_notes,
    )
    raw = provider.generate(
        user_msg,
        max_tokens=max_tokens,
        system=system_msg,
        temperature=0.5,
    )
    return parse_planner_output(raw)
