from __future__ import annotations

from copy import deepcopy
from pathlib import Path
import os
import tempfile
from typing import Any

import yaml

import harness.config as _cfg


WORLD_STATE_TEMPLATE: dict[str, Any] = {
    "current_scene_id": "",
    "character_locations": {},
    "relationship_values": {},
    "object_locations": {},
    "constraints": {},
}


def _world_state_path(series_id: str) -> Path:
    """Return canonical world_state.yaml path for a series."""
    return _cfg.settings.workspace_root / "series" / series_id / "world_state.yaml"


def _atomic_write_yaml(path: Path, data: dict[str, Any]) -> None:
    """Write YAML atomically by writing a temp file then renaming."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        delete=False,
        prefix=f".{path.name}.",
        suffix=".tmp",
    ) as tmp:
        yaml.safe_dump(data, tmp, sort_keys=False, default_flow_style=False)
        tmp.flush()
        os.fsync(tmp.fileno())
        tmp_path = Path(tmp.name)

    os.replace(tmp_path, path)


def load_world_state(series_id: str) -> dict[str, Any]:
    """Load world state for a series, creating it from template if missing."""
    path = _world_state_path(series_id)
    if not path.exists():
        initial = deepcopy(WORLD_STATE_TEMPLATE)
        save_world_state(series_id, initial)
        return initial

    with open(path, "r", encoding="utf-8") as f:
        loaded = yaml.safe_load(f) or {}

    merged = deepcopy(WORLD_STATE_TEMPLATE)
    merged.update(loaded)
    return merged


def save_world_state(series_id: str, world_state: dict[str, Any]) -> None:
    """Persist world state for a series using atomic write semantics."""
    path = _world_state_path(series_id)
    canonical = deepcopy(WORLD_STATE_TEMPLATE)
    canonical.update(world_state or {})
    _atomic_write_yaml(path, canonical)


def apply_scene_delta(world_state: dict[str, Any], delta: dict[str, Any]) -> dict[str, Any]:
    """Apply a scene delta to world state and return the updated state."""
    updated = deepcopy(world_state)

    if "current_scene_id" in delta:
        updated["current_scene_id"] = delta["current_scene_id"]

    for key in ("character_locations", "relationship_values", "object_locations", "constraints"):
        changes = delta.get(key)
        if not changes:
            continue
        current = updated.setdefault(key, {})
        current.update(changes)

    return updated


def compute_scene_delta(previous: dict[str, Any], updated: dict[str, Any]) -> dict[str, Any]:
    """Compute top-level world-state delta between two canonical states."""
    delta: dict[str, Any] = {}

    if previous.get("current_scene_id") != updated.get("current_scene_id"):
        delta["current_scene_id"] = updated.get("current_scene_id", "")

    for key in ("character_locations", "relationship_values", "object_locations", "constraints"):
        before = previous.get(key, {}) or {}
        after = updated.get(key, {}) or {}
        changed = {k: v for k, v in after.items() if before.get(k) != v}
        if changed:
            delta[key] = changed

    return delta
