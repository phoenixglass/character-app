from pathlib import Path

import yaml

from harness.world_state import (
    WORLD_STATE_TEMPLATE,
    apply_scene_delta,
    load_world_state,
    save_world_state,
)


def test_load_world_state_initializes_template(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.config.settings.workspace_root", tmp_path)

    state = load_world_state("series-a")

    assert state == WORLD_STATE_TEMPLATE
    state_path = tmp_path / "series" / "series-a" / "world_state.yaml"
    assert state_path.exists()


def test_save_world_state_writes_canonical_file(tmp_path, monkeypatch):
    monkeypatch.setattr("harness.config.settings.workspace_root", tmp_path)

    save_world_state("series-b", {"current_scene_id": "0001_scene", "constraints": {"escorted_only": True}})

    state_path = tmp_path / "series" / "series-b" / "world_state.yaml"
    with open(state_path, "r", encoding="utf-8") as f:
        saved = yaml.safe_load(f)

    assert saved["current_scene_id"] == "0001_scene"
    assert saved["constraints"]["escorted_only"] is True
    assert saved["character_locations"] == {}


def test_apply_scene_delta_updates_nested_maps():
    world_state = {
        "current_scene_id": "0001_scene",
        "character_locations": {"Alice": "Library"},
        "relationship_values": {"Alice:Bob": 2},
        "object_locations": {"Key": "Desk"},
        "constraints": {"escorted_only": False},
    }
    delta = {
        "current_scene_id": "0002_scene",
        "character_locations": {"Alice": "Hallway"},
        "relationship_values": {"Alice:Bob": 3},
        "constraints": {"escorted_only": True},
    }

    updated = apply_scene_delta(world_state, delta)

    assert updated["current_scene_id"] == "0002_scene"
    assert updated["character_locations"]["Alice"] == "Hallway"
    assert updated["relationship_values"]["Alice:Bob"] == 3
    assert updated["object_locations"]["Key"] == "Desk"
    assert updated["constraints"]["escorted_only"] is True
