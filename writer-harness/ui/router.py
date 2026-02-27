from __future__ import annotations

import streamlit as st

from ui import theme
from ui.layout import ensure_session_state
from ui.pages import export, state, tools, world, write
from ui.session_state import narrative_value, set_ui_value, session_state_snapshot, ui_value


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
    current = LEGACY_PAGE_MAP.get(ui_value("page"), ui_value("page", "Draft"))
    if current not in PAGE_HANDLERS:
        current = "Draft"
    page = st.radio(
        "Workspace",
        options=list(PAGE_HANDLERS.keys()),
        index=list(PAGE_HANDLERS.keys()).index(current),
        key="page_selector",
        label_visibility="collapsed",
        help=(
            "Switch pages:\n"
            "• Draft — write and edit scenes\n"
            "• World — manage general lore\n"
            "• Characters — manage character files\n"
            "• Trajectory — view current story state and character statuses\n"
            "• Texture — run style and continuity lint checks\n"
            "• Simulator — run the full narrative simulator\n"
            "• Output — preview and download generated output files"
        ),
    )
    set_ui_value("page", page)


def _render_context_panel() -> None:
    with st.expander("Context Briefing", expanded=True):
        last_result = st.session_state.get("last_result", {})
        lint_count = len(last_result.get("lint", [])) if isinstance(last_result.get("lint", []), list) else 0
        st.caption("Trajectory state")
        st.write(ui_value("page", "Draft"))
        st.caption("Consequences")
        st.write("Available after simulation run" if "simulate" not in last_result else "Simulation on record")
        st.caption("Tension predictions")
        st.write("No forecast computed" if "simulate" not in last_result else "See latest simulation payload")
        st.caption("Texture profile")
        st.write("Enabled" if ui_value("texture_enabled") else "Disabled")
        st.caption("World facts relevant to scene")
        st.write(f"Lint issues in current draft: {lint_count}")


def _render_debug_panel() -> None:
    with st.expander("Debug Panel", expanded=False):
        st.caption("Session state snapshot")
        st.json(session_state_snapshot())
        st.caption("Last pipeline call")
        st.write(narrative_value("last_pipeline_call", "None"))
        st.caption("Last error traceback")
        traceback = narrative_value("last_traceback", "")
        st.code(traceback if traceback else "No traceback recorded")
        st.caption("Active scene ID")
        st.write(narrative_value("selected_scene", "(none)"))
        st.caption("Trajectory phase")
        last_result = narrative_value("last_result", {})
        simulate = last_result.get("simulate", {}) if isinstance(last_result, dict) else {}
        phase = simulate.get("trajectory_phase") if isinstance(simulate, dict) else None
        st.write(phase or "(unknown)")


def render_app() -> None:
    ensure_session_state()
    theme.apply_theme()

    nav_col, main_col, context_col = st.columns([1, 3, 1], gap="large")

    with nav_col:
        _render_navigation()

    with main_col:
        PAGE_HANDLERS[ui_value("page", "Draft")]()

    with context_col:
        _render_context_panel()
        _render_debug_panel()
