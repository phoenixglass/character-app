from __future__ import annotations

from pathlib import Path

import streamlit as st

from harness.critic.models import SimulatorConfig
from harness.lint.rules import load_banned_phrases
from harness.lint.style import lint_style
from harness.pipelines.draft import draft_scene, draft_summary, load_continuity_ledger
from harness.pipelines.revise import revise_draft
from harness.pipelines.simulate import simulate_scene
from harness.scene_texture import generate_scene_texture, infer_site_type, load_location_yaml
from ui.layout import (
    add_version,
    build_texture_policy,
    create_scene,
    current_scene_path,
    list_scenes,
    load_scene_text,
    read_yaml,
    run_action,
    save_scene_text,
    scene_dir,
    workspace_root,
    write_yaml,
)
from ui.session_state import narrative_value, set_narrative_value, ui_value


def _sync_editor_to_narrative() -> None:
    """on_change callback: mirror the editor widget value into narrative_state.

    Streamlit fires on_change callbacks before the script body re-runs, so by
    the time any action button handler calls narrative_value("draft_text") it
    sees the text the user actually typed — not a stale snapshot from the
    previous render cycle.
    """
    set_narrative_value("draft_text", st.session_state.get("draft_text", ""))


def _load_selected_scene() -> None:
    path = current_scene_path()
    if path:
        set_narrative_value("draft_text", load_scene_text(path))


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


def _save_scene_context(location: str, time_of_day: str, who_present: str, goal: str) -> None:
    state_path = workspace_root() / "state.yaml"
    payload = read_yaml(state_path, {})
    if not isinstance(payload, dict):
        payload = {}
    payload["location_current"] = location.strip() or "Unknown"
    payload["time_of_day"] = time_of_day.strip() or "unknown"
    payload["who_present"] = [name.strip() for name in who_present.split(",") if name.strip()]
    payload["scene_goal"] = goal.strip()
    write_yaml(state_path, payload)


def render() -> None:
    _apply_pending_draft_text_update()
    scenes = list_scenes()
    if scenes and not narrative_value("selected_scene"):
        set_narrative_value("selected_scene", scenes[0].name)
        _load_selected_scene()

    col_left, col_main, col_right = st.columns([1.2, 2.6, 1.5], gap="medium")

    with col_left:
        st.subheader("Draft Registry")
        query = st.text_input("Search", key="write_scene_search", help="Type part of a scene name to filter the list below")
        scene_names = [p.name for p in scenes if query.lower() in p.name.lower()]
        selected = ""
        if scene_names:
            current_selection = narrative_value("selected_scene", "")
            if current_selection not in scene_names:
                current_selection = scene_names[0]
            selected = st.selectbox("Scenes", options=scene_names, index=scene_names.index(current_selection), key="write_scene_selector", help="Pick the scene you want to work on. Click 'Load scene' to open it in the editor.")
            set_narrative_value("selected_scene", selected)

        if selected and st.button("Load scene", use_container_width=True, key="write_load_scene", help="Open the selected scene in the editor so you can read and edit it"):
            _load_selected_scene()

        new_name = st.text_input("New scene name", key="write_new_scene_name", help="Enter a name for your new scene, then click Create")
        c1, c2 = st.columns(2)
        if c1.button("Create", use_container_width=True, key="write_create_scene", help="Create a blank new scene file with the name you typed above") and new_name.strip():
            path = create_scene(new_name)
            set_narrative_value("selected_scene", path.name)
            set_narrative_value("draft_text", "")
            st.toast("Scene created", icon="✅")
            st.rerun()
        if c2.button("Duplicate", use_container_width=True, key="write_duplicate_scene", help="Make an exact copy of the selected scene. The copy will have '_copy' added to its name.") and selected:
            source = scene_dir() / selected
            dupe = create_scene(f"{Path(selected).stem}_copy")
            save_scene_text(dupe, source.read_text(encoding="utf-8", errors="replace"))
            st.toast("Scene duplicated", icon="✅")
            st.rerun()

        rename = st.text_input("Rename selected", key="write_rename_scene", help="Type the new name for the selected scene, then click Rename")
        if st.button("Rename", use_container_width=True, key="write_rename_action", help="Rename the selected scene to the name you typed above") and selected and rename.strip():
            target = scene_dir() / selected
            renamed = scene_dir() / f"{rename.strip().replace(' ', '_')}{target.suffix}"
            if target != renamed:
                target.rename(renamed)
            set_narrative_value("selected_scene", renamed.name)
            st.toast("Scene renamed", icon="✅")
            st.rerun()

        confirm_delete = st.checkbox("Confirm delete", key="write_confirm_delete", help="Check this box to confirm you want to delete the selected scene — required before Delete will work")
        if st.button("Delete", use_container_width=True, type="secondary", key="write_delete_scene", help="Permanently delete the selected scene file. This cannot be undone — you must check 'Confirm delete' first.") and selected and confirm_delete:
            (scene_dir() / selected).unlink(missing_ok=True)
            set_narrative_value("selected_scene", "")
            set_narrative_value("draft_text", "")
            st.toast("Scene deleted", icon="✅")
            st.rerun()

    with col_main:
        st.subheader("Writing Surface")
        ledger = load_continuity_ledger(workspace_root() / "state.yaml")
        m1, m2, m3, m4 = st.columns(4)
        location_input = m1.text_input("Location", value=ledger.location_current, key="write_location", help="Where this scene takes place. The AI uses this for continuity and texture generation.")
        time_input = m2.text_input("Time", value=ledger.time_of_day, key="write_time", help="Time of day for this scene (e.g. morning, night). Used to maintain continuity across scenes.")
        present_input = m3.text_input("Present", value=", ".join(ledger.who_present), key="write_present", help="Comma-separated names of every character in this scene. The AI tracks these for continuity.")
        goal_input = m4.text_input("Goal", value=ledger.scene_goal, key="write_goal", help="What this scene needs to accomplish — the AI uses this to focus the draft.")
        if st.button("Save Scene Context", use_container_width=False, key="write_save_context", help="Save Location, Time, Present, and Goal to state.yaml. The AI will use these values the next time you draft or simulate."):
            _save_scene_context(location_input, time_input, present_input, goal_input)
            st.toast("Scene context saved to state.yaml", icon="✅")

        st.text_area(
            "Scene draft",
            key="draft_text",
            height=520,
            on_change=_sync_editor_to_narrative,
            help="Write or edit your scene here. AI-generated drafts appear here automatically. You can edit freely before saving.",
        )

        with st.expander("Version snapshots", expanded=True):
            for idx, version in enumerate(reversed(narrative_value("versions", [])[-12:]), 1):
                st.caption(f"{idx}. {version['timestamp']} — {version['label']}")
                st.code(version["text"][:800])

    with col_right:
        st.subheader("Operational Controls")
        st.checkbox("Enable simulator", key="simulator_enabled", help="When on, the narrative simulator runs alongside drafting to track consequences, character states, and story trajectory")
        st.checkbox("Enable texture", key="texture_enabled", help="When on, sensory texture details (sights, sounds, smells) are woven into AI-generated drafts to make scenes more vivid")
        st.slider("Texture strength", 0, 3, key="texture_strength", help="How heavily texture details appear in the draft. 0 = barely noticeable, 3 = rich and immersive")
        st.slider("Texture surprise", 0, 5, key="texture_surprise", help="How unusual or unexpected the texture details are. 0 = familiar and predictable, 5 = striking and novel")

        if st.button("Inject Texture", use_container_width=True, key="write_inject_texture", help="Preview the sensory texture details that would be added for the current location. This is a preview only — it does not change your draft."):
            location = ledger.location_current
            location_yaml = load_location_yaml(location, workspace_root())
            site_type = str(location_yaml.get("site_type")) if isinstance(location_yaml, dict) and location_yaml.get("site_type") else infer_site_type(location)
            texture = generate_scene_texture(
                scene_id=narrative_value("selected_scene", "preview"),
                room_id=location,
                time_of_day=ledger.time_of_day,
                site_type=site_type,
                location_yaml=location_yaml,
                policy=build_texture_policy(),
            )
            st.caption(f"Texture site type: {site_type}")
            st.write(texture)

        st.markdown(
            f"<div class='pill-note'>Blacklist active: ✅<br/>Texture profile active: {'✅' if ui_value('texture_enabled') else '❌'}<br/>Phase shift flags: from trajectory state</div>",
            unsafe_allow_html=True,
        )

    a1, a2, a3, a4, a5 = st.columns(5)

    if a1.button("Draft Scene", use_container_width=True, type="primary", key="write_action_draft", help="Ask the AI to write a full scene draft based on your scene context, lore, and settings. The result replaces the current draft text."):
        scene_path = current_scene_path()
        if scene_path:
            result = run_action("Draft scene", lambda: draft_scene(scene_path, workspace_root(), texture_policy=build_texture_policy()), persist_result="draft_scene")
            drafted_text = _result_text(result)
            if drafted_text:
                save_scene_text(scene_path, drafted_text)
                add_version("Generated Draft", drafted_text)
                _queue_draft_text_update(drafted_text)

    if a2.button("Apply Consequences", use_container_width=True, key="write_action_revise", help="Revise the current draft so it reflects story consequences carried over from previous scenes. Updates character states and continuity."):
        text = narrative_value("draft_text", "")
        result = run_action("Apply consequences", lambda: revise_draft(text, workspace_root()), persist_result="revise")
        revised_text = _result_text(result)
        if revised_text:
            scene_path = current_scene_path()
            if scene_path:
                save_scene_text(scene_path, revised_text)
            add_version("Revision", revised_text)
            _queue_draft_text_update(revised_text)

    if a3.button("Commit to Ledger", use_container_width=True, key="write_action_commit_ledger", help="Save a timestamped snapshot of the current draft to your version history. Use this before making big changes so you can refer back."):
        add_version("Manual Snapshot", narrative_value("draft_text", ""))
        st.toast("Snapshot saved", icon="✅")

    if a4.button("Lint Draft", use_container_width=True, key="write_action_lint", help="Scan the current draft for style violations and banned phrases. Results show exactly which lines break your rules."):
        text = narrative_value("draft_text", "")
        banned = load_banned_phrases(workspace_root() / "banned_phrases.yaml")
        violations = run_action("Lint draft", lambda: lint_style(text, banned), persist_result="lint")
        if violations is not None:
            st.session_state["last_result"]["lint"] = [v.model_dump() for v in violations]
            st.info(f"Lint found {len(violations)} issue(s)")

    if a5.button("Run Simulation", use_container_width=True, key="write_action_sim", help="Run the full narrative simulator on the current scene. Tracks character decisions, consequences, and story trajectory shifts."):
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

    q1, q2 = st.columns(2)
    if q1.button("Draft Scene Brief", use_container_width=True, key="write_action_summary", help="Generate a short summary or montage paragraph from the current draft. Appended below the draft so you can keep both."):
        beats = narrative_value("draft_text", "")
        result = run_action("Generate summary", lambda: draft_summary(beats, workspace_root()), persist_result="summary")
        summary_text = _result_text(result)
        if summary_text:
            add_version("Summary/Montage", summary_text)
            _queue_draft_text_update(f"{narrative_value('draft_text', '')}\n\n---\n{summary_text}")
    if q2.button("Commit Draft to Scene", use_container_width=True, key="write_action_commit_scene", help="Write the current editor text to the scene file on disk. Use this to permanently save your work."):
        scene_path = current_scene_path()
        if scene_path:
            save_scene_text(scene_path, narrative_value("draft_text", ""))
            st.toast("Scene saved", icon="✅")
