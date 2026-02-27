from pathlib import Path

import yaml


def test_produce_gold_returns_expected_bundle(monkeypatch, tmp_path: Path):
    from harness.pipelines import quality as quality_pipeline

    workspace = tmp_path / "workspace"
    (workspace / "quality").mkdir(parents=True)
    (workspace / "lore").mkdir(parents=True)
    (workspace / "lore" / "note.txt").write_text("Valdai room protocol and security corridor", encoding="utf-8")

    (workspace / "state.yaml").write_text(
        yaml.safe_dump(
            {
                "location_current": "Valdai Holding Corridor",
                "time_of_day": "night",
                "date_or_day_count": "Day 3",
                "elapsed_time_since_last_scene": "5 minutes",
                "who_present": ["Phoenix", "Him"],
            }
        ),
        encoding="utf-8",
    )

    (workspace / "banned_phrases.yaml").write_text("banned_regex: []\nwarn_regex: []\n", encoding="utf-8")
    (workspace / "quality" / "voice_bank.yaml").write_text(
        yaml.safe_dump({"voice_bank": [{"id": "vx_1", "title": "Test", "tags": ["procedural"], "text": "procedural stillness"}]}),
        encoding="utf-8",
    )
    (workspace / "quality" / "judge_rubric.yaml").write_text(
        yaml.safe_dump({"weights": {"voice_match": 0.4, "character_integrity": 0.3, "environment_plausibility": 0.2, "plan_adherence": 0.1}, "minimum_composite": 7.5}),
        encoding="utf-8",
    )
    (workspace / "quality" / "voice_warnings.yaml").write_text(yaml.safe_dump({"voice_warnings": []}), encoding="utf-8")
    (workspace / "quality" / "texture_profiles.yaml").write_text(yaml.safe_dump({"profiles": {}}), encoding="utf-8")

    scene_path = workspace / "scenes" / "s1.md"
    scene_path.parent.mkdir(parents=True)
    scene_path.write_text("# Scene\n\nHe sets the folder down.", encoding="utf-8")

    class _FakeBehavior:
        required_beats = ["Show controlled movement once."]

        def model_dump(self):
            return {"required_beats": self.required_beats}

    class _FakeTrajectory:
        unsaid_track = []
        phase = type("Phase", (), {"current_phase": "containment"})()
        required_misread_next_scene = None

    monkeypatch.setattr(quality_pipeline, "load_trajectory_state", lambda *_args, **_kwargs: _FakeTrajectory())
    monkeypatch.setattr(quality_pipeline, "compile_behavior_constraints", lambda *_args, **_kwargs: _FakeBehavior())
    monkeypatch.setattr(quality_pipeline, "draft_scene", lambda *_args, **_kwargs: {"draft_text": "He sets the folder down and watches the door."})

    result = quality_pipeline.produce_gold(scene_path, workspace, mode="STANDARD")

    assert "text" in result
    assert "plan" in result
    assert "judge" in result
    assert "bundle" in result
    assert isinstance(result["bundle"].get("voice_hits"), list)
