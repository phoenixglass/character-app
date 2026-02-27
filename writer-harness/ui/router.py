from __future__ import annotations

import streamlit as st

from ui import theme
from ui.layout import ensure_session_state
from ui.pages import export, state, tools, world, write


LEGACY_PAGE_MAP = {
    "WRITE": "Draft",
    "WORLD": "World",
    "STATE": "Trajectory",
    "TOOLS": "Simulator",
    "EXPORT": "Output",
}

PAGE_HANDLERS = {
    "Draft": write.render,
    "World": lambda: world.render("Lore"),
    "Characters": lambda: world.render("Characters"),
    "Trajectory": state.render,
    "Texture": lambda: tools.render("texture"),
    "Simulator": lambda: tools.render("simulator"),
    "Output": export.render,
}


def _render_navigation() -> None:
    current = LEGACY_PAGE_MAP.get(st.session_state.get("page"), st.session_state.get("page", "Draft"))
    if current not in PAGE_HANDLERS:
        current = "Draft"
    page = st.radio(
        "Workspace",
        options=list(PAGE_HANDLERS.keys()),
        index=list(PAGE_HANDLERS.keys()).index(current),
        key="page_selector",
        label_visibility="collapsed",
    )
    st.session_state["page"] = page


def _render_context_panel() -> None:
    with st.expander("Context Briefing", expanded=True):
        last_result = st.session_state.get("last_result", {})
        lint_count = len(last_result.get("lint", [])) if isinstance(last_result.get("lint", []), list) else 0
        st.caption("Trajectory state")
        st.write(st.session_state.get("page", "Draft"))
        st.caption("Consequences")
        st.write("Available after simulation run" if "simulate" not in last_result else "Simulation on record")
        st.caption("Tension predictions")
        st.write("No forecast computed" if "simulate" not in last_result else "See latest simulation payload")
        st.caption("Texture profile")
        st.write("Enabled" if st.session_state.get("texture_enabled") else "Disabled")
        st.caption("World facts relevant to scene")
        st.write(f"Lint issues in current draft: {lint_count}")


def render_app() -> None:
    ensure_session_state()
    theme.apply_theme()

    st.session_state.setdefault("page", "Draft")
    nav_col, main_col, context_col = st.columns([1, 3, 1], gap="large")

    with nav_col:
        _render_navigation()

    with main_col:
        PAGE_HANDLERS[st.session_state["page"]]()

    with context_col:
        _render_context_panel()
