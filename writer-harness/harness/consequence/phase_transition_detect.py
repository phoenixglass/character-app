"""Detect story-state regime transitions after trajectory updates."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel

from .models import TrajectoryState, RegimeEvent
from .regime_rules import compile_regime_overrides


class TransitionResult(BaseModel):
    """Description of a detected global regime transition."""

    scene_id: str
    from_regime: str
    to_regime: str
    transition_type: str
    trigger_summary: str
    regime_stability: float


def _recent_boundary_count(state: TrajectoryState, window: int = 3) -> int:
    recent = state.last_scene_outcomes[-window:]
    return sum(len(o.boundary_crossed) for o in recent)


def _recent_exposure_pressure(state: TrajectoryState, window: int = 3) -> int:
    pressure = 0
    for outcome in state.last_scene_outcomes[-window:]:
        if outcome.secrecy_event in {"lied", "withheld_info"}:
            pressure += 1
        if outcome.risk_event == "increased":
            pressure += 1
    return pressure


def _has_mutual_dependency(state: TrajectoryState) -> bool:
    unsettled = [d for d in state.debts if not d.settled]
    debtors = {d.debtor for d in unsettled}
    creditors = {d.creditor for d in unsettled}
    return "him" in debtors and "phoenix" in debtors or (
        "him" in creditors and "phoenix" in creditors
    )


def detect_phase_transition(
    before_state: TrajectoryState,
    after_state: TrajectoryState,
    trajectory_state: TrajectoryState,
) -> Optional[TransitionResult]:
    """Detect a global transition where governing story logic changes."""
    current_regime = before_state.meta_phase.regime
    scene_id = after_state.last_scene_outcomes[-1].scene_label if after_state.last_scene_outcomes else "unknown"

    before_balance = before_state.him.control_confidence - before_state.phoenix.perceived_leverage
    after_balance = after_state.him.control_confidence - after_state.phoenix.perceived_leverage
    trust_drop = after_state.phoenix.trust_delta - before_state.phoenix.trust_delta
    betrayal_flagged = any(
        o.secrecy_event in {"lied", "withheld_info"} and o.trust_delta < 0
        for o in after_state.last_scene_outcomes[-2:]
    )

    to_regime: Optional[str] = None
    transition_type: Optional[str] = None
    summary: Optional[str] = None

    if before_balance * after_balance < 0 and abs(after_balance - before_balance) > 0.25:
        to_regime = "negotiation"
        transition_type = "POWER_INVERSION"
        summary = "leverage balance crossed sides; dominant actor became reactive"
    elif trust_drop <= -0.20 and betrayal_flagged:
        to_regime = "war"
        transition_type = "TRUST_COLLAPSE"
        summary = "trust dropped sharply with betrayal cues; verification logic now dominates"
    elif _has_mutual_dependency(after_state):
        to_regime = "collusion"
        transition_type = "MUTUAL_DEPENDENCY"
        summary = "both parties carry unsettled debt/risk; separation costs increased"
    elif _recent_exposure_pressure(after_state) >= 3:
        to_regime = "exposure"
        transition_type = "EXPOSURE_RISK"
        summary = "secrecy pressure plus rising risk implies wider external awareness"
    elif _recent_boundary_count(after_state) >= 4:
        to_regime = "intimacy"
        transition_type = "NORMALIZATION_OF_THE_UNTHINKABLE"
        summary = "repeated boundary crossings normalized previously exceptional behavior"
    elif (
        after_state.phoenix.risk_tolerance >= 0.65
        and after_state.him.operational_caution >= 0.65
        and after_state.him.willingness_break_protocol >= 0.55
    ):
        to_regime = "mutual_entrapment"
        transition_type = "DANGEROUS_EQUILIBRIUM"
        summary = "high intimacy risk and caution coexist in a dangerous equilibrium"

    if not to_regime or to_regime == current_regime:
        return None

    stability = max(0.2, min(0.95, before_state.meta_phase.regime_stability * 0.75))
    return TransitionResult(
        scene_id=scene_id,
        from_regime=current_regime,
        to_regime=to_regime,
        transition_type=transition_type or "UNKNOWN",
        trigger_summary=summary or "transition detected",
        regime_stability=stability,
    )


def apply_phase_transition(trajectory_state: TrajectoryState, transition: TransitionResult) -> None:
    """Apply transition effects into trajectory state's meta phase."""
    trajectory_state.meta_phase.regime = transition.to_regime
    trajectory_state.meta_phase.regime_stability = transition.regime_stability
    trajectory_state.meta_phase.last_transition_scene_id = transition.scene_id
    trajectory_state.meta_phase.transition_type = transition.transition_type
    trajectory_state.meta_phase.rule_overrides = compile_regime_overrides(transition.to_regime)

    trajectory_state.add_regime_event(
        RegimeEvent(
            scene_id=transition.scene_id,
            from_regime=transition.from_regime,
            to_regime=transition.to_regime,
            transition_type=transition.transition_type,
            trigger_summary=transition.trigger_summary,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )
    )
