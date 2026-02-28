from __future__ import annotations

from pathlib import Path

import streamlit as st
import yaml

from harness.critic.models import SimulatorConfig
from harness.lint.rules import load_banned_phrases
from harness.lint.style import lint_style
from harness.pipelines.draft import draft_scene, draft_summary, load_continuity_ledger
from harness.pipelines.revise import revise_draft
from harness.pipelines.simulate import simulate_scene
from harness.pipelines.quality import produce_gold
from harness.scene_texture import generate_scene_texture, infer_site_type, load_location_yaml
from ui.layout import (
    add_version,
    build_texture_policy,
    create_scene,
    current_scene_path,
    list_scenes,
    load_scene_setup,
    load_scene_text,
    run_action,
    save_scene_setup,
    save_scene_text,
    scene_dir,
    scene_setup_path,
    workspace_root,
)
from ui.session_state import narrative_value, set_narrative_value, ui_value

SCENE_SETUP_HINT_KEYS = {
    "date_or_day_count",
    "location_current",
    "time_of_day",
    "who_present",
    "scene_goal",
    "tone",
    "constraints",
}

DEFAULT_LOCATION_OPTIONS = ["Valdai Residence", "Kremlin", "Moscow Apartment", "Unknown"]
TIME_OF_DAY_OPTIONS = [
    "Early morning",
    "Morning",
    "Late morning",
    "Early afternoon",
    "Afternoon",
    "Late afternoon",
    "Evening",
    "Late evening",
    "Night",
    "Late night",
    "Dawn",
]


def _sync_editor_to_narrative() -> None:
    set_narrative_value("draft_text", st.session_state.get("draft_text", ""))


def _sync_scene_setup_yaml() -> None:
    set_narrative_value("scene_setup_yaml", st.session_state.get("scene_setup_yaml", ""))


def _as_setup_dict(payload: str) -> dict | None:
    try:
        parsed = yaml.safe_load(payload)
    except yaml.YAMLError:
        return None
    if not isinstance(parsed, dict):
        return None
    if not set(parsed).intersection(SCENE_SETUP_HINT_KEYS):
        return None
    return parsed


def _looks_like_context_comment(payload: str) -> bool:
    stripped = payload.lstrip()
    return stripped.startswith("<!--") and "CURRENT STATE" in stripped.upper()


def _classify_loaded_content(payload: str) -> str:
    if _as_setup_dict(payload) is not None:
        return "setup"
    if _looks_like_context_comment(payload):
        return "context"
    return "prose"


def _setup_yaml_from_dict(scene_setup: dict) -> str:
    return yaml.safe_dump(scene_setup, allow_unicode=True, sort_keys=False).strip()


def _normalize_setup(scene_setup: dict | None) -> dict:
    if not isinstance(scene_setup, dict):
        return {}
    normalized = dict(scene_setup)
    who_present = normalized.get("who_present", [])
    if isinstance(who_present, str):
        normalized["who_present"] = [name.strip() for name in who_present.split(",") if name.strip()]
    elif not isinstance(who_present, list):
        normalized["who_present"] = []
    return normalized


def _default_setup_from_ledger() -> dict:
    ledger = load_continuity_ledger(workspace_root() / "state.yaml")
    return {
        "location_current": ledger.location_current,
        "time_of_day": ledger.time_of_day,
        "date_or_day_count": ledger.date_or_day_count,
        "who_present": ledger.who_present,
        "scene_goal": ledger.scene_goal,
        "tone": "",
        "constraints": "",
    }


def _set_scene_setup(scene_setup: dict) -> None:
    normalized = _normalize_setup(scene_setup)
    set_narrative_value("scene_setup", normalized)
    set_narrative_value("scene_setup_yaml", _setup_yaml_from_dict(normalized))
    set_narrative_value("context_cards", normalized)


def _ingest_non_prose(payload: str, kind: str) -> None:
    if kind == "setup":
        setup = _as_setup_dict(payload)
        if setup:
            _set_scene_setup(setup)
            set_narrative_value("context_cards", setup)
    elif kind == "context":
        note = payload.strip()
        set_narrative_value("loaded_context_note", note)
        set_narrative_value("context_cards", {"Current Context": note[:1200]})


def _load_locations_from_world() -> list[str]:
    locations_path = workspace_root() / "world" / "locations.yaml"
    if not locations_path.exists():
        return []
    try:
        parsed = yaml.safe_load(locations_path.read_text(encoding="utf-8", errors="replace"))
    except yaml.YAMLError:
        return []

    def _extract(payload) -> list[str]:
        values: list[str] = []
        if isinstance(payload, str):
            cleaned = payload.strip()
            if cleaned:
                values.append(cleaned)
        elif isinstance(payload, list):
            for item in payload:
                values.extend(_extract(item))
        elif isinstance(payload, dict):
            for key in ("name", "location", "title"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    values.append(value.strip())
            for value in payload.values():
                values.extend(_extract(value))
        return values

    deduped: list[str] = []
    for location in _extract(parsed):
        if location not in deduped:
            deduped.append(location)
    return deduped


def _load_locations_from_lore_directory() -> list[str]:
    locations_dir = workspace_root() / "lore" / "locations"
    if not locations_dir.exists():
        return []

    locations: list[str] = []
    for path in sorted(locations_dir.glob("*.txt")):
        candidate = path.stem.replace("_", " ").replace("-", " ").strip()
        if not candidate:
            continue
        normalized = " ".join(word.capitalize() for word in candidate.split())
        if normalized not in locations:
            locations.append(normalized)
    return locations


def _locations_from_existing_scenes() -> list[str]:
    locations: list[str] = []
    for path in list_scenes():
        setup = load_scene_setup(path)
        if not setup:
            setup = _as_setup_dict(load_scene_text(path)) or {}
        location = str(setup.get("location_current", "")).strip() if isinstance(setup, dict) else ""
        if location and location not in locations:
            locations.append(location)
    return locations


def _location_options() -> list[str]:
    options = (
        _load_locations_from_world()
        or _load_locations_from_lore_directory()
        or _locations_from_existing_scenes()
        or DEFAULT_LOCATION_OPTIONS
    )
    if "Custom" not in options:
        options = [*options, "Custom"]
    return options


def _load_selected_scene() -> None:
    path = current_scene_path()
    if not path:
        return

    setup = load_scene_setup(path)
    if setup:
        _set_scene_setup(setup)
    else:
        _set_scene_setup(_default_setup_from_ledger())

    loaded_text = load_scene_text(path)
    kind = _classify_loaded_content(loaded_text)
    set_narrative_value("loaded_scene_kind", kind)

    if kind == "prose":
        set_narrative_value("draft_text", loaded_text)
        set_narrative_value("context_cards", _normalize_setup(narrative_value("scene_setup", {})))
        set_narrative_value("load_scene_feedback", {"setup": True, "context": True, "prose": True})
        return

    _ingest_non_prose(loaded_text, kind)
    set_narrative_value("load_scene_feedback", {"setup": True, "context": True, "prose": False})


def _result_text(result: dict | None) -> str:
    if not isinstance(result, dict):
        return ""
    return str(result.get("text") or result.get("draft_text") or result.get("revised_text") or "")


def _apply_pending_draft_text_update() -> None:
    pending = narrative_value("pending_draft_text")
    if pending is not None:
        set_narrative_value("pending_draft_text", None)
        set_narrative_value("draft_text", pending)


def _queue_draft_text_update(text: str) -> None:
    set_narrative_value("pending_draft_text", text)
    st.rerun()


def _save_draft(scene_path: Path, text: str) -> None:
    kind = _classify_loaded_content(text)
    if kind != "prose":
        _ingest_non_prose(text, kind)
        set_narrative_value("loaded_scene_kind", kind)
        st.toast("Non-prose output routed to setup/context. Draft file was not overwritten.", icon="⚠️")
        return
    save_scene_text(scene_path, text)
    st.toast("Draft saved", icon="✅")


def _render_context_card(label: str, value: str) -> None:
    st.markdown(
        f"""
        <div class='context-panel'>
          <div class='context-title'>{label}</div>
          <div>{value or '—'}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render() -> None:
    _apply_pending_draft_text_update()
    with st.expander("How to use the Writing Surface"):
        st.markdown(
            """
1. Select a scene on the left.
2. Click Load Scene.
3. Edit or write prose in the center.
4. Adjust controls on the right.
5. Use Draft Scene to generate.
"""
        )

    scenes = list_scenes()
    if scenes and not narrative_value("selected_scene"):
        set_narrative_value("selected_scene", scenes[0].name)
        _load_selected_scene()

    col_left, col_main, col_right = st.columns([1.2, 2.6, 1.5], gap="large")

    with col_left:
        st.subheader("Draft Registry", help="Choose which scene draft to work on.")
        query = st.text_input("Search", key="write_scene_search", help="Type part of a scene name to filter the list.")
        scene_names = [p.name for p in scenes if query.lower() in p.name.lower()]
        selected = ""
        if scene_names:
            current_selection = narrative_value("selected_scene", "")
            if current_selection not in scene_names:
                current_selection = scene_names[0]
            selected = st.selectbox("Scenes", options=scene_names, index=scene_names.index(current_selection), key="write_scene_selector")
            set_narrative_value("selected_scene", selected)

        if selected and st.button(
            "Load scene",
            use_container_width=True,
            key="write_load_scene",
            help="Load this scene's setup and prose into the editor.",
        ):
            _load_selected_scene()

        load_feedback = narrative_value("load_scene_feedback", {})
        if isinstance(load_feedback, dict) and load_feedback:
            st.success("Scene loaded")
            st.caption("Loaded components:")
            st.caption(f"- Setup {'✓' if load_feedback.get('setup') else '✗'}")
            st.caption(f"- Context {'✓' if load_feedback.get('context') else '✗'}")
            prose_status = "✓ (inserted into Draft editor)" if load_feedback.get("prose") else "✗ (none found)"
            st.caption(f"- Prose {prose_status}")
            if not load_feedback.get("prose"):
                st.info(
                    "This scene doesn’t have prose yet. You can start writing here or click Draft Scene to generate one."
                )

        new_name = st.text_input("New scene name", key="write_new_scene_name")
        c1, c2 = st.columns(2)
        if c1.button(
            "Create",
            use_container_width=True,
            key="write_create_scene",
            help="Create a new empty scene using the provided name.",
        ) and new_name.strip():
            path = create_scene(new_name)
            set_narrative_value("selected_scene", path.name)
            set_narrative_value("draft_text", "")
            set_narrative_value("loaded_scene_kind", "prose")
            _set_scene_setup(_default_setup_from_ledger())
            st.toast("Scene created", icon="✅")
            st.rerun()
        if c2.button(
            "Duplicate",
            use_container_width=True,
            key="write_duplicate_scene",
            help="Create a copy of the selected scene and its setup.",
        ) and selected:
            source = scene_dir() / selected
            dupe = create_scene(f"{Path(selected).stem}_copy")
            save_scene_text(dupe, source.read_text(encoding="utf-8", errors="replace"))
            setup = load_scene_setup(source)
            if setup:
                save_scene_setup(dupe, setup)
            st.toast("Scene duplicated", icon="✅")
            st.rerun()

        rename = st.text_input("Rename selected", key="write_rename_scene")
        if st.button("Rename", use_container_width=True, key="write_rename_action") and selected and rename.strip():
            target = scene_dir() / selected
            renamed = scene_dir() / f"{rename.strip().replace(' ', '_')}{target.suffix}"
            if target != renamed:
                target.rename(renamed)
                setup_source = scene_setup_path(target)
                setup_target = scene_setup_path(renamed)
                if setup_source.exists():
                    setup_source.rename(setup_target)
            set_narrative_value("selected_scene", renamed.name)
            st.toast("Scene renamed", icon="✅")
            st.rerun()

        confirm_delete = st.checkbox("Confirm delete", key="write_confirm_delete")
        if st.button("Delete", use_container_width=True, type="secondary", key="write_delete_scene") and selected and confirm_delete:
            scene_file = scene_dir() / selected
            scene_file.unlink(missing_ok=True)
            scene_setup_path(scene_file).unlink(missing_ok=True)
            set_narrative_value("selected_scene", "")
            st.toast("Scene deleted", icon="✅")
            st.rerun()

    with col_main:
        st.subheader("Draft", help="Write your scene prose here.")
        st.caption("Scene Setup — saved per scene. Use Save Setup to persist.")

        setup = _normalize_setup(narrative_value("scene_setup", {}) or _default_setup_from_ledger())
        r1, r2, r3, r4 = st.columns(4)
        location_options = _location_options()
        current_location = str(setup.get("location_current", "")).strip()
        location_choice = current_location if current_location in location_options else "Custom"
        if location_choice not in location_options:
            location_choice = location_options[0]
        selected_location = r1.selectbox(
            "Location",
            options=location_options,
            index=location_options.index(location_choice),
            key="write_location_select",
            help="Where the scene happens",
        )
        custom_location = r1.text_input("Custom location", value=current_location if location_choice == "Custom" else "", key="write_location_custom")
        setup["location_current"] = selected_location if selected_location != "Custom" else custom_location.strip()

        current_time = str(setup.get("time_of_day", "")).strip()
        time_options = [*TIME_OF_DAY_OPTIONS, "Custom"]
        time_choice = current_time if current_time in time_options else "Custom"
        selected_time = r2.selectbox(
            "Time",
            options=time_options,
            index=time_options.index(time_choice),
            key="write_time_select",
            help="Time of day",
        )
        custom_time = r2.text_input("Custom time", value=current_time if time_choice == "Custom" else "", key="write_time_custom")
        setup["time_of_day"] = selected_time if selected_time != "Custom" else custom_time.strip()

        setup["who_present"] = [
            name.strip()
            for name in r3.text_input(
                "Present",
                value=", ".join(setup.get("who_present", [])),
                key="write_present",
                help="Characters in the scene",
            ).split(",")
            if name.strip()
        ]
        setup["scene_goal"] = r4.text_input(
            "Goal",
            value=str(setup.get("scene_goal", "")),
            key="write_goal",
            help="What the scene needs to accomplish",
        )
        setup["tone"] = st.text_input(
            "Tone",
            value=str(setup.get("tone", "")),
            key="write_tone",
            help="The intended emotional or stylistic tone for this draft.",
        )
        setup["constraints"] = st.text_area(
            "Constraints",
            value=str(setup.get("constraints", "")),
            key="write_constraints",
            help="Any must-follow constraints for this draft.",
        )
        _set_scene_setup(setup)

        st.text_area(
            "Draft",
            key="draft_text",
            height=520,
            on_change=_sync_editor_to_narrative,
            help="Write prose only. Setup and context are shown in separate panels.",
        )

        with st.expander("Scene Setup", expanded=False):
            st.caption("Structured setup for this scene. Optional to edit directly.")
            st.text_area("Scene Setup", key="scene_setup_yaml", height=220, on_change=_sync_scene_setup_yaml)
            if st.button("Apply setup edits", key="write_apply_setup_yaml"):
                parsed = _as_setup_dict(narrative_value("scene_setup_yaml", ""))
                if parsed is None:
                    st.warning("Could not parse setup. Please use scene setup keys and valid structured format.")
                else:
                    _set_scene_setup(parsed)
                    st.toast("Setup updated", icon="✅")

            selected_path = current_scene_path()
            if selected_path and narrative_value("loaded_scene_kind") == "setup":
                st.info("This scene file currently contains setup data, not prose.")
                if st.button("Convert to setup file", key="write_convert_setup"):
                    parsed = _as_setup_dict(load_scene_text(selected_path))
                    if parsed is None:
                        st.warning("Couldn't convert because setup parsing failed.")
                    else:
                        save_scene_setup(selected_path, parsed)
                        save_scene_text(selected_path, "")
                        _set_scene_setup(parsed)
                        set_narrative_value("loaded_scene_kind", "setup")
                        st.toast("Converted: setup moved to sidecar file. Scene draft cleared.", icon="✅")
                        st.rerun()

        with st.expander("Version snapshots", expanded=False):
            for idx, version in enumerate(reversed(narrative_value("versions", [])[-12:]), 1):
                st.caption(f"{idx}. {version['timestamp']} — {version['label']}")
                st.code(version["text"][:800])

    with col_right:
        st.subheader("Writing Controls", help="Writing actions and tools.")
        st.checkbox("Writing Simulator", key="qs_enabled", help="Toggle simulator planning and judging before final output.")
        st.selectbox("Mode", ["FAST", "STANDARD", "HARDCORE"], key="qs_mode", help="Choose generation intensity and strictness level.")
        st.checkbox("Atmosphere", key="texture_enabled", help="Add environmental detail suggestions to generated prose.")
        st.slider("Detail level", 0, 3, key="texture_strength")
        st.slider("Randomness", 0, 5, key="texture_surprise")

        if st.button("Preview atmosphere notes", use_container_width=True, key="write_inject_texture"):
            ledger = load_continuity_ledger(workspace_root() / "state.yaml")
            location = setup.get("location_current") or ledger.location_current
            location_yaml = load_location_yaml(str(location), workspace_root())
            site_type = str(location_yaml.get("site_type")) if isinstance(location_yaml, dict) and location_yaml.get("site_type") else infer_site_type(str(location))
            texture = generate_scene_texture(
                scene_id=narrative_value("selected_scene", "preview"),
                room_id=str(location),
                time_of_day=str(setup.get("time_of_day") or ledger.time_of_day),
                site_type=site_type,
                location_yaml=location_yaml,
                policy=build_texture_policy(),
            )
            st.caption(f"Atmosphere profile: {site_type}")
            st.write(texture)

        with st.expander("Show reasoning", expanded=False):
            st.caption(f"Loaded lane: {narrative_value('loaded_scene_kind', 'unknown')}")
            if narrative_value("qs_last_plan"):
                st.write({"plan": narrative_value("qs_last_plan")})
            if narrative_value("qs_last_judge"):
                st.write({"judge": narrative_value("qs_last_judge")})
            if narrative_value("qs_last_bundle"):
                st.write({"applied_constraints": narrative_value("qs_last_bundle")})

        st.subheader("Context", help="Story facts currently in play for consistency.")
        context_data = narrative_value("context_cards", {}) or _normalize_setup(narrative_value("scene_setup", {}))
        if isinstance(context_data, dict) and all(k in context_data for k in ["location_current", "time_of_day", "who_present", "scene_goal"]):
            _render_context_card("Location", str(context_data.get("location_current", "—")))
            _render_context_card("Time", str(context_data.get("time_of_day", "—")))
            _render_context_card("Present", ", ".join(context_data.get("who_present", [])) or "—")
            _render_context_card("Goal", str(context_data.get("scene_goal", "—")))
            _render_context_card("Tone", str(context_data.get("tone", "—")))
            _render_context_card("Constraints", str(context_data.get("constraints", "—")))
        else:
            for label, value in context_data.items() if isinstance(context_data, dict) else []:
                _render_context_card(str(label), str(value))

    a1, a2, a3, a4, a5 = st.columns(5)

    if a1.button(
        "Draft Scene",
        use_container_width=True,
        type="primary",
        key="write_action_gold",
        help="Generate a full draft for the selected scene using current setup and controls.",
    ):
        scene_path = current_scene_path()
        if scene_path:
            mode = str(narrative_value("qs_mode", "STANDARD") or "STANDARD")
            result = run_action("Draft (Gold)", lambda: produce_gold(scene_path, workspace_root(), mode=mode), persist_result="draft_gold")
            drafted_text = _result_text(result)
            if isinstance(result, dict):
                set_narrative_value("qs_last_plan", result.get("plan", {}))
                set_narrative_value("qs_last_judge", result.get("judge", {}))
                set_narrative_value("qs_last_rewrite", result.get("rewrite", {}))
                set_narrative_value("qs_last_bundle", result.get("bundle", {}))
                bundle = result.get("bundle", {}) if isinstance(result.get("bundle", {}), dict) else {}
                set_narrative_value("voice_bank_hits", bundle.get("voice_hits", []))
                set_narrative_value("canon_hits", bundle.get("canon_hits", []))
                set_narrative_value("required_misread", bundle.get("required_misread"))
            if drafted_text:
                _save_draft(scene_path, drafted_text)
                if _classify_loaded_content(drafted_text) == "prose":
                    add_version("Gold Draft", drafted_text)
                    _queue_draft_text_update(drafted_text)

    if a2.button(
        "Apply Consequences",
        use_container_width=True,
        key="write_action_revise",
        help="Revise the draft to reflect continuity and consequence updates.",
    ):
        text = narrative_value("draft_text", "")
        result = run_action("Apply consequences", lambda: revise_draft(text, workspace_root()), persist_result="revise")
        revised_text = _result_text(result)
        if revised_text:
            scene_path = current_scene_path()
            if scene_path:
                _save_draft(scene_path, revised_text)
            if _classify_loaded_content(revised_text) == "prose":
                add_version("Revision", revised_text)
                _queue_draft_text_update(revised_text)

    if a3.button("Save Snapshot", use_container_width=True, key="write_action_commit_ledger"):
        add_version("Manual Snapshot", narrative_value("draft_text", ""))
        st.toast("Snapshot saved", icon="✅")

    if a4.button("Lint Draft", use_container_width=True, key="write_action_lint"):
        text = narrative_value("draft_text", "")
        banned = load_banned_phrases(workspace_root() / "banned_phrases.yaml")
        violations = run_action("Lint draft", lambda: lint_style(text, banned), persist_result="lint")
        if violations is not None:
            st.session_state["last_result"]["lint"] = [v.model_dump() for v in violations]
            st.info(f"Lint found {len(violations)} issue(s)")

    if a5.button("Run Simulation", use_container_width=True, key="write_action_sim"):
        scene_path = current_scene_path()
        if scene_path:
            cfg = SimulatorConfig()
            result = run_action(
                "Run simulation",
                lambda: simulate_scene(scene_path, workspace_root(), simulator_config=cfg, texture_policy=build_texture_policy()),
                persist_result="simulate",
            )
            if result:
                st.success("Simulation completed")

    q1, q2, q3 = st.columns(3)
    if q1.button("Draft Scene Brief", use_container_width=True, key="write_action_summary"):
        beats = narrative_value("draft_text", "")
        result = run_action("Generate summary", lambda: draft_summary(beats, workspace_root()), persist_result="summary")
        summary_text = _result_text(result)
        if summary_text and _classify_loaded_content(summary_text) == "prose":
            add_version("Summary/Montage", summary_text)
            _queue_draft_text_update(f"{narrative_value('draft_text', '')}\n\n---\n{summary_text}")
    if q2.button("Save Draft", use_container_width=True, key="write_action_commit_scene"):
        scene_path = current_scene_path()
        if scene_path:
            _save_draft(scene_path, narrative_value("draft_text", ""))
    if q3.button("Save Setup", use_container_width=True, key="write_save_setup"):
        scene_path = current_scene_path()
        if scene_path:
            save_scene_setup(scene_path, _normalize_setup(narrative_value("scene_setup", {})))
            st.toast("Setup saved", icon="✅")
