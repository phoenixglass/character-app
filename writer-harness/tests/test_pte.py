from harness.consequence.models import (
    TrajectoryState,
    CostBalances,
    UnsaidItem,
    PTEPolicy,
    BehaviorConstraints,
)
from harness.consequence.tension_score import score_scenarios
from harness.consequence.tension_select import select_primary_scenario
from harness.consequence.tension_inject import inject_into_scene_contract
from harness.consequence.inject import compile_behavior_constraints


def test_score_scenarios_ranks_expected_template():
    state = TrajectoryState()
    state.cost_balances = CostBalances(security_posture=0.9, protocol_strictness=0.9)
    state.meta_phase.regime = "crackdown"
    scored = score_scenarios(state, PTEPolicy(randomness=0.0))
    assert scored
    assert scored[0].type == "SECURITY_INTRUSION"


def test_select_primary_respects_min_urgency():
    state = TrajectoryState()
    state.cost_balances = CostBalances(leverage_balance=0.9)
    scored = score_scenarios(state, PTEPolicy(randomness=0.0))
    chosen = select_primary_scenario(scored, PTEPolicy(min_urgency_to_enforce=0.95, randomness=0.0))
    assert chosen is None


def test_inject_into_scene_contract_adds_constraints_and_hints():
    state = TrajectoryState()
    state.unsaid_track = [UnsaidItem(item="the code phrase", pressure=0.9, triggers=["office"])]
    scored = score_scenarios(state, PTEPolicy(randomness=0.0))
    chosen = select_primary_scenario(scored, PTEPolicy(randomness=0.0, min_urgency_to_enforce=0.1))
    base = BehaviorConstraints(required_beats=["baseline beat"]) 
    merged = inject_into_scene_contract(base, chosen, PTEPolicy(max_required_beats=2))
    assert "baseline beat" in merged.required_beats
    assert merged.manifestation_hints
    assert any("No" in x for x in merged.forbidden_beats)


def test_compile_behavior_constraints_applies_pending_pte_scenario():
    state = TrajectoryState()
    state.cost_balances = CostBalances(political_capital_spent=0.9)
    scored = score_scenarios(state, PTEPolicy(randomness=0.0))
    state.pte_pending = select_primary_scenario(scored, PTEPolicy(min_urgency_to_enforce=0.1, randomness=0.0))

    bc = compile_behavior_constraints(state)
    assert any("price" in b.lower() for b in bc.required_beats)
    assert bc.manifestation_hints
