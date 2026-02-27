from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from harness.critic.models import SimulatorConfig
from harness.pipelines.simulate import simulate_scene
from harness.lint.rules import load_banned_phrases
from harness.pipelines.draft import load_continuity_ledger
from harness.lint.style import lint_style
from harness.lint.continuity import lint_continuity
from ui.layout import current_scene_path, run_action, workspace_root


def render() -> None:
    st.subheader("Tools")
    scene_path = current_scene_path()

    t1, t2 = st.columns(2)
    with t1:
        st.markdown("#### Lint utilities")
        if st.button("Run style lint", use_container_width=True):
            text = st.session_state.get("draft_text", "")
            banned = load_banned_phrases(workspace_root() / "banned_phrases.yaml")
            violations = run_action("Style lint", lambda: lint_style(text, banned), persist_result="tool_style_lint")
            if violations is not None:
                st.write([v.model_dump() for v in violations])

        if st.button("Run continuity lint", use_container_width=True):
            text = st.session_state.get("draft_text", "")
            ledger = load_continuity_ledger(workspace_root() / "state.yaml")
            violations = run_action("Continuity lint", lambda: lint_continuity(text, ledger), persist_result="tool_continuity_lint")
            if violations is not None:
                st.write([v.model_dump() for v in violations])

    with t2:
        st.markdown("#### Simulation")
        if st.button("Run simulator", use_container_width=True):
            if scene_path:
                cfg = SimulatorConfig()
                result = run_action("Simulator", lambda: simulate_scene(scene_path, workspace_root(), simulator_config=cfg), persist_result="tool_sim")
                if result:
                    st.json(result)
            else:
                st.warning("Select a scene on WRITE page first.")

        st.markdown("#### Config")
        st.text_input("OPENAI_API_KEY", value=os.environ.get("OPENAI_API_KEY", ""), type="password", disabled=True)
        st.text_input("ANTHROPIC_API_KEY", value=os.environ.get("ANTHROPIC_API_KEY", ""), type="password", disabled=True)
        st.caption("Edit provider settings in .env when needed.")

    with st.expander("Diagnostics", expanded=bool(st.session_state.get("last_error"))):
        if st.session_state.get("last_error"):
            st.error(st.session_state["last_error"])
            st.code(st.session_state.get("last_traceback", ""))
        else:
            st.caption("No errors captured.")
