"""Scene Tension Protocol — Linting / Validation (post-processing).

Two modes:
A) Heuristic lint (fast) — regex/counting checks
B) Optional LLM lint (strong) — asks a cheap model to evaluate
"""
from __future__ import annotations

import json
import re
from typing import Any

from harness.models import SceneIntent, SceneQualityChecks


# ---------------------------------------------------------------------------
# A) Heuristic lint
# ---------------------------------------------------------------------------

# Delta marker patterns — at least one should appear near the end of the scene
_DELTA_MARKERS = re.compile(
    r"(?:realized|decided|understood|revealed|discovered|opened|closed|crossed|"
    r"turned|left|entered|pulled|pushed|handed|refused|agreed|nodded|"
    r"stepped|changed|shifted|locked|unlocked|dialed|texted|"
    r"she knew|he knew|she saw|he saw|it was clear|"
    r"for the first time|something had changed|that was new|"
    r"the door|threshold|boundary)",
    re.IGNORECASE,
)

# Dialogue probing/conditionality tokens — cheap proxy for subtext.
# "?" is matched literally; all others use word-boundary regex.
_DIALOGUE_VECTOR_LITERAL = {"?"}
_DIALOGUE_VECTOR_WORDS = [
    re.compile(r"\b" + w + r"\b", re.IGNORECASE)
    for w in [
        "don't", "if", "unless", "then", "why", "how",
        "you", "we", "because", "but", "yet", "still",
        "never", "always", "really", "think", "know", "want",
    ]
]


def _extract_dialogue_lines(text: str) -> list[str]:
    """Extract lines that contain dialogue (have matching quotes)."""
    lines = []
    for line in text.split("\n"):
        # Count double quotes; if >= 2 it likely contains dialogue
        if line.count('"') >= 2:
            lines.append(line)
        elif line.count("\u2018") >= 1 and line.count("\u2019") >= 1:
            lines.append(line)
        elif line.count("\u201c") >= 1 and line.count("\u201d") >= 1:
            lines.append(line)
    return lines


def heuristic_lint(text: str, intent: SceneIntent) -> SceneQualityChecks:
    """Run fast heuristic checks on generated scene text.

    Checks:
    1. Banned generic items from ``intent.location_ecology.banned_generic_items``
    2. Delta marker near end of scene (planned_delta implemented)
    3. Dialogue vector quality (probing/conditionality ratio)

    Returns a ``SceneQualityChecks`` with pass/fail and violation details.
    """
    notes: list[str] = []
    violations: list[str] = []

    # --- 1. Banned generic items ---
    lowered = text.lower()
    for item in intent.location_ecology.banned_generic_items:
        pattern = re.compile(r"\b" + re.escape(item.lower()) + r"\b")
        if pattern.search(lowered):
            violations.append(f"Banned generic item found: '{item}'")

    # --- 2. Delta marker check ---
    # Look in the last 30% of the text for delta signals
    text_len = len(text)
    tail_start = max(0, int(text_len * 0.7))
    tail = text[tail_start:]
    delta_achieved = bool(_DELTA_MARKERS.search(tail))
    if not delta_achieved:
        notes.append(
            f"No delta marker found in final 30% of scene. "
            f"Expected planned_delta: {intent.planned_delta}"
        )

    # --- 3. Dialogue vector check ---
    dialogue_lines = _extract_dialogue_lines(text)
    dialogue_vector_ok = True
    if dialogue_lines:
        probing_count = 0
        for line in dialogue_lines:
            line_lower = line.lower()
            hit = any(tok in line_lower for tok in _DIALOGUE_VECTOR_LITERAL)
            if not hit:
                hit = any(pat.search(line_lower) for pat in _DIALOGUE_VECTOR_WORDS)
            if hit:
                probing_count += 1
        ratio = probing_count / len(dialogue_lines)
        dialogue_vector_ok = ratio >= 0.6
        if not dialogue_vector_ok:
            notes.append(
                f"Dialogue vector low: {probing_count}/{len(dialogue_lines)} "
                f"lines ({ratio:.0%}) contain probing/conditional tokens. "
                f"Target: >= 60%."
            )
    else:
        # No dialogue is fine — not all scenes require it
        dialogue_vector_ok = True

    passed = not violations and delta_achieved and dialogue_vector_ok

    return SceneQualityChecks(
        delta_achieved=delta_achieved,
        generic_detail_violations=violations,
        dialogue_vector_ok=dialogue_vector_ok,
        passed=passed,
        notes=notes,
    )


# ---------------------------------------------------------------------------
# B) Optional LLM lint
# ---------------------------------------------------------------------------

LLM_LINT_SYSTEM = (
    "You evaluate scenes for the Scene Tension Protocol. "
    "Output only valid JSON. No prose. No markdown fences."
)

LLM_LINT_USER_TEMPLATE = """\
Evaluate this scene against the Scene Tension Protocol.

Scene text:
```
{scene_text}
```

Planner intent:
- planned_delta: {planned_delta}
- banned_generic_items: {banned_items}
- exposure_risk: {exposure_risk}
- interruption_vector: {interruption_vector}

Return JSON:
{{
  "passes": true/false,
  "generic_filler_found": ["..."],
  "delta_achieved": true/false,
  "dialogue_vector_ok": true/false,
  "notes": ["..."],
  "rewrite_instructions": ["..."]
}}"""


def build_llm_lint_prompt(text: str, intent: SceneIntent) -> tuple[str, str]:
    """Build the prompt for the LLM lint call."""
    banned_items = ", ".join(intent.location_ecology.banned_generic_items)
    user = LLM_LINT_USER_TEMPLATE.format(
        scene_text=text[:3000],  # truncate for token budget
        planned_delta=intent.planned_delta,
        banned_items=banned_items,
        exposure_risk=intent.exposure_risk,
        interruption_vector=intent.interruption_vector,
    )
    return LLM_LINT_SYSTEM, user


def parse_llm_lint_output(raw: str) -> dict[str, Any]:
    """Parse the LLM lint JSON response."""
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    # Try extracting JSON block
    match = re.search(r"\{.*\}", raw, flags=re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass
    return {"passes": False, "notes": ["Failed to parse LLM lint output"]}


def llm_lint(
    text: str,
    intent: SceneIntent,
    provider,
    *,
    max_tokens: int = 800,
) -> SceneQualityChecks:
    """Run LLM-based lint on a scene.

    Parameters
    ----------
    text:
        Generated scene text.
    intent:
        The planner output.
    provider:
        An ``LLMProvider`` instance.
    max_tokens:
        Token budget for the lint response.
    """
    system, user = build_llm_lint_prompt(text, intent)
    raw = provider.generate(user, max_tokens=max_tokens, system=system, temperature=0.2)
    data = parse_llm_lint_output(raw)

    return SceneQualityChecks(
        delta_achieved=bool(data.get("delta_achieved", False)),
        generic_detail_violations=data.get("generic_filler_found", []),
        dialogue_vector_ok=bool(data.get("dialogue_vector_ok", True)),
        passed=bool(data.get("passes", False)),
        notes=data.get("notes", []) + data.get("rewrite_instructions", []),
    )
