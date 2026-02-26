"""Lightweight heuristics to validate required tension beats in generated scene text."""

from __future__ import annotations

import re

from .models import FrictionScenario


def _has_any(text: str, patterns: list[str]) -> bool:
    return any(re.search(p, text, flags=re.IGNORECASE) for p in patterns)


def validate_scenario_manifested(scene_text: str, scenario: FrictionScenario | None) -> bool:
    if scenario is None:
        return True

    text = scene_text or ""
    t = scenario.type

    if t == "BOUNDARY_TEST":
        return _has_any(text, [r"\b(step(?:s|ped)? closer|lean(?:s|ed)? in|reach(?:es|ed)? for)\b"]) and _has_any(
            text, [r"\b(withdrew|pulled back|refused|didn't|did not)\b"]
        )

    if t == "SECURITY_INTRUSION":
        return _has_any(text, [r"\b(guard|staff|protocol|lock|check-?in|escort)\b"])

    if t == "UNSAID_SURFACE":
        return _has_any(text, [r"\b(abrupt|cut him off|changed the subject|slipped)\b"])

    # Generic fallback: match at least one required beat keyword stem.
    stems = []
    for beat in scenario.required_beats:
        stems.extend([w for w in re.findall(r"[a-zA-Z]{5,}", beat.lower())[:4]])
    if not stems:
        return True
    return any(s in text.lower() for s in stems)
