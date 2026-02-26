"""Inject chosen predictive tension into next-scene constraints."""

from __future__ import annotations

from .models import BehaviorConstraints, FrictionScenario, PTEPolicy


def inject_into_scene_contract(
    scene_contract: BehaviorConstraints,
    scenario: FrictionScenario | None,
    policy: PTEPolicy | None = None,
) -> BehaviorConstraints:
    policy = policy or PTEPolicy()
    if scenario is None:
        return scene_contract

    existing_required = list(scene_contract.required_beats)
    existing_forbidden = list(scene_contract.forbidden_beats)
    hints = list(scene_contract.manifestation_hints)

    for beat in scenario.required_beats[: policy.max_required_beats]:
        if beat not in existing_required:
            existing_required.append(beat)

    for move in scenario.prohibited_moves:
        if move not in existing_forbidden:
            existing_forbidden.append(move)

    for hint in scenario.predicted_manifestations[:2]:
        if hint not in hints:
            hints.append(hint)

    rationale = scene_contract.raw_rationale or ""
    suffix = (
        f"PTE selected {scenario.type} (urgency={scenario.urgency:.2f}; "
        f"triggers={'; '.join(scenario.trigger_conditions) or 'none'})."
    )
    rationale = f"{rationale} {suffix}".strip()

    return BehaviorConstraints(
        required_beats=existing_required,
        forbidden_beats=existing_forbidden,
        tone_modifiers=scene_contract.tone_modifiers,
        manifestation_hints=hints,
        raw_rationale=rationale,
    )
