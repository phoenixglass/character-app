"""Persistence for TrajectoryState — load/save per storyline.

Storage format: JSON (for easy versioning and diffing).
Location: {workspace_root}/.trajectory_{storyline_id}.json

Includes schema versioning so future migrations can be added cleanly.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Optional

from .models import TrajectoryState

log = logging.getLogger(__name__)

_CURRENT_SCHEMA_VERSION = 2


def _state_path(workspace_root: Path, storyline_id: str) -> Path:
    safe_id = storyline_id.replace("/", "_").replace(" ", "_")
    return workspace_root / f".trajectory_{safe_id}.json"


def load_trajectory_state(
    workspace_root: Path,
    storyline_id: str = "default",
) -> TrajectoryState:
    """Load TrajectoryState from disk. Returns a fresh default if absent.

    Handles schema migrations: if the stored version is older, it is
    upgraded in memory (but only written back on next save).
    """
    path = _state_path(workspace_root, storyline_id)

    if not path.exists():
        log.debug("No trajectory state found at %s — starting fresh.", path)
        return TrajectoryState(storyline_id=storyline_id)

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        log.warning("Could not read trajectory state from %s: %s — resetting.", path, exc)
        return TrajectoryState(storyline_id=storyline_id)

    # ── Schema migration ──────────────────────────────────────────────────
    stored_version = raw.get("schema_version", 0)
    if stored_version < _CURRENT_SCHEMA_VERSION:
        log.info(
            "Migrating trajectory state from schema v%d to v%d.",
            stored_version, _CURRENT_SCHEMA_VERSION,
        )
        raw = _migrate(raw, stored_version)

    try:
        state = TrajectoryState(**raw)
        # Ensure storyline_id is consistent
        state.storyline_id = storyline_id
        return state
    except Exception as exc:
        log.warning(
            "Failed to parse trajectory state (%s) — resetting. Error: %s", path, exc
        )
        return TrajectoryState(storyline_id=storyline_id)


def save_trajectory_state(
    state: TrajectoryState,
    workspace_root: Path,
) -> Path:
    """Persist TrajectoryState to disk as JSON.

    Returns the path the file was written to.
    """
    path = _state_path(workspace_root, state.storyline_id)
    workspace_root.mkdir(parents=True, exist_ok=True)

    payload = state.model_dump(mode="json")
    payload["schema_version"] = _CURRENT_SCHEMA_VERSION

    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    log.debug("Trajectory state saved to %s.", path)
    return path


def reset_trajectory_state(
    workspace_root: Path,
    storyline_id: str = "default",
) -> TrajectoryState:
    """Delete persisted state and return a fresh default."""
    path = _state_path(workspace_root, storyline_id)
    if path.exists():
        path.unlink()
        log.info("Trajectory state reset: deleted %s.", path)
    return TrajectoryState(storyline_id=storyline_id)


# ---------------------------------------------------------------------------
# Schema migrations
# ---------------------------------------------------------------------------

def _migrate(raw: dict, from_version: int) -> dict:
    """Apply sequential migrations from from_version to current."""
    # Version 0 → 1: ensure all required top-level keys exist with defaults
    if from_version < 1:
        raw.setdefault("schema_version", 1)
        raw.setdefault("storyline_id", "default")
        raw.setdefault("phoenix", {})
        raw.setdefault("him", {})
        raw.setdefault("last_scene_outcomes", [])
        raw.setdefault("unresolved_threads", [])
        raw.setdefault("debts", [])
        raw.setdefault("boundaries_crossed", [])
        raw.setdefault("outcome_window", 10)
    if from_version < 2:
        raw.setdefault("schema_version", 2)
        raw.setdefault("phase", {"current_phase": "containment"})
        raw.setdefault("phase_shift", False)
        raw.setdefault("last_phase_shift_scene_id", None)
        raw.setdefault("phase_shift_type", None)
        raw.setdefault("phase_shift_details", None)
        raw.setdefault("phase_history", [])
        raw.setdefault(
            "milestones",
            {
                "first_intimacy": {"occurred": False, "scene_id": None},
                "first_betrayal": {"occurred": False, "scene_id": None},
                "first_protocol_breach": {"occurred": False, "scene_id": None},
                "first_truth_exchange": {"occurred": False, "scene_id": None},
                "first_overt_threat": {"occurred": False, "scene_id": None},
                "first_bargain": {"occurred": False, "scene_id": None},
            },
        )
        raw.setdefault("meta_phase", {
            "regime": "containment",
            "regime_stability": 1.0,
            "last_transition_scene_id": None,
            "transition_type": None,
            "rule_overrides": {},
            "regime_history": [],
        })

    if from_version < 2:
        raw.setdefault("cost_balances", {})
        raw.setdefault("unsaid_track", [])
        raw.setdefault("boundary_history", [])
        raw.setdefault("meta_phase", {})
        raw.setdefault("decision_ledger", [])
        raw.setdefault("location_context", {})
        raw.setdefault("pte_history", [])
        raw.setdefault("pte_pending", None)
    # Version 1 → 2: counterfactual/perception-bias support
    if from_version < 2:
        raw.setdefault("counterfactuals", [])
        raw.setdefault(
            "perception_bias_active",
            {
                "phoenix": {"bias": None, "intensity": 0.0, "source_cf_id": None},
                "him": {"bias": None, "intensity": 0.0, "source_cf_id": None},
            },
        )
        raw.setdefault("required_misread_next_scene", None)
    if from_version < 2:
        raw.setdefault("decision_ledger_recent", [])
        raw.setdefault("counterfactuals", [])
        raw.setdefault("paranoia_index_phoenix", 0.0)
        raw.setdefault("paranoia_index_him", 0.0)
        raw.setdefault("regret_index_phoenix", 0.0)
        raw.setdefault("regret_index_him", 0.0)
        raw.setdefault("decision_window", 30)
        raw.setdefault("cfe_policy", {})
        raw["schema_version"] = 2
    return raw
