"""consequence_update — apply OutcomeSignals to TrajectoryState.

Rules are deterministic given the same inputs. Updates are small and
incremental (0.02–0.15 per event). All changes are logged for debugging.
"""

from __future__ import annotations

import copy
from datetime import datetime, timezone
from typing import Any, List, Optional, Tuple

from .models import (
    TrajectoryState,
    OutcomeSignals,
    OutcomeSummary,
    DebtRecord,
    ChangeLogEntry,
    PhaseEvent,
)
from .phase_shift_detect import PhaseShiftResult, detect_phase_shift
    DecisionRecord,
)
from .counterfactual_select import select_fork_decisions
from .counterfactual_generate import generate_counterfactuals


# ---------------------------------------------------------------------------
# Internal helper
# ---------------------------------------------------------------------------

def _apply_delta(
    state: TrajectoryState,
    path: str,
    delta: float,
    reason: str,
    log: List[ChangeLogEntry],
) -> None:
    """Apply a float delta to a nested state variable and record it.

    path format: "phoenix.trust_delta" or "him.control_confidence"
    The validator on the model will clamp the result to its valid range.
    """
    char, field = path.split(".", 1)
    obj = getattr(state, char)
    old_val = float(getattr(obj, field))
    new_val = old_val + delta

    # Apply using Pydantic model_copy / setattr (bypassing validators we
    # need a dict round-trip so validators fire).
    obj_dict = obj.model_dump()
    obj_dict[field] = new_val
    new_obj = type(obj)(**obj_dict)
    setattr(state, char, new_obj)

    actual_new = float(getattr(getattr(state, char), field))
    log.append(
        ChangeLogEntry(
            variable=path,
            old_value=round(old_val, 4),
            new_value=round(actual_new, 4),
            reason=reason,
        )
    )


# ---------------------------------------------------------------------------
# Main update function
# ---------------------------------------------------------------------------

def apply_consequences(
    trajectory_state: TrajectoryState,
    outcome_signals: OutcomeSignals,
    scene_label: str = "unknown",
) -> Tuple[TrajectoryState, List[ChangeLogEntry]]:
    """Apply OutcomeSignals to TrajectoryState.

    Returns:
        (updated_state, changelog)  — the state is modified in-place
        and also returned for convenience.

    All delta values are in the range 0.02–0.15 so no single scene
    dominates the trajectory.
    """
    state = trajectory_state
    log: List[ChangeLogEntry] = []

    sig = outcome_signals

    # ── Physical proximity ───────────────────────────────────────────────
    if "physical_proximity" in sig.boundary_crossed:
        _apply_delta(state, "phoenix.attraction_confusion", +0.08,
                     "boundary: physical proximity", log)
        _apply_delta(state, "him.attachment_risk", +0.06,
                     "boundary: physical proximity", log)
        state.add_boundary("physical_proximity")

    # ── Joke / humor shared ──────────────────────────────────────────────
    if "joke_shared" in sig.boundary_crossed or sig.joke_or_humor:
        _apply_delta(state, "phoenix.trust_delta", +0.05,
                     "boundary: joke/humor shared", log)
        _apply_delta(state, "him.attachment_risk", +0.04,
                     "boundary: joke/humor shared (him softened)", log)
        if "joke_shared" in sig.boundary_crossed:
            state.add_boundary("joke_shared")

    # ── Protocol bent by him ─────────────────────────────────────────────
    if "protocol_bent" in sig.boundary_crossed or sig.protocol_bent_by_him:
        _apply_delta(state, "him.willingness_break_protocol", +0.08,
                     "protocol bent: him spent political capital", log)
        _apply_delta(state, "him.control_confidence", +0.03,
                     "protocol bent: him chose to bend own rules", log)
        _apply_delta(state, "phoenix.perceived_leverage", +0.06,
                     "protocol bent: she noticed he made exception", log)
        if "protocol_bent" in sig.boundary_crossed:
            state.add_boundary("protocol_bent")
        # Record debt
        state.add_debt(DebtRecord(
            creditor="phoenix",
            debtor="him",
            description="bent protocol",
            scene_label=scene_label,
        ))

    # ── Refusal / defiance ───────────────────────────────────────────────
    if sig.refusal_or_defiance:
        _apply_delta(state, "phoenix.defiance_vs_compliance", +0.10,
                     "defiance event: she resisted or refused", log)
        _apply_delta(state, "him.operational_caution", +0.05,
                     "defiance event: she is unpredictable", log)
        _apply_delta(state, "him.control_confidence", -0.04,
                     "defiance event: control slipped", log)

    # ── Compliance ───────────────────────────────────────────────────────
    if sig.compliance_event:
        _apply_delta(state, "phoenix.defiance_vs_compliance", -0.07,
                     "compliance event: she complied", log)
        _apply_delta(state, "him.control_confidence", +0.06,
                     "compliance event: control held", log)
        _apply_delta(state, "phoenix.humiliation_residue", +0.04,
                     "compliance event: residue of submission", log)

    # ── Humiliation ──────────────────────────────────────────────────────
    if sig.humiliation_event:
        _apply_delta(state, "phoenix.humiliation_residue", +0.12,
                     "humiliation event: direct humiliation", log)
        _apply_delta(state, "phoenix.defiance_vs_compliance", +0.06,
                     "humiliation event: triggers resistance", log)
        _apply_delta(state, "him.attachment_risk", -0.03,
                     "humiliation event: emotional distance re-asserted", log)

    # ── Trust event (net signed value) ───────────────────────────────────
    if abs(sig.trust_event) >= 0.02:
        _apply_delta(state, "phoenix.trust_delta", sig.trust_event,
                     f"trust event: net {sig.trust_event:+.2f}", log)
        # Him responds symmetrically but more slowly
        _apply_delta(state, "him.curiosity_vs_suspicion",
                     sig.trust_event * 0.5,
                     f"trust echo on him: {sig.trust_event * 0.5:+.2f}", log)

    # ── Vulnerability ────────────────────────────────────────────────────
    if sig.vulnerability_shown in ("phoenix", "both"):
        _apply_delta(state, "phoenix.fatigue", +0.05,
                     "vulnerability shown: costs her", log)
        _apply_delta(state, "him.attachment_risk", +0.05,
                     "phoenix vulnerable: him drawn in", log)

    if sig.vulnerability_shown in ("him", "both"):
        _apply_delta(state, "phoenix.curiosity_escalation", +0.07,
                     "him vulnerable: she notices", log)
        _apply_delta(state, "him.control_confidence", -0.05,
                     "him vulnerable: confidence cost", log)

    # ── Secrecy events ───────────────────────────────────────────────────
    if sig.secrecy_event == "lied":
        _apply_delta(state, "him.curiosity_vs_suspicion", -0.08,
                     "secrecy: lie detected or likely", log)
        _apply_delta(state, "phoenix.risk_tolerance", +0.05,
                     "secrecy: she gambled with a lie", log)

    elif sig.secrecy_event == "withheld_info":
        _apply_delta(state, "phoenix.perceived_leverage", +0.04,
                     "secrecy: she withheld — holds information", log)
        _apply_delta(state, "him.curiosity_vs_suspicion", -0.04,
                     "secrecy: withheld info feeds suspicion", log)

    elif sig.secrecy_event == "truth_shared":
        _apply_delta(state, "phoenix.trust_delta", +0.05,
                     "secrecy: she shared truth — trust gesture", log)
        _apply_delta(state, "him.attachment_risk", +0.03,
                     "secrecy: truth shared increases intimacy risk", log)

    # ── Risk event ───────────────────────────────────────────────────────
    if sig.risk_event == "increased":
        _apply_delta(state, "phoenix.risk_tolerance", +0.05,
                     "risk escalated", log)
        _apply_delta(state, "him.operational_caution", +0.06,
                     "risk escalated: him tightens", log)

    elif sig.risk_event == "decreased":
        _apply_delta(state, "phoenix.fatigue", -0.04,
                     "risk decreased: slight relief", log)
        _apply_delta(state, "him.operational_caution", -0.04,
                     "risk decreased: him relaxes slightly", log)

    # ── Power shift ──────────────────────────────────────────────────────
    if abs(sig.power_shift) >= 0.05:
        direction = "him gaining control" if sig.power_shift > 0 else "phoenix gaining leverage"
        _apply_delta(state, "him.control_confidence",
                     sig.power_shift * 0.3,
                     f"power shift ({direction}): {sig.power_shift:+.2f}", log)
        _apply_delta(state, "phoenix.perceived_leverage",
                     -sig.power_shift * 0.25,
                     f"power shift ({direction}): perceived leverage", log)

    # ── Curiosity escalation (passive growth) ────────────────────────────
    # Phoenix's curiosity grows slightly whenever him's unpredictability shows
    if sig.protocol_bent_by_him or sig.vulnerability_shown in ("him", "both"):
        _apply_delta(state, "phoenix.curiosity_escalation", +0.04,
                     "him unpredictable/vulnerable: curiosity raised", log)

    # ── Fatigue accumulation ─────────────────────────────────────────────
    # Any high-stress event costs phoenix fatigue
    stress_count = sum([
        sig.humiliation_event,
        sig.refusal_or_defiance,
        sig.risk_event == "increased",
        sig.vulnerability_shown in ("phoenix", "both"),
    ])
    if stress_count >= 2:
        _apply_delta(state, "phoenix.fatigue", +0.04 * stress_count,
                     f"fatigue: {stress_count} stressors in scene", log)

    # ── Unresolved thread ────────────────────────────────────────────────
    if sig.unresolved_thread:
        state.add_thread(sig.unresolved_thread)

    # ── Record outcome summary ───────────────────────────────────────────
    debt_desc = None
    if sig.protocol_bent_by_him:
        debt_desc = "bent protocol"
    elif sig.debt_description:
        debt_desc = sig.debt_description

    outcome = OutcomeSummary(
        scene_label=scene_label,
        boundary_crossed=sig.boundary_crossed,
        power_shift=sig.power_shift,
        vulnerability_shown=sig.vulnerability_shown,
        refusal_or_defiance=sig.refusal_or_defiance,
        compliance_event=sig.compliance_event,
        humiliation_event=sig.humiliation_event,
        trust_delta=sig.trust_event,
        secrecy_event=sig.secrecy_event,
        risk_event=sig.risk_event,
        unresolved_thread=sig.unresolved_thread,
        debt_created=debt_desc,
    )
    state.add_outcome(outcome)

    # ── Decision ledger + counterfactual creation ───────────────────────
    owner = "phoenix" if (sig.refusal_or_defiance or sig.secrecy_event in ("withheld_info", "lied", "truth_shared")) else "him"
    decision = DecisionRecord(
        decision_id=f"{scene_label}_decision",
        scene_id=scene_label,
        owner=owner,
        decision_summary=(
            f"Scene decision in {scene_label}: defiance={sig.refusal_or_defiance}, "
            f"compliance={sig.compliance_event}, secrecy={sig.secrecy_event or 'none'}"
        ),
        cost_item_magnitude=min(1.0, abs(sig.power_shift) + (0.12 if sig.humiliation_event else 0.0)),
        delayed_cost=bool(sig.unresolved_thread or sig.risk_event == "increased"),
        crossed_boundary=bool(sig.boundary_crossed),
        leverage_balance_swing=abs(sig.power_shift),
        debt_created=bool(debt_desc),
    )
    state.add_decision(decision)

    for fork in select_fork_decisions([decision]):
        state.counterfactuals.append(
            generate_counterfactuals(
                fork,
                state,
                scene_context={"scene_id": scene_label, "location_current": "unknown"},
            )
        )

    return state, log


def apply_phase_shift(
    before_state: TrajectoryState,
    updated_state: TrajectoryState,
    outcome_signals: OutcomeSignals,
    scene_id: str,
    decisions: Any = None,
    scene_context: Optional[dict[str, Any]] = None,
) -> Optional[PhaseShiftResult]:
    """Apply phase-transition metadata after a scene passes irreversibility."""
    result = detect_phase_shift(
        before_state=before_state,
        outcome_signals=outcome_signals,
        decisions=decisions,
        scene_context=scene_context,
    )

    if not result:
        updated_state.phase_shift = False
        return None

    updated_state.phase_shift = True
    updated_state.phase.current_phase = result.to_phase
    updated_state.last_phase_shift_scene_id = scene_id
    updated_state.phase_shift_type = result.phase_shift_type
    updated_state.phase_shift_details = result.details
    updated_state.phase_history.append(
        PhaseEvent(
            scene_id=scene_id,
            from_phase=result.from_phase,
            to_phase=result.to_phase,
            phase_shift_type=result.phase_shift_type,
            timestamp=datetime.now(timezone.utc).isoformat(),
            notes=f"{result.phase_shift_type}: {result.from_phase} → {result.to_phase}",
        )
    )

    if result.phase_shift_type == "FIRST_INTIMACY":
        updated_state.milestones.first_intimacy.occurred = True
        updated_state.milestones.first_intimacy.scene_id = scene_id
    elif result.phase_shift_type == "FIRST_BETRAYAL":
        updated_state.milestones.first_betrayal.occurred = True
        updated_state.milestones.first_betrayal.scene_id = scene_id
    elif result.phase_shift_type == "FIRST_PROTOCOL_BREACH":
        updated_state.milestones.first_protocol_breach.occurred = True
        updated_state.milestones.first_protocol_breach.scene_id = scene_id

    return result
