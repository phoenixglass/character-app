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
