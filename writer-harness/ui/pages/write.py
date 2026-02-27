from __future__ import annotations

from pathlib import Path

import streamlit as st

from harness.critic.models import SimulatorConfig
from harness.pipelines.draft import draft_scene, draft_summary, load_continuity_ledger
from harness.pipelines.revise import revise_draft
from harness.pipelines.simulate import simulate_scene
from harness.lint.rules import load_banned_phrases
from harness.lint.style import lint_style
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


def _load_selected_scene() -> None:
    path = current_scene_path()
    if path:
        st.session_state["draft_text"] = load_scene_text(path)


def _result_text(result: dict | None) -> str:
    if not isinstance(result, dict):
        return ""
    return str(result.get("text") or result.get("draft_text") or result.get("revised_text") or "")


def _apply_pending_draft_text_update() -> None:
    pending = st.session_state.pop("pending_draft_text", None)
    if pending is not None:
        st.session_state["draft_text"] = pending


def _queue_draft_text_update(text: str) -> None:
    st.session_state["pending_draft_text"] = text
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
    if scenes and not st.session_state.get("selected_scene"):
        st.session_state["selected_scene"] = scenes[0].name
        _load_selected_scene()

    col_left, col_main, col_right = st.columns([1.2, 2.6, 1.5], gap="medium")

    with col_left:
        st.subheader("Draft Registry")
        query = st.text_input("Search", key="scene_search")
        scene_names = [p.name for p in scenes if query.lower() in p.name.lower()]
        if scene_names:
            current_selection = st.session_state.get("selected_scene", "")
            if current_selection not in scene_names:
                current_selection = scene_names[0]
            selected = st.selectbox(
                "Scenes",
                options=scene_names,
                index=scene_names.index(current_selection),
                key="scene_selector",
            )
            st.session_state["selected_scene"] = selected
        else:
            selected = ""
        if selected and st.button("Load scene", use_container_width=True):
            _load_selected_scene()

        new_name = st.text_input("New scene name", key="new_scene_name")
        c1, c2 = st.columns(2)
        if c1.button("Create", use_container_width=True) and new_name.strip():
            path = create_scene(new_name)
            st.session_state["selected_scene"] = path.name
            st.session_state["draft_text"] = ""
            st.toast("Scene created", icon="✅")
            st.rerun()
        if c2.button("Duplicate", use_container_width=True) and selected:
            source = scene_dir() / selected
            dupe = create_scene(f"{Path(selected).stem}_copy")
            dupe.write_text(source.read_text(encoding="utf-8", errors="replace"), encoding="utf-8")
            st.toast("Scene duplicated", icon="✅")
            st.rerun()

        rename = st.text_input("Rename selected", key="rename_scene")
        if st.button("Rename", use_container_width=True) and selected and rename.strip():
            target = scene_dir() / selected
            renamed = scene_dir() / f"{rename.strip().replace(' ', '_')}{target.suffix}"
            target.rename(renamed)
            st.session_state["selected_scene"] = renamed.name
            st.toast("Scene renamed", icon="✅")
            st.rerun()

        confirm_delete = st.checkbox("Confirm delete", key="confirm_delete")
        if st.button("Delete", use_container_width=True, type="secondary") and selected and confirm_delete:
            (scene_dir() / selected).unlink(missing_ok=True)
            st.session_state["selected_scene"] = ""
            st.session_state["draft_text"] = ""
            st.toast("Scene deleted", icon="✅")
            st.rerun()

    with col_main:
        st.subheader("Writing Surface")
        ledger = load_continuity_ledger(workspace_root() / "state.yaml")
        m1, m2, m3, m4 = st.columns(4)
        location_input = m1.text_input("Location", value=ledger.location_current, help="Active scene location from state.yaml")
        time_input = m2.text_input("Time", value=ledger.time_of_day, help="Time-of-day marker for continuity")
        present_input = m3.text_input("Present", value=", ".join(ledger.who_present), help="Comma-separated characters present")
        goal_input = m4.text_input("Goal", value=ledger.scene_goal, help="What the scene is trying to accomplish")
        if st.button("Save Scene Context", use_container_width=False):
            _save_scene_context(location_input, time_input, present_input, goal_input)
            st.toast("Scene context saved to state.yaml", icon="✅")

        with st.expander("How this screen works", expanded=False):
            st.markdown("""
- **Draft Scene** generates prose from the currently loaded scene file and your state ledger.
- **Apply Consequences** runs revision passes based on trajectory/consequence rules.
- **Forecast Tension** runs lint checks and reports style/constraint issues.
- **Run Simulation** executes the simulator pipeline and stores outputs in session state.
- **Inject Texture** previews scene texture candidates for the current location.
            """)

        st.text_area("Scene draft", key="draft_text", height=520)

        with st.expander("Version snapshots", expanded=True):
            for idx, version in enumerate(reversed(st.session_state["versions"][-12:]), 1):
                st.caption(f"{idx}. {version['timestamp']} — {version['label']}")
                st.code(version["text"][:800])

    with col_right:
        st.subheader("Operational Controls")
        st.checkbox("Enable simulator", key="simulator_enabled")
        st.checkbox("Enable texture", key="texture_enabled")
        st.slider("Texture strength", 0, 3, key="texture_strength")
        st.slider("Texture surprise", 0, 5, key="texture_surprise")

        if st.button("Inject Texture", use_container_width=True):
            location = ledger.location_current
            location_yaml = load_location_yaml(location, workspace_root())
            site_type = str(location_yaml.get("site_type")) if isinstance(location_yaml, dict) and location_yaml.get("site_type") else infer_site_type(location)
            texture = generate_scene_texture(
                scene_id=st.session_state.get("selected_scene", "preview"),
                room_id=location,
                time_of_day=ledger.time_of_day,
                site_type=site_type,
                location_yaml=location_yaml,
                policy=build_texture_policy(),
            )
            st.caption(f"Texture site type: {site_type}")
            st.write(texture)

        st.markdown("**Constraints in force**")
        st.markdown(
            f"<div class='pill-note'>Blacklist active: ✅<br/>Texture profile active: {'✅' if st.session_state.get('texture_enabled') else '❌'}<br/>Phase shift flags: from trajectory state</div>",
            unsafe_allow_html=True,
        )

    st.markdown("<div class='sticky-actions'>", unsafe_allow_html=True)
    a1, a2, a3, a4, a5 = st.columns(5)

    if a1.button("Draft Scene", use_container_width=True, type="primary"):
        scene_path = current_scene_path()
        if scene_path:
            result = run_action(
                "Draft scene",
                lambda: draft_scene(scene_path, workspace_root(), texture_policy=build_texture_policy()),
                persist_result="draft_scene",
            )
            drafted_text = _result_text(result)
            if drafted_text:
                save_scene_text(scene_path, drafted_text)
                add_version("Generated Draft", drafted_text)
                _queue_draft_text_update(drafted_text)

    if a2.button("Apply Consequences", use_container_width=True):
        text = st.session_state.get("draft_text", "")
        result = run_action("Apply consequences", lambda: revise_draft(text, workspace_root()), persist_result="revise")
        revised_text = _result_text(result)
        if revised_text:
            scene_path = current_scene_path()
            if scene_path:
                save_scene_text(scene_path, revised_text)
            add_version("Revision", revised_text)
            _queue_draft_text_update(revised_text)

    if a3.button("Commit to Ledger", use_container_width=True):
        add_version("Manual Snapshot", st.session_state.get("draft_text", ""))
        st.toast("Snapshot saved", icon="✅")

    if a4.button("Forecast Tension", use_container_width=True):
        text = st.session_state.get("draft_text", "")
        banned = load_banned_phrases(workspace_root() / "banned_phrases.yaml")
        violations = run_action("Forecast tension", lambda: lint_style(text, banned), persist_result="lint")
        if violations is not None:
            st.session_state["last_result"]["lint"] = [v.model_dump() for v in violations]
            st.info(f"Lint found {len(violations)} issue(s)")

    if a5.button("Run Simulation", use_container_width=True):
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

    st.markdown("</div>", unsafe_allow_html=True)

    st.markdown("#### Procedural Actions")
    q1, q2 = st.columns(2)
    if q1.button("Draft Scene Brief", use_container_width=True):
        beats = st.session_state.get("draft_text", "")
        result = run_action("Generate summary", lambda: draft_summary(beats, workspace_root()), persist_result="summary")
        summary_text = _result_text(result)
        if summary_text:
            add_version("Summary/Montage", summary_text)
            _queue_draft_text_update(f"{st.session_state['draft_text']}\n\n---\n{summary_text}")
    if q2.button("Commit Draft to Scene", use_container_width=True):
        scene_path = current_scene_path()
        if scene_path:
            save_scene_text(scene_path, st.session_state.get("draft_text", ""))
            st.toast("Scene saved", icon="✅")
