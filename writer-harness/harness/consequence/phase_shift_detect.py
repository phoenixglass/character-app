"""Deterministic detection of point-of-no-return phase transitions."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field

from .models import OutcomeSignals, TrajectoryState
from .phase_rules import PhaseRules, get_phase_rules


class PhaseShiftResult(BaseModel):
    phase_shift_type: str
    from_phase: str
    to_phase: str
    details: dict[str, Any] = Field(default_factory=dict)
    enforcement_rules: PhaseRules


def _decision_tokens(decisions: Any) -> set[str]:
    tokens: set[str] = set()
    if not decisions:
        return tokens
    if isinstance(decisions, str):
        return {decisions.lower()}
    if isinstance(decisions, dict):
        for v in decisions.values():
            if isinstance(v, str):
                tokens.add(v.lower())
        return tokens
    if isinstance(decisions, list):
        for item in decisions:
            if isinstance(item, str):
                tokens.add(item.lower())
            elif isinstance(item, dict):
                for v in item.values():
                    if isinstance(v, str):
                        tokens.add(v.lower())
    return tokens


def detect_phase_shift(
    before_state: TrajectoryState,
    outcome_signals: OutcomeSignals,
    decisions: Any = None,
    scene_context: Optional[dict[str, Any]] = None,
) -> Optional[PhaseShiftResult]:
    """Detect the first qualifying phase shift event for a scene."""
    current_phase = before_state.phase.current_phase
    boundary_crossings = set(outcome_signals.boundary_crossed)
    decisions_tokens = _decision_tokens(decisions)
    secrecy_event = (outcome_signals.secrecy_event or "").lower()
    context = scene_context or {}

    has_intimacy_boundary = bool(
        {"sexual_contact", "intimacy_crossed"}.intersection(boundary_crossings)
    )
    soft_intimacy = (
        "physical_proximity" in boundary_crossings
        and (
            bool(context.get("afterglow_marker"))
            or bool(context.get("bed_marker"))
            or "afterglow" in str(context).lower()
            or "bed" in str(context).lower()
        )
    )
    if (
        not before_state.milestones.first_intimacy.occurred
        and (has_intimacy_boundary or soft_intimacy)
    ):
        to_phase = "intimacy"
        return PhaseShiftResult(
            phase_shift_type="FIRST_INTIMACY",
            from_phase=current_phase,
            to_phase=to_phase,
            details={"boundary_crossings": sorted(boundary_crossings)},
            enforcement_rules=get_phase_rules(to_phase),
        )

    betrayal_triggered = (
        secrecy_event in {"lied", "lie_told", "info_given_to_third_party"}
        or "promise_broken" in decisions_tokens
        or "info_given_to_third_party" in decisions_tokens
    )
    if not before_state.milestones.first_betrayal.occurred and betrayal_triggered:
        to_phase = "crackdown" if "him" in decisions_tokens or outcome_signals.power_shift > 0 else "betrayal"
        return PhaseShiftResult(
            phase_shift_type="FIRST_BETRAYAL",
            from_phase=current_phase,
            to_phase=to_phase,
            details={
                "secrecy_event": outcome_signals.secrecy_event,
                "decisions": sorted(decisions_tokens),
            },
            enforcement_rules=get_phase_rules(to_phase),
        )

    protocol_breach_triggered = (
        "protocol_bent" in boundary_crossings
        or "restricted_access_violation" in boundary_crossings
        or "protocol_bent" in decisions_tokens
    )
    if not before_state.milestones.first_protocol_breach.occurred and protocol_breach_triggered:
        to_phase = "collusion" if "collusion" in decisions_tokens else "crackdown"
        return PhaseShiftResult(
            phase_shift_type="FIRST_PROTOCOL_BREACH",
            from_phase=current_phase,
            to_phase=to_phase,
            details={"boundary_crossings": sorted(boundary_crossings)},
            enforcement_rules=get_phase_rules(to_phase),
        )

    return None
