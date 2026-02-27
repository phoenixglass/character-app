from pathlib import Path

from ui.layout import read_yaml


def test_read_yaml_returns_default_for_malformed_yaml(tmp_path: Path):
    state_path = tmp_path / "state.yaml"
    state_path.write_text("""who_present:\n  - Alice\n  bad: value""", encoding="utf-8")

    default = {"location_current": "Unknown"}

    assert read_yaml(state_path, default) == default


def test_read_yaml_reads_valid_mapping(tmp_path: Path):
    state_path = tmp_path / "state.yaml"
    state_path.write_text("location_current: Atrium\n", encoding="utf-8")

    assert read_yaml(state_path, {}) == {"location_current": "Atrium"}
