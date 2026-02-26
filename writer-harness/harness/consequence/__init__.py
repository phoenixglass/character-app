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
    MetaPhase,
    RegimeEvent,
)
from .extract import extract_outcomes
from .update import apply_consequences
from .inject import compile_behavior_constraints
from .gate import detect_irreversible_change
from .storage import load_trajectory_state, save_trajectory_state
from .phase_transition_detect import detect_phase_transition, apply_phase_transition
from .regime_rules import compile_regime_overrides, validate_scene_against_regime

__all__ = [
    "TrajectoryState",
    "PhoenixState",
    "HimState",
    "OutcomeSummary",
    "DebtRecord",
    "OutcomeSignals",
    "ChangeLogEntry",
    "BehaviorConstraints",
    "MetaPhase",
    "RegimeEvent",
    "extract_outcomes",
    "apply_consequences",
    "compile_behavior_constraints",
    "detect_irreversible_change",
    "load_trajectory_state",
    "save_trajectory_state",
    "detect_phase_transition",
    "apply_phase_transition",
    "compile_regime_overrides",
    "validate_scene_against_regime",
]
