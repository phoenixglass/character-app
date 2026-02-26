"""misread_validate — heuristic check for required-misread execution."""

from __future__ import annotations

from typing import List

from pydantic import BaseModel, Field

from .models import RequiredMisread


class MisreadValidationResult(BaseModel):
    passed: bool
    evidence: List[str] = Field(default_factory=list)
    repair_instruction: str = ""


_MARKERS = {
    "threat_overread": ["warning", "careful", "don't", "stay", "enough", "back"],
    "threat_underread": ["fine", "routine", "doesn't matter", "normal", "anyway"],
    "attachment_minimize": ["temporary", "irrelevant", "just", "protocol", "nothing"],
    "control_overcompensate": ["from now on", "you will", "stay", "don't", "rule", "procedure"],
}


def validate_misread(scene_text: str, required_misread: RequiredMisread) -> MisreadValidationResult:
    """Pass/fail with rough evidence; emits targeted repair prompt on fail."""
    text = (scene_text or "").lower()
    markers = _MARKERS.get(required_misread.bias, [])

    hits = [m for m in markers if m in text]
    early_text = text[: max(1, len(text) // 3)]
    early_hits = [m for m in markers if m in early_text]

    evidence = []
    if hits:
        evidence.append(f"marker hits: {', '.join(hits[:4])}")
    if early_hits:
        evidence.append(f"early-scene hits: {', '.join(early_hits[:3])}")
    if required_misread.owner in text:
        evidence.append(f"owner reference present: {required_misread.owner}")

    passed = bool(len(hits) >= 2 and (early_hits or len(text) < 220))

    repair = ""
    if not passed:
        repair = (
            "Insert one small misread consistent with "
            f"[{required_misread.bias}] in paragraph 2–4. "
            "Do not add new plot events."
        )

    return MisreadValidationResult(passed=passed, evidence=evidence, repair_instruction=repair)
