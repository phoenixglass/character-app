"""Validation utilities for enforcing phase rules against draft text."""

from __future__ import annotations

from typing import List
from dataclasses import dataclass, field

from .models import TrajectoryState
from .phase_rules import get_phase_rules


@dataclass
class PhaseValidationReport:
    passed: bool
    required_hits: List[str] = field(default_factory=list)
    prohibited_hits: List[str] = field(default_factory=list)
    rewrite_instruction: str = ""


def validate_scene_for_phase(scene_text: str, trajectory_state: TrajectoryState) -> PhaseValidationReport:
    """Lightweight heuristic validator for required and prohibited phase beats."""
    phase = trajectory_state.phase.current_phase
    rules = get_phase_rules(phase)
    text = (scene_text or "").lower()

    required_hits = [beat for beat in rules.required_beats if any(tok in text for tok in beat.lower().split()[:2])]
    prohibited_hits = [move for move in rules.prohibited_moves if any(tok in text for tok in move.lower().split()[:2])]

    required_target = min(2, len(rules.required_beats))
    enough_required = len(required_hits) >= required_target if required_target else True
    passed = enough_required and not prohibited_hits

    rewrite_instruction = ""
    if not passed:
        rewrite_instruction = (
            f"Scene violates phase rules for '{phase}'; add friction/constraints consistent with phase. "
            f"Need at least {required_target} required beat(s), found {len(required_hits)}."
        )

    return PhaseValidationReport(
        passed=passed,
        required_hits=required_hits,
        prohibited_hits=prohibited_hits,
        rewrite_instruction=rewrite_instruction,
    )
