"""Predictive Tension Engine (PTE) scenario catalog and template scoring."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Tuple

from .models import FrictionScenario, TrajectoryState, PTEPolicy


def _clamp01(v: float) -> float:
    return max(0.0, min(1.0, float(v)))


@dataclass
class ScenarioTemplate:
    type: str
    scorer: Callable[[TrajectoryState, PTEPolicy], Tuple[float, list[str], float, float]]
    manifestations: list[str]
    required_beats: Callable[[TrajectoryState], list[str]]
    prohibited_moves: Callable[[TrajectoryState], list[str]]
    actors: list[str]
    tension_pair: tuple[str, str]


def _boundary_test_score(state: TrajectoryState, _: PTEPolicy):
    triggers: list[str] = []
    intimacy = state.cost_balances.intimacy_risk
    score = intimacy * 0.6
    if "physical_proximity" in state.boundaries_crossed:
        score += 0.2
        triggers.append("recent physical proximity boundary")
    if state.meta_phase.regime == "intimacy":
        score += 0.25
        triggers.append("meta_phase.regime=intimacy")
    if intimacy >= 0.55:
        triggers.append(f"intimacy_risk={intimacy:.2f}")
    return _clamp01(score), triggers, 0.58, 0.76


def _leverage_rebalance_score(state: TrajectoryState, _: PTEPolicy):
    lev = abs(state.cost_balances.leverage_balance)
    score = lev * 0.9
    triggers = []
    if lev > 0.35:
        triggers.append(f"leverage imbalance={state.cost_balances.leverage_balance:+.2f}")
    if state.last_scene_outcomes and abs(state.last_scene_outcomes[-1].power_shift) > 0.1:
        score += 0.18
        triggers.append("recent power_shift event")
    return _clamp01(score), triggers, 0.52, 0.72


def _security_intrusion_score(state: TrajectoryState, policy: PTEPolicy):
    if not policy.allow_third_party_intrusion:
        return 0.0, ["policy disallows third-party intrusion"], 0.7, 0.35

    sec = state.cost_balances.security_posture
    proto = state.cost_balances.protocol_strictness
    score = (sec * 0.45) + (proto * 0.35)
    triggers = []
    if sec > 0.55:
        triggers.append(f"security_posture={sec:.2f}")
    if proto > 0.55:
        triggers.append(f"protocol_strictness={proto:.2f}")
    if state.meta_phase.regime == "crackdown":
        score += 0.2
        triggers.append("meta_phase.regime=crackdown")
    if any(d.delayed_cost for d in state.decision_ledger[-3:]):
        score += 0.12
        triggers.append("delayed cost pending in decision ledger")
    return _clamp01(score), triggers, 0.7, 0.79


def _unsaid_surface_score(state: TrajectoryState, _: PTEPolicy):
    if not state.unsaid_track:
        return 0.0, ["no unsaid items tracked"], 0.62, 0.48
    top = max(state.unsaid_track, key=lambda x: x.pressure)
    score = top.pressure * 0.95
    triggers = [f"top unsaid pressure={top.pressure:.2f} ({top.item})"]
    room = str(state.location_context.get("room_id", "")).lower()
    if room and any(t.lower() in room for t in top.triggers):
        score += 0.12
        triggers.append(f"trigger cue present in room={room}")
    return _clamp01(score), triggers, 0.65, 0.68


def _cost_collection_score(state: TrajectoryState, _: PTEPolicy):
    cap = state.cost_balances.political_capital_spent
    score = cap * 0.85
    triggers: list[str] = []
    if cap > 0.45:
        triggers.append(f"political_capital_spent={cap:.2f}")
    delayed = [d for d in state.decision_ledger[-4:] if d.delayed_cost]
    if delayed:
        score += 0.2
        triggers.append("delayed_cost triggered")
    return _clamp01(score), triggers, 0.67, 0.74


def build_catalog() -> list[ScenarioTemplate]:
    return [
        ScenarioTemplate(
            type="BOUNDARY_TEST",
            scorer=_boundary_test_score,
            manifestations=[
                "one party closes distance, the other does not reciprocate",
                "a touch is offered then withheld",
                "a new rule is stated explicitly or behaviorally",
            ],
            required_beats=lambda _s: [
                "A boundary is tested via approach/offer and acceptance or refusal.",
                "The test causes immediate consequence: tightening or escalation pressure.",
            ],
            prohibited_moves=lambda _s: ["No mutual clarity or easy closure."],
            actors=["phoenix", "him"],
            tension_pair=("intimacy", "autonomy"),
        ),
        ScenarioTemplate(
            type="LEVERAGE_REBALANCE",
            scorer=_leverage_rebalance_score,
            manifestations=[
                "Phoenix asserts autonomy through a request, demand, or withholding",
                "Him reasserts protocol or offers a controlled concession",
            ],
            required_beats=lambda _s: [
                "The losing side attempts visible correction.",
                "The winning side notices and adjusts strategy.",
            ],
            prohibited_moves=lambda _s: ["No stable détente without a correction attempt."],
            actors=["phoenix", "him"],
            tension_pair=("leverage imbalance", "pride"),
        ),
        ScenarioTemplate(
            type="SECURITY_INTRUSION",
            scorer=_security_intrusion_score,
            manifestations=[
                "guard interruption or procedural check-in",
                "surveillance artifact gains scene emphasis",
                "relocation or access-control interruption",
            ],
            required_beats=lambda _s: [
                "A third-party/system presence alters behavior in-scene.",
            ],
            prohibited_moves=lambda _s: ["No private access as if nothing changed."],
            actors=["phoenix", "him", "security"],
            tension_pair=("private dynamic", "system control"),
        ),
        ScenarioTemplate(
            type="UNSAID_SURFACE",
            scorer=_unsaid_surface_score,
            manifestations=[
                "slip of speech",
                "abrupt question",
                "defensive joke, sudden hostility, or abrupt tenderness",
            ],
            required_beats=lambda state: [
                "An unsaid item surfaces indirectly through disrupted dialogue/action."
                + (f" (target: {max(state.unsaid_track, key=lambda x: x.pressure).item})" if state.unsaid_track else "")
            ],
            prohibited_moves=lambda _s: ["No neat confession or tidy closure."],
            actors=["phoenix", "him"],
            tension_pair=("suppression", "pressure"),
        ),
        ScenarioTemplate(
            type="COST_COLLECTION",
            scorer=_cost_collection_score,
            manifestations=[
                "tightened access or new escort rule",
                "reduced privacy",
                "scheduling constraint that enforces the price",
            ],
            required_beats=lambda _s: ["The price of a prior decision is visibly paid."],
            prohibited_moves=lambda _s: ["No consequence-free protocol bending."],
            actors=["phoenix", "him", "staff"],
            tension_pair=("decision made", "price due"),
        ),
    ]


def scenario_from_template(
    template: ScenarioTemplate,
    state: TrajectoryState,
    policy: PTEPolicy,
) -> FrictionScenario:
    urgency, triggers, confidence, risk = template.scorer(state, policy)
    return FrictionScenario(
        scenario_id=f"{template.type.lower()}_{len(state.last_scene_outcomes) + 1}",
        type=template.type,
        actors=template.actors,
        tension_pair=list(template.tension_pair),
        predicted_manifestations=template.manifestations,
        trigger_conditions=triggers,
        urgency=_clamp01(urgency),
        risk=_clamp01(risk),
        confidence=_clamp01(confidence),
        expires_in_scenes=2,
        required_beats=template.required_beats(state)[: policy.max_required_beats],
        prohibited_moves=template.prohibited_moves(state),
        notes="rule-based template score",
    )
