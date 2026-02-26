"""Consequence Engine — turns scenes into trajectories.

Scenes stop resetting. Actions leave residue. Future behavior is
mechanically constrained by what happened, not re-improvised each time.
"""

from .models import (
    TrajectoryState,
    PhoenixState,
    HimState,
    OutcomeSummary,
    DebtRecord,
    OutcomeSignals,
    ChangeLogEntry,
    BehaviorConstraints,
    PhaseState,
    PhaseEvent,
    MilestonesRegistry,
    MetaPhase,
    RegimeEvent,
    CounterfactualRecord,
    ActivePerceptionBias,
    PerceptionBiasActiveState,
    RequiredMisread,
    SceneContract,
    DecisionRecord,
    AlternativePath,
    CounterfactualRecord,
    CFEPolicy,
)
from .extract import extract_outcomes
from .update import apply_consequences, apply_phase_shift
from .inject import compile_behavior_constraints
from .tension_score import score_scenarios
from .tension_select import select_primary_scenario
from .tension_inject import inject_into_scene_contract
from .tension_validate import validate_scenario_manifested
from .counterfactual_select import select_fork_decisions
from .counterfactual_generate import generate_counterfactuals
from .counterfactual_activate import update_counterfactual_pressure, select_counterfactual_intrusions
from .counterfactual_inject import compile_counterfactual_beats
from .gate import detect_irreversible_change
from .counterfactual_activate import CFEPolicy, activate_counterfactual_intrusions
from .misread_validate import validate_misread, MisreadValidationResult
from .storage import load_trajectory_state, save_trajectory_state
from .phase_shift_detect import detect_phase_shift, PhaseShiftResult
from .phase_rules import get_phase_rules, PhaseRules
from .phase_validate import validate_scene_for_phase, PhaseValidationReport
from .phase_transition_detect import detect_phase_transition, apply_phase_transition
from .regime_rules import compile_regime_overrides, validate_scene_against_regime
from .models import GeopoliticalContextState, OffscreenEvent, MustEvent
from .context_engine import (
    MODERN_RUSSIA_BASELINE,
    build_baseline,
    update_geopolitical_context,
    apply_gcs_to_trajectory,
    tick_context,
)

__all__ = [
    "TrajectoryState",
    "PhoenixState",
    "HimState",
    "OutcomeSummary",
    "DebtRecord",
    "OutcomeSignals",
    "ChangeLogEntry",
    "BehaviorConstraints",
    "PhaseState",
    "PhaseEvent",
    "MilestonesRegistry",
    "MetaPhase",
    "RegimeEvent",
    "CounterfactualRecord",
    "ActivePerceptionBias",
    "PerceptionBiasActiveState",
    "RequiredMisread",
    "SceneContract",
    "DecisionRecord",
    "AlternativePath",
    "CounterfactualRecord",
    "CFEPolicy",
    "extract_outcomes",
    "apply_consequences",
    "apply_phase_shift",
    "compile_behavior_constraints",
    "score_scenarios",
    "select_primary_scenario",
    "inject_into_scene_contract",
    "validate_scenario_manifested",
    "select_fork_decisions",
    "generate_counterfactuals",
    "update_counterfactual_pressure",
    "select_counterfactual_intrusions",
    "compile_counterfactual_beats",
    "detect_irreversible_change",
    "detect_phase_shift",
    "PhaseShiftResult",
    "get_phase_rules",
    "PhaseRules",
    "validate_scene_for_phase",
    "PhaseValidationReport",
    "CFEPolicy",
    "activate_counterfactual_intrusions",
    "validate_misread",
    "MisreadValidationResult",
    "load_trajectory_state",
    "save_trajectory_state",
    "detect_phase_transition",
    "apply_phase_transition",
    "compile_regime_overrides",
    "validate_scene_against_regime",
    "GeopoliticalContextState",
    "OffscreenEvent",
    "MustEvent",
    "MODERN_RUSSIA_BASELINE",
    "build_baseline",
    "update_geopolitical_context",
    "apply_gcs_to_trajectory",
    "tick_context",
]
