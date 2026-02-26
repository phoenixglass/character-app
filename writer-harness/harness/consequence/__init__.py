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
)
from .extract import extract_outcomes
from .update import apply_consequences, apply_phase_shift
from .inject import compile_behavior_constraints
from .gate import detect_irreversible_change
from .storage import load_trajectory_state, save_trajectory_state
from .phase_shift_detect import detect_phase_shift, PhaseShiftResult
from .phase_rules import get_phase_rules, PhaseRules
from .phase_validate import validate_scene_for_phase, PhaseValidationReport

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
    "extract_outcomes",
    "apply_consequences",
    "apply_phase_shift",
    "compile_behavior_constraints",
    "detect_irreversible_change",
    "detect_phase_shift",
    "PhaseShiftResult",
    "get_phase_rules",
    "PhaseRules",
    "validate_scene_for_phase",
    "PhaseValidationReport",
    "load_trajectory_state",
    "save_trajectory_state",
]
