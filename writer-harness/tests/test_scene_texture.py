"""Tests for the Imagination Layer: scene_texture + scene_texture_validate."""
import json
import re
import pytest
import yaml
from pathlib import Path
from unittest.mock import patch, MagicMock

from harness.models import SceneTexture, TexturePolicy
from harness.scene_texture import (
    TextureMemory,
    generate_scene_texture,
    infer_site_type,
    load_location_yaml,
    _passes_banned,
    _keyword_overlap,
    _make_seed,
)
from harness.scene_texture_validate import (
    ValidationReport,
    validate_texture,
    check_texture_inclusion,
    build_required_texture_items,
    _text_contains_item,
)


# ── SceneTexture & TexturePolicy models ────────────────────────────────────

class TestModels:
    def test_scene_texture_defaults(self):
        t = SceneTexture()
        assert t.ambient_sounds == []
        assert t.minor_objects == []
        assert t.lighting_quirk == ""
        assert t.irrelevant_detail == ""
        assert t.provenance == {}

    def test_texture_policy_defaults(self):
        p = TexturePolicy()
        assert p.texture_strength == 2
        assert p.surprise_budget == 2
        assert p.irrelevance_quota == 1
        assert p.repetition_window == 10
        assert len(p.banned_patterns) > 0
        assert len(p.banned_symbols) > 0


# ── Seeded RNG stability ───────────────────────────────────────────────────

class TestSeedStability:
    def test_same_seed_same_result(self):
        policy = TexturePolicy(texture_strength=2)
        t1 = generate_scene_texture(
            scene_id="scene_001", room_id="Library", time_of_day="afternoon",
            site_type="security_institution", policy=policy,
        )
        t2 = generate_scene_texture(
            scene_id="scene_001", room_id="Library", time_of_day="afternoon",
            site_type="security_institution", policy=policy,
        )
        assert t1.ambient_sounds == t2.ambient_sounds
        assert t1.minor_objects == t2.minor_objects
        assert t1.irrelevant_detail == t2.irrelevant_detail

    def test_different_scene_id_may_differ(self):
        policy = TexturePolicy(texture_strength=2)
        t1 = generate_scene_texture(
            scene_id="scene_001", room_id="Library", time_of_day="afternoon",
            site_type="security_institution", policy=policy,
        )
        t2 = generate_scene_texture(
            scene_id="scene_099", room_id="Library", time_of_day="afternoon",
            site_type="security_institution", policy=policy,
        )
        # Different seeds → results should differ at least sometimes
        # (not guaranteed to always differ, but very likely)
        assert _make_seed("scene_001", "Library", "afternoon") != _make_seed("scene_099", "Library", "afternoon")

    def test_provenance_contains_seed(self):
        t = generate_scene_texture(
            scene_id="s1", room_id="room", time_of_day="morning",
            site_type="security_institution",
        )
        assert "seed" in t.provenance
        assert isinstance(t.provenance["seed"], int)


# ── Structural requirements ────────────────────────────────────────────────

class TestStructuralRequirements:
    def test_strength_2_has_irrelevant_detail(self):
        policy = TexturePolicy(texture_strength=2)
        t = generate_scene_texture(
            scene_id="s1", room_id="Interrogation Room", time_of_day="morning",
            site_type="security_institution", policy=policy,
        )
        assert t.irrelevant_detail, "irrelevant_detail must not be empty at strength 2"

    def test_strength_2_has_at_least_2_minor_objects(self):
        policy = TexturePolicy(texture_strength=2)
        t = generate_scene_texture(
            scene_id="s1", room_id="Security Office", time_of_day="afternoon",
            site_type="security_institution", policy=policy,
        )
        assert len(t.minor_objects) >= 2, (
            f"Expected >=2 minor_objects at strength 2, got {len(t.minor_objects)}"
        )

    def test_strength_1_returns_texture(self):
        policy = TexturePolicy(texture_strength=1)
        t = generate_scene_texture(
            scene_id="s1", room_id="room", time_of_day="morning",
            site_type="security_institution", policy=policy,
        )
        assert t.ambient_sounds

    def test_strength_0_returns_empty_texture(self):
        policy = TexturePolicy(texture_strength=0)
        t = generate_scene_texture(
            scene_id="s1", room_id="room", time_of_day="morning",
            site_type="security_institution", policy=policy,
        )
        assert t.ambient_sounds == []
        assert t.minor_objects == []
        assert t.irrelevant_detail == ""
        assert t.provenance.get("texture_strength") == 0

    def test_strength_3_has_more_objects(self):
        policy = TexturePolicy(texture_strength=3)
        t = generate_scene_texture(
            scene_id="s1", room_id="room", time_of_day="evening",
            site_type="retreat_compound", policy=policy,
        )
        assert len(t.minor_objects) >= 3

    def test_site_type_coastal(self):
        policy = TexturePolicy(texture_strength=2)
        t = generate_scene_texture(
            scene_id="s1", room_id="Sochi Dacha", time_of_day="morning",
            site_type="coastal_residence", policy=policy,
        )
        assert t.ambient_sounds
        assert t.minor_objects

    def test_all_site_types_work(self):
        site_types = [
            "security_institution", "coastal_residence", "retreat_compound",
            "operational_residence", "luxury_containment", "unknown",
        ]
        policy = TexturePolicy(texture_strength=2)
        for st in site_types:
            t = generate_scene_texture(
                scene_id="s1", room_id="room", time_of_day="afternoon",
                site_type=st, policy=policy,
            )
            assert t.irrelevant_detail, f"Missing irrelevant_detail for site_type={st}"


# ── Anti-repetition ────────────────────────────────────────────────────────

class TestAntiRepetition:
    def test_repetition_avoidance_consecutive_scenes(self, tmp_path):
        """Same irrelevant_detail should NOT appear in two consecutive scenes
        when texture_memory is active."""
        policy = TexturePolicy(texture_strength=2, repetition_window=10)

        mem1 = TextureMemory(tmp_path)
        t1 = generate_scene_texture(
            scene_id="scene_001", room_id="Library", time_of_day="morning",
            site_type="security_institution", policy=policy,
            texture_memory=mem1,
        )
        # Record t1 into memory
        mem1.record_texture(t1, "scene_001")
        mem1.save()

        # Second scene — use same memory
        mem2 = TextureMemory(tmp_path)
        t2 = generate_scene_texture(
            scene_id="scene_002", room_id="Library", time_of_day="morning",
            site_type="security_institution", policy=policy,
            texture_memory=mem2,
        )

        assert t1.irrelevant_detail != t2.irrelevant_detail, (
            "Same irrelevant_detail appeared in two consecutive scenes: "
            f"'{t1.irrelevant_detail}'"
        )

    def test_memory_records_and_loads(self, tmp_path):
        mem = TextureMemory(tmp_path)
        mem.record("ambient_sounds", "a door closing", "scene_001")
        mem.save()

        mem2 = TextureMemory(tmp_path)
        recent = mem2.get_recent("ambient_sounds", 5)
        assert "a door closing" in recent

    def test_memory_trim_at_50(self, tmp_path):
        mem = TextureMemory(tmp_path)
        for i in range(60):
            mem.record("ambient_sounds", f"sound {i}", f"scene_{i:03d}")
        assert len(mem._data["ambient_sounds"]) == 50


# ── Banned patterns ────────────────────────────────────────────────────────

class TestBannedPatterns:
    def test_passes_banned_clean_text(self):
        policy = TexturePolicy()
        assert _passes_banned("a lamp on the desk", policy) is True

    def test_passes_banned_catches_tension(self):
        policy = TexturePolicy()
        assert _passes_banned("the tension was palpable", policy) is False

    def test_passes_banned_catches_air_was_heavy(self):
        policy = TexturePolicy()
        assert _passes_banned("the air was heavy with meaning", policy) is False

    @pytest.mark.parametrize("text", [
        "the floor gave a squeaky chirp",
        "a broken latch on the cabinet",
        "one bent blind slat caught the light",
        "a dusty shelf by the door",
    ])
    def test_passes_banned_catches_control_breaking_texture(self, text):
        policy = TexturePolicy()
        assert _passes_banned(text, policy) is False

    def test_no_banned_items_in_generated_texture(self):
        policy = TexturePolicy(texture_strength=2)
        for i in range(5):
            t = generate_scene_texture(
                scene_id=f"s{i}", room_id="room", time_of_day="morning",
                site_type="security_institution", policy=policy,
            )
            # Forbidden words hits should be empty for well-formed pool items
            assert t.forbidden_words_hits == [], (
                f"Unexpected forbidden hits in scene {i}: {t.forbidden_words_hits}"
            )


# ── validate_texture ───────────────────────────────────────────────────────

class TestValidateTexture:
    def test_valid_texture_passes(self):
        policy = TexturePolicy(texture_strength=2)
        t = SceneTexture(
            ambient_sounds=["a door closing"],
            minor_objects=["a pen cap", "a paper cup"],
            irrelevant_detail="the chair wobbled when weight shifted right",
        )
        report = validate_texture(t, policy)
        assert report.passed, report.issues

    def test_empty_ambient_sounds_fails(self):
        policy = TexturePolicy(texture_strength=2)
        t = SceneTexture(
            ambient_sounds=[],
            minor_objects=["a pen cap"],
            irrelevant_detail="something",
        )
        report = validate_texture(t, policy)
        assert not report.passed
        assert any("ambient_sounds" in i for i in report.issues)

    def test_missing_irrelevant_detail_fails(self):
        policy = TexturePolicy(texture_strength=2, irrelevance_quota=1)
        t = SceneTexture(
            ambient_sounds=["a sound"],
            minor_objects=["an object", "another"],
            irrelevant_detail="",
        )
        report = validate_texture(t, policy)
        assert not report.passed
        assert any("irrelevant_detail" in i for i in report.issues)

    def test_banned_pattern_in_texture_fails(self):
        policy = TexturePolicy(texture_strength=2)
        t = SceneTexture(
            ambient_sounds=["tension in the air"],
            minor_objects=["a pen", "a book"],
            irrelevant_detail="something",
        )
        report = validate_texture(t, policy)
        assert not report.passed

    def test_strength_0_always_passes(self):
        policy = TexturePolicy(texture_strength=0)
        t = SceneTexture()
        report = validate_texture(t, policy)
        assert report.passed


# ── check_texture_inclusion ────────────────────────────────────────────────

class TestCheckTextureInclusion:
    def _make_texture(self):
        return SceneTexture(
            ambient_sounds=["a ventilation fan cycling on"],
            minor_objects=["a plastic pen cap on the floor"],
            micro_event="a fly landing on the table edge",
            irrelevant_detail="the clock on the wall ran two minutes fast",
        )

    def test_draft_with_all_items_passes(self):
        policy = TexturePolicy(texture_strength=2)
        texture = self._make_texture()
        draft = (
            "She sat down. The ventilation fan cycled on somewhere above. "
            "A plastic pen cap lay on the floor near the chair. "
            "A fly landed on the table edge and walked in a circle. "
            "The clock on the wall ran two minutes fast — she had noticed that the first day."
        )
        report = check_texture_inclusion(draft, texture, policy)
        assert report.passed, report.missing_texture_items

    def test_draft_missing_ambient_fails(self):
        policy = TexturePolicy(texture_strength=2)
        texture = self._make_texture()
        draft = (
            "She sat down. A pen cap lay on the floor. "
            "The clock ran two minutes fast."
        )
        report = check_texture_inclusion(draft, texture, policy)
        assert not report.passed
        assert any("ambient" in m for m in report.missing_texture_items)

    def test_draft_missing_irrelevant_detail_fails(self):
        policy = TexturePolicy(texture_strength=2)
        texture = self._make_texture()
        draft = (
            "The ventilation fan cycled on. A pen cap sat on the floor. "
            "A fly landed on the table."
        )
        report = check_texture_inclusion(draft, texture, policy)
        assert not report.passed
        assert any("irrelevant_detail" in m for m in report.missing_texture_items)

    def test_strength_0_always_passes(self):
        policy = TexturePolicy(texture_strength=0)
        texture = self._make_texture()
        report = check_texture_inclusion("empty draft", texture, policy)
        assert report.passed

    def test_empty_draft_fails(self):
        policy = TexturePolicy(texture_strength=2)
        texture = self._make_texture()
        report = check_texture_inclusion("", texture, policy)
        assert not report.passed


# ── keyword overlap ────────────────────────────────────────────────────────

class TestKeywordOverlap:
    def test_identical_strings(self):
        score = _keyword_overlap("a ventilation fan cycling on", "a ventilation fan cycling on")
        assert score == 1.0

    def test_no_overlap(self):
        score = _keyword_overlap("ventilation fan hum", "quiet sofa table lamp")
        assert score == 0.0

    def test_partial_overlap(self):
        # "ventilation", "cycling", "desk" vs "humming", "ventilation", "system"
        # share only "ventilation" → score = 1/min(3,3) < 1
        score = _keyword_overlap(
            "a ventilation fan cycling desk",
            "a humming ventilation system pipe",
        )
        assert 0 < score < 1

    def test_short_words_ignored(self):
        # "a", "on", "the" are <4 chars and shouldn't count
        score = _keyword_overlap("a on the", "a on the")
        assert score == 0.0  # no words >=4 chars, returns 0.0


# ── _text_contains_item ────────────────────────────────────────────────────

class TestTextContainsItem:
    def test_direct_match(self):
        assert _text_contains_item(
            "The ventilation fan cycled on above her.",
            "ventilation fan cycling on",
        )

    def test_paraphrase_match(self):
        # Enough shared 4-char+ words to clear the 0.45 threshold:
        # item: "clock", "wall", "minutes", "fast" → 4 words
        # draft: "clock", "wall", "minutes" → 3/4 = 0.75 >= 0.45
        assert _text_contains_item(
            "She glanced at the clock on the wall. Several minutes fast.",
            "the clock on the wall ran two minutes fast",
        )

    def test_no_match(self):
        assert not _text_contains_item(
            "She walked across the room.",
            "a plastic pen cap on the floor near the leg of a chair",
        )

    def test_empty_item_always_true(self):
        assert _text_contains_item("any text", "")


# ── build_required_texture_items ──────────────────────────────────────────

class TestBuildRequiredItems:
    def test_returns_all_non_empty_fields(self):
        t = SceneTexture(
            ambient_sounds=["sound one", "sound two"],
            minor_objects=["object a"],
            micro_event="something happened",
            irrelevant_detail="irrelevant thing",
        )
        items = build_required_texture_items(t)
        assert "sound one" in items
        assert "sound two" in items
        assert "object a" in items
        assert "something happened" in items
        assert "irrelevant thing" in items

    def test_empty_fields_not_included(self):
        t = SceneTexture(
            ambient_sounds=["one sound"],
            minor_objects=["one object"],
            micro_event="",
            irrelevant_detail="",
        )
        items = build_required_texture_items(t)
        assert "" not in items


# ── infer_site_type ────────────────────────────────────────────────────────

class TestInferSiteType:
    def test_security_institution(self):
        assert infer_site_type("Security Facility Block C") == "security_institution"
        assert infer_site_type("Interrogation Room 3") == "security_institution"

    def test_coastal_residence(self):
        assert infer_site_type("Sochi Dacha — Main Lounge") == "coastal_residence"
        assert infer_site_type("Bocharov Ruchey Beach Wing") == "coastal_residence"

    def test_retreat_compound(self):
        assert infer_site_type("Valdai Compound — Conference Room") == "retreat_compound"

    def test_operational_residence(self):
        assert infer_site_type("Kremlin Office") == "operational_residence"
        assert infer_site_type("Novo-Ogaryovo Residence") == "operational_residence"

    def test_luxury_containment(self):
        assert infer_site_type("Hotel Suite 12") == "luxury_containment"

    def test_high_authority_profiles(self):
        assert infer_site_type("State Private Office") == "putin_controlled_space"
        assert infer_site_type("Assigned Suite 7") == "controlled_captivity"

    def test_unknown_fallback(self):
        assert infer_site_type("Some Random Place") == "unknown"


# ── Location YAML loading ──────────────────────────────────────────────────

class TestLoadLocationYaml:
    def test_loads_existing_yaml(self, tmp_path):
        loc_dir = tmp_path / "lore" / "locations"
        loc_dir.mkdir(parents=True)
        data = {
            "name": "Valdai Compound",
            "texture_pools": {
                "ambient_sounds": ["a specific compound sound"],
            },
        }
        (loc_dir / "valdai_compound.yaml").write_text(
            yaml.dump(data), encoding="utf-8"
        )
        result = load_location_yaml("Valdai Compound", tmp_path)
        assert result is not None
        assert "texture_pools" in result

    def test_returns_none_for_missing(self, tmp_path):
        result = load_location_yaml("Nonexistent Place", tmp_path)
        assert result is None

    def test_location_yaml_pools_used_in_generation(self, tmp_path):
        loc_dir = tmp_path / "lore" / "locations"
        loc_dir.mkdir(parents=True)
        unique_sound = "a totally unique custom sound for this location"
        data = {
            "texture_pools": {
                "ambient_sounds": [unique_sound],
            },
        }
        (loc_dir / "special_room.yaml").write_text(yaml.dump(data), encoding="utf-8")

        policy = TexturePolicy(texture_strength=2, surprise_budget=10)
        location_yaml = load_location_yaml("Special Room", tmp_path)
        # Generate multiple times to catch the custom item
        found = False
        for i in range(10):
            t = generate_scene_texture(
                scene_id=f"s{i}",
                room_id="Special Room",
                time_of_day="morning",
                site_type="security_institution",
                location_yaml=location_yaml,
                policy=policy,
            )
            if unique_sound in t.ambient_sounds:
                found = True
                break
        assert found, "Location-specific pool item never appeared in texture"


# ── TextureMemory persistence ──────────────────────────────────────────────

class TestTextureMemory:
    def test_record_and_retrieve(self, tmp_path):
        mem = TextureMemory(tmp_path)
        mem.record("ambient_sounds", "a fan cycling", "scene_001")
        assert "a fan cycling" in mem.get_recent("ambient_sounds", 10)

    def test_persist_and_reload(self, tmp_path):
        mem = TextureMemory(tmp_path)
        mem.record("minor_objects", "a pen cap on the floor", "scene_001")
        mem.save()

        mem2 = TextureMemory(tmp_path)
        recent = mem2.get_recent("minor_objects", 10)
        assert "a pen cap on the floor" in recent

    def test_record_texture_records_all_fields(self, tmp_path):
        mem = TextureMemory(tmp_path)
        t = SceneTexture(
            ambient_sounds=["a hum"],
            minor_objects=["a mug"],
            micro_event="a fly walked in a circle",
            irrelevant_detail="the chair wobbled",
            lighting_quirk="one bulb flickering",
            smell_or_air="stale coffee",
        )
        mem.record_texture(t, "scene_001")

        assert "a hum" in mem.get_recent("ambient_sounds", 5)
        assert "a mug" in mem.get_recent("minor_objects", 5)
        assert "a fly walked in a circle" in mem.get_recent("micro_events", 5)
        assert "the chair wobbled" in mem.get_recent("irrelevant_details", 5)

    def test_window_filtering(self, tmp_path):
        mem = TextureMemory(tmp_path)
        for i in range(15):
            mem.record("ambient_sounds", f"sound {i}", f"scene_{i:03d}")
        # Window of 5 should only return last 5
        recent = mem.get_recent("ambient_sounds", 5)
        assert len(recent) == 5
        assert "sound 14" in recent
        assert "sound 0" not in recent

    def test_invalid_json_handled_gracefully(self, tmp_path):
        mem_file = tmp_path / ".texture_memory.json"
        mem_file.write_text("NOT JSON", encoding="utf-8")
        # Should not raise
        mem = TextureMemory(tmp_path)
        assert mem.get_recent("ambient_sounds", 5) == []


# ── Pipeline integration (mocked LLM) ─────────────────────────────────────

class TestPipelineIntegration:
    def _setup_workspace(self, tmp_path: Path) -> tuple[Path, Path]:
        ws = tmp_path / "workspace"
        ws.mkdir()
        (ws / "lore").mkdir()
        (ws / "scenes").mkdir()
        (ws / "outputs").mkdir()

        state = {
            "location_current": "Security Facility",
            "time_of_day": "afternoon",
            "date_or_day_count": "Day 3",
            "elapsed_time_since_last_scene": "1 hour",
            "who_present": ["Alice"],
        }
        (ws / "state.yaml").write_text(yaml.dump(state), encoding="utf-8")
        (ws / "style_rules.yaml").write_text(
            yaml.dump({"hard_rules": {}, "soft_preferences": {}}), encoding="utf-8"
        )
        (ws / "banned_phrases.yaml").write_text(
            yaml.dump({"banned_regex": [], "warn_regex": []}), encoding="utf-8"
        )

        scene_path = ws / "scenes" / "test_scene.md"
        scene_path.write_text(
            "# Test Scene\n\nAlice entered the room and sat down.",
            encoding="utf-8",
        )
        return ws, scene_path

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_draft_scene_with_texture_returns_texture(
        self, mock_settings, mock_get_provider, tmp_path
    ):
        ws, scene_path = self._setup_workspace(tmp_path)
        mock_settings.workspace_root = ws
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        # Return draft that includes some texture keywords so inclusion passes
        mock_provider.generate.return_value = (
            "Alice sat down. The ventilation fan cycled on. "
            "A pen cap sat on the floor. "
            "The clock ran two minutes fast. "
            "She noticed the rubber foot on the chair leg had worn away."
        )
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene

        policy = TexturePolicy(texture_strength=2)
        result = draft_scene(scene_path, ws, use_lore=False, texture_policy=policy)

        assert "draft_text" in result
        assert "texture" in result
        assert result["texture"] is not None
        assert isinstance(result["texture"], SceneTexture)

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_draft_scene_texture_off_returns_none_texture(
        self, mock_settings, mock_get_provider, tmp_path
    ):
        ws, scene_path = self._setup_workspace(tmp_path)
        mock_settings.workspace_root = ws
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        mock_provider = MagicMock()
        mock_provider.generate.return_value = "Alice sat in the room."
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene

        policy = TexturePolicy(texture_strength=0)
        result = draft_scene(scene_path, ws, use_lore=False, texture_policy=policy)

        assert result["texture"] is None

    @patch("harness.pipelines.draft.get_provider")
    @patch("harness.config.settings")
    def test_draft_scene_texture_inclusion_triggers_repair(
        self, mock_settings, mock_get_provider, tmp_path
    ):
        """If draft doesn't mention texture items, repair pass should be called."""
        ws, scene_path = self._setup_workspace(tmp_path)
        mock_settings.workspace_root = ws
        mock_settings.max_tokens = 1000
        mock_settings.provider = "anthropic"
        mock_settings.anthropic_api_key = "test"
        mock_settings.openai_api_key = ""
        mock_settings.model_name = "claude-3"

        call_count = [0]

        def fake_generate(user_msg, **kwargs):
            call_count[0] += 1
            if call_count[0] == 1:
                # First call: draft with NO texture items → triggers repair
                return "Alice walked in. Nothing notable. She stood still."
            else:
                # Repair call: includes texture items
                return (
                    "Alice walked in. The ventilation fan cycled on. "
                    "A pen cap lay on the floor. "
                    "The clock ran two minutes fast."
                )

        mock_provider = MagicMock()
        mock_provider.generate.side_effect = fake_generate
        mock_get_provider.return_value = mock_provider

        from harness.pipelines.draft import draft_scene

        policy = TexturePolicy(texture_strength=2)
        result = draft_scene(scene_path, ws, use_lore=False, texture_policy=policy)

        # The repair pass should have been triggered
        assert call_count[0] >= 2, "Repair loop was not triggered for missing texture"
        assert "draft_text" in result


# ── Entropy governor / environmental plausibility filter ───────────────────

class TestEntropyGovernor:
    def test_low_entropy_profile_rejects_failure_details(self):
        location_yaml = {
            "environment_control": {
                "cleanliness": 0.95,
                "maintenance_level": 0.98,
                "unpredictability": 0.05,
                "access_control": 0.99,
                "personalization": 0.60,
            },
            "owner_tolerance": {
                "imperfection_tolerance": 0.02,
                "noise_tolerance": 0.05,
                "intrusion_tolerance": 0.01,
            },
        }

        t = generate_scene_texture(
            scene_id="entropy_suite_1",
            room_id="Private Reception Suite",
            time_of_day="night",
            site_type="security_institution",
            location_yaml=location_yaml,
            policy=TexturePolicy(texture_strength=2, surprise_budget=10),
        )

        all_text = " ".join(
            t.ambient_sounds
            + t.minor_objects
            + [t.lighting_quirk, t.smell_or_air, t.micro_event, t.irrelevant_detail]
        ).lower()
        forbidden_markers = [
            "flicker",
            "buzz",
            "moth",
            "water stain",
            "housekeeping",
            "wobbl",
            "mismatched",
            "burned out",
        ]
        assert not any(m in all_text for m in forbidden_markers)

    def test_low_entropy_profile_can_fallback_to_controlled_replacement(self):
        location_yaml = {
            "environment_control": {
                "cleanliness": 0.99,
                "maintenance_level": 0.99,
                "unpredictability": 0.01,
                "access_control": 0.99,
                "personalization": 0.40,
            },
            "owner_tolerance": {
                "imperfection_tolerance": 0.0,
                "noise_tolerance": 0.0,
                "intrusion_tolerance": 0.0,
            },
            "texture_pools": {
                "ambient_sounds": ["a car alarm activating briefly outside and stopping"],
                "lighting_quirks": ["one ceiling fixture flickering every few minutes"],
            },
        }

        t = generate_scene_texture(
            scene_id="entropy_suite_2",
            room_id="Private Reception Suite",
            time_of_day="night",
            site_type="security_institution",
            location_yaml=location_yaml,
            policy=TexturePolicy(texture_strength=2),
        )

        assert all("car alarm" not in s.lower() for s in t.ambient_sounds)
        assert "flicker" not in t.lighting_quirk.lower()


    def test_low_unpredictability_rejects_high_entropy_even_without_full_low_entropy_profile(self):
        location_yaml = {
            "environment_control": {
                "cleanliness": 0.45,
                "maintenance_level": 0.40,
                "unpredictability": 0.10,
                "access_control": 0.40,
                "personalization": 0.60,
            },
            "owner_tolerance": {
                "imperfection_tolerance": 0.80,
                "noise_tolerance": 0.80,
                "intrusion_tolerance": 0.80,
            },
            "texture_pools": {
                "lighting_quirks": ["one ceiling fixture flickering every few minutes"],
            },
        }

        t = generate_scene_texture(
            scene_id="entropy_suite_4",
            room_id="Holding Room",
            time_of_day="morning",
            site_type="security_institution",
            location_yaml=location_yaml,
            policy=TexturePolicy(texture_strength=2),
        )

        assert "flicker" not in t.lighting_quirk.lower()

    def test_high_entropy_profile_does_not_apply_filter(self):
        location_yaml = {
            "environment_control": {
                "cleanliness": 0.45,
                "maintenance_level": 0.40,
                "unpredictability": 0.70,
                "access_control": 0.40,
                "personalization": 0.60,
            },
            "owner_tolerance": {
                "imperfection_tolerance": 0.80,
                "noise_tolerance": 0.80,
                "intrusion_tolerance": 0.80,
            },
            "texture_pools": {
                "lighting_quirks": ["one ceiling fixture flickering every few minutes"],
            },
        }

        t = generate_scene_texture(
            scene_id="entropy_suite_3",
            room_id="Holding Room",
            time_of_day="morning",
            site_type="security_institution",
            location_yaml=location_yaml,
            policy=TexturePolicy(texture_strength=2),
        )

        assert "flicker" in t.lighting_quirk.lower()
