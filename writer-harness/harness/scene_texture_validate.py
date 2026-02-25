"""Texture validation module for the Imagination Layer.

Validates that:
1. Generated SceneTexture passes structural requirements.
2. A prose draft contains the required texture items (inclusion check).

Used both before generation (structural) and after generation (inclusion)
to gate the repair loop.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from harness.models import SceneTexture, TexturePolicy


# ---------------------------------------------------------------------------
# ValidationReport
# ---------------------------------------------------------------------------

@dataclass
class ValidationReport:
    """Result of a texture or inclusion validation pass."""
    passed: bool
    issues: List[str] = field(default_factory=list)
    missing_texture_items: List[str] = field(default_factory=list)

    def summary(self) -> str:
        if self.passed:
            return "Texture validation passed."
        lines = ["Texture validation FAILED:"]
        for issue in self.issues:
            lines.append(f"  - {issue}")
        if self.missing_texture_items:
            lines.append("Missing items in draft:")
            for item in self.missing_texture_items:
                lines.append(f"  - {item}")
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Structural validation of the SceneTexture itself
# ---------------------------------------------------------------------------

def validate_texture(
    texture: SceneTexture,
    policy: TexturePolicy,
    scene_state: Optional[Dict[str, Any]] = None,
) -> ValidationReport:
    """Check that a SceneTexture object meets policy requirements.

    Parameters
    ----------
    texture:
        The SceneTexture to validate.
    policy:
        Policy governing what is required.
    scene_state:
        Optional dict with keys like ``device_policy``, ``escort_rules``
        for contradiction checking.

    Returns
    -------
    ValidationReport
    """
    issues: List[str] = []

    if policy.texture_strength == 0:
        return ValidationReport(passed=True)

    # 1) Not empty when texture_strength > 0
    if not texture.ambient_sounds:
        issues.append("ambient_sounds is empty; at least 1 required")
    if not texture.minor_objects:
        issues.append("minor_objects is empty; at least 2 required")

    # 2) Irrelevance quota
    if policy.irrelevance_quota > 0 and not texture.irrelevant_detail:
        issues.append(
            f"irrelevant_detail is missing (irrelevance_quota={policy.irrelevance_quota})"
        )

    # 3) No banned patterns
    all_text = " ".join(
        texture.ambient_sounds
        + texture.minor_objects
        + [texture.lighting_quirk, texture.smell_or_air,
           texture.micro_event, texture.irrelevant_detail]
    )
    for pat in policy.banned_patterns + policy.banned_symbols:
        try:
            m = re.search(pat, all_text, re.IGNORECASE)
            if m:
                issues.append(f"Banned pattern '{pat}' matched: '{m.group(0)}'")
        except re.error:
            pass

    # 4) Device / escort contradiction checks
    if scene_state:
        device_policy = scene_state.get("device_policy", "")
        escort_rules = scene_state.get("escort_rules", "")
        combined = all_text.lower()
        # Example: if "no devices" policy, flag personal electronics
        if "no devices" in str(device_policy).lower():
            device_words = {"phone", "tablet", "laptop", "computer", "device"}
            found = [w for w in device_words if w in combined]
            if found:
                issues.append(
                    f"Texture mentions {found} but device_policy restricts devices"
                )

    passed = len(issues) == 0
    return ValidationReport(passed=passed, issues=issues)


# ---------------------------------------------------------------------------
# Draft inclusion check
# ---------------------------------------------------------------------------

def _text_contains_item(draft: str, item: str, threshold: float = 0.45) -> bool:
    """Return True if the draft contains enough keywords from *item*."""
    if not item:
        return True
    draft_lower = draft.lower()

    # First: direct substring (case-insensitive)
    # Try matching key noun phrases (3+ word windows)
    item_words = re.findall(r"\b\w{4,}\b", item.lower())
    if not item_words:
        return True

    # Count how many key words appear in the draft
    matches = sum(1 for w in item_words if w in draft_lower)
    score = matches / len(item_words)
    return score >= threshold


def check_texture_inclusion(
    draft_text: str,
    texture: SceneTexture,
    policy: TexturePolicy,
) -> ValidationReport:
    """Check that a prose draft mentions the required texture items.

    Parameters
    ----------
    draft_text:
        The generated prose to inspect.
    texture:
        The SceneTexture that was supposed to be injected.
    policy:
        Policy controlling what is required.

    Returns
    -------
    ValidationReport with ``missing_texture_items`` populated.
    """
    if policy.texture_strength == 0:
        return ValidationReport(passed=True)
    if not draft_text.strip():
        return ValidationReport(
            passed=False,
            issues=["Draft is empty"],
            missing_texture_items=["(entire texture missing — draft is empty)"],
        )

    missing: List[str] = []

    # Must include >=1 ambient sound reference
    sound_found = any(
        _text_contains_item(draft_text, s) for s in texture.ambient_sounds
    )
    if not sound_found and texture.ambient_sounds:
        missing.append(
            f"ambient_sounds: none of {texture.ambient_sounds} referenced in draft"
        )

    # Must include >=1 minor object reference
    obj_found = any(
        _text_contains_item(draft_text, o) for o in texture.minor_objects
    )
    if not obj_found and texture.minor_objects:
        missing.append(
            f"minor_objects: none of {texture.minor_objects} referenced in draft"
        )

    # Must include the irrelevant detail (or paraphrase)
    if texture.irrelevant_detail:
        if not _text_contains_item(draft_text, texture.irrelevant_detail):
            missing.append(
                f"irrelevant_detail not found: '{texture.irrelevant_detail}'"
            )

    # Must include micro_event if present
    if texture.micro_event:
        if not _text_contains_item(draft_text, texture.micro_event):
            missing.append(f"micro_event not found: '{texture.micro_event}'")

    passed = len(missing) == 0
    return ValidationReport(passed=passed, missing_texture_items=missing)


# ---------------------------------------------------------------------------
# Required-items list for SceneContract
# ---------------------------------------------------------------------------

def build_required_texture_items(texture: SceneTexture) -> List[str]:
    """Return the flat list of items the draft must reference."""
    items = []
    items.extend(texture.ambient_sounds)
    items.extend(texture.minor_objects)
    if texture.irrelevant_detail:
        items.append(texture.irrelevant_detail)
    if texture.micro_event:
        items.append(texture.micro_event)
    return items
