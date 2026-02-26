"""Counterfactual generation for fork decisions."""

from __future__ import annotations

from uuid import uuid4

from .models import (
    AlternativePath,
    CounterfactualRecord,
    DecisionRecord,
    TrajectoryState,
)


def _owner_residue(owner: str, decision: DecisionRecord) -> tuple[str, str]:
    if owner == "him":
        if decision.crossed_boundary or decision.delayed_cost:
            return "paranoia", "grow"
        return "anger", "grow"
    if decision.debt_created:
        return "shame", "grow"
    if decision.cost_item_magnitude >= 0.12:
        return "regret", "grow"
    return "longing", "decay"


def generate_counterfactuals(
    decision: DecisionRecord,
    trajectory_state: TrajectoryState,
    scene_context: dict | None = None,
) -> CounterfactualRecord:
    """Generate 1–3 plausible alternative paths for a decision."""
    del trajectory_state  # reserved for future conditioning

    context = scene_context or {}
    room_id = context.get("room_id") or context.get("location_current") or "room"

    alternatives = [
        AlternativePath(
            alt_id=f"alt_{uuid4().hex[:8]}",
            alt_action=f"Delay the move and request one additional verification step before acting on: {decision.decision_summary}",
            predicted_immediate_outcome="Tempo slows and immediate friction rises, but informational certainty improves.",
            predicted_long_term_outcome="Fewer blind spots later, with a modest leverage gain from cleaner timing.",
            risk_delta=-0.25,
            leverage_delta=0.18,
            plausibility=0.78,
            why_not_chosen="The moment felt too perishable to spend on caution.",
        ),
        AlternativePath(
            alt_id=f"alt_{uuid4().hex[:8]}",
            alt_action=f"Escalate harder and force compliance immediately around: {decision.decision_summary}",
            predicted_immediate_outcome="Control appears to improve in the short term.",
            predicted_long_term_outcome="Relationship damage accumulates and hidden resistance increases.",
            risk_delta=0.34,
            leverage_delta=0.08,
            plausibility=0.71,
            why_not_chosen="Escalation risked crossing an irreversible boundary too soon.",
        ),
    ]

    residue_type, decay_or_growth = _owner_residue(decision.owner, decision)

    return CounterfactualRecord(
        cf_id=f"cf_{uuid4().hex[:12]}",
        created_scene_id=decision.scene_id,
        owner=decision.owner,
        decision_id=decision.decision_id,
        decision_summary=decision.decision_summary,
        alternatives=alternatives,
        imagined_best_case="If the better path had been chosen, pressure would have dropped while preserving leverage.",
        imagined_worst_case="If the worse path had been chosen, control would have fractured into mutual distrust.",
        residue_type=residue_type,
        residue_intensity=max(0.45, min(0.9, 0.45 + abs(decision.leverage_balance_swing) + decision.cost_item_magnitude)),
        trigger_cues=[room_id, "verification", "protocol", "door", "silence"],
        status="dormant",
        decay_or_growth=decay_or_growth,
        last_activated_scene_id=None,
    )
