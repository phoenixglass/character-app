from ui.pages import write
from ui.pages.write import _classify_loaded_content


def test_classifies_scene_setup_yaml():
    payload = "location_current: Atrium\ndate_or_day_count: Day 2\nwho_present:\n  - Alice\n"
    assert _classify_loaded_content(payload) == "setup"


def test_classifies_context_comment():
    payload = "<!-- CURRENT STATE\nlocation_current: Atrium\n-->"
    assert _classify_loaded_content(payload) == "context"


def test_classifies_prose():
    payload = "He stepped into the room and shut the door behind him."
    assert _classify_loaded_content(payload) == "prose"


def test_load_locations_from_lore_directory(tmp_path, monkeypatch):
    locations_dir = tmp_path / "lore" / "locations"
    locations_dir.mkdir(parents=True)
    (locations_dir / "the_inner_office_kremlin.txt").write_text("desc", encoding="utf-8")
    (locations_dir / "novo-ogaryovo.txt").write_text("desc", encoding="utf-8")

    monkeypatch.setattr(write, "workspace_root", lambda: tmp_path)

    assert write._load_locations_from_lore_directory() == [
        "Novo Ogaryovo",
        "The Inner Office Kremlin",
    ]
