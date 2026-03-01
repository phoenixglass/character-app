from pathlib import Path

from ui.layout import load_scene_setup, read_yaml, save_scene_setup, scene_setup_path


def test_read_yaml_returns_default_for_malformed_yaml(tmp_path: Path):
    state_path = tmp_path / "state.yaml"
    state_path.write_text("""who_present:\n  - Alice\n  bad: value""", encoding="utf-8")

    default = {"location_current": "Unknown"}

    assert read_yaml(state_path, default) == default


def test_read_yaml_reads_valid_mapping(tmp_path: Path):
    state_path = tmp_path / "state.yaml"
    state_path.write_text("location_current: Atrium\n", encoding="utf-8")

    assert read_yaml(state_path, {}) == {"location_current": "Atrium"}


def test_scene_setup_sidecar_path(tmp_path: Path):
    scene_path = tmp_path / "foo.md"
    assert scene_setup_path(scene_path) == tmp_path / "foo.setup.yaml"


def test_save_and_load_scene_setup(tmp_path: Path):
    scene_path = tmp_path / "foo.md"
    save_scene_setup(scene_path, {"location_current": "Atrium", "who_present": ["A"]})

    assert load_scene_setup(scene_path) == {"location_current": "Atrium", "who_present": ["A"]}



def test_save_and_load_ui_state_round_trip(tmp_path: Path, monkeypatch):
    from ui import layout

    session = {
        "ui_state": {"page": "WRITE", "auto_save_drafts": True},
        "narrative_state": {"selected_scene": "scene_a.md", "draft_text": "Draft text"},
    }
    monkeypatch.setattr(layout.st, "session_state", session)

    target = tmp_path / "state.yaml"
    written = layout.save_ui_state(target)
    assert written == target

    session["ui_state"] = {}
    session["narrative_state"] = {}
    assert layout.load_ui_state(target) is True
    assert session["ui_state"]["page"] == "WRITE"
    assert session["narrative_state"]["selected_scene"] == "scene_a.md"
