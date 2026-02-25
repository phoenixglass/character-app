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
    CounterfactualRecord,
    ActivePerceptionBias,
    PerceptionBiasActiveState,
    RequiredMisread,
    SceneContract,
)
from .extract import extract_outcomes
from .update import apply_consequences
from .inject import compile_behavior_constraints
from .gate import detect_irreversible_change
from .counterfactual_activate import CFEPolicy, activate_counterfactual_intrusions
from .misread_validate import validate_misread, MisreadValidationResult
from .storage import load_trajectory_state, save_trajectory_state

__all__ = [
    "TrajectoryState",
    "PhoenixState",
    "HimState",
    "OutcomeSummary",
    "DebtRecord",
    "OutcomeSignals",
    "ChangeLogEntry",
    "BehaviorConstraints",
    "CounterfactualRecord",
    "ActivePerceptionBias",
    "PerceptionBiasActiveState",
    "RequiredMisread",
    "SceneContract",
    "extract_outcomes",
    "apply_consequences",
    "compile_behavior_constraints",
    "detect_irreversible_change",
    "CFEPolicy",
    "activate_counterfactual_intrusions",
    "validate_misread",
    "MisreadValidationResult",
    "load_trajectory_state",
    "save_trajectory_state",
]
