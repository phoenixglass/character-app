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
)
from .extract import extract_outcomes
from .update import apply_consequences
from .inject import compile_behavior_constraints
from .gate import detect_irreversible_change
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
    "extract_outcomes",
    "apply_consequences",
    "compile_behavior_constraints",
    "detect_irreversible_change",
    "load_trajectory_state",
    "save_trajectory_state",
]
