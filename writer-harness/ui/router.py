"""Application router — wires navigation, layout, and page dispatch.

Render order inside render_app():
  1. theme.apply_theme()          — CSS first, prevents flash-of-unstyled-UI
  2. st.sidebar                   — always rendered (consistent chrome)
  3. render_login_gate()          — gates CONTENT, not chrome
  4. PAGE_HANDLERS[page]()        — active page fills the main column
  5. context / diagnostics panel  — right column, always visible
"""
from __future__ import annotations

import streamlit as st

from ui import theme
from ui.auth import render_login_gate
from ui.layout import ensure_session_state
from ui.pages import export, state, tools, world, write
from ui.session_state import narrative_value, set_ui_value, set_narrative_value, session_state_snapshot, ui_value


# ---------------------------------------------------------------------------
# Navigation config
# ---------------------------------------------------------------------------

NAV_PAGES = ["WRITE", "WORLD", "STATE", "TOOLS", "EXPORT"]

PAGE_HANDLERS = {
    "WRITE": write.render,
    "WORLD": world.render,
    "STATE": state.render,
    "TOOLS": tools.render,
    "EXPORT": export.render,
}


# ---------------------------------------------------------------------------
# Sidebar navigation
# ---------------------------------------------------------------------------

def _render_navigation() -> None:
    current = ui_value("page", "WRITE")
    if current not in PAGE_HANDLERS:
        current = "WRITE"
    page = st.radio(
        "Navigate",
        options=NAV_PAGES,
        index=NAV_PAGES.index(current),
        key="page_selector",
        label_visibility="collapsed",
        help=(
            "WRITE  — Scene cockpit: library, editor, action bar\n"
            "WORLD  — Lore, characters, locations\n"
            "STATE  — Story trajectory dashboard\n"
            "TOOLS  — Lint, simulator, config, diagnostics\n"
            "EXPORT — Preview and download output files"
        ),
    )
    set_ui_value("page", page)


# ---------------------------------------------------------------------------
# Right-column panels
# ---------------------------------------------------------------------------

def _render_context_panel() -> None:
    last_result = st.session_state.get("last_result", {})
    raw_lint = last_result.get("lint", []) if isinstance(last_result, dict) else []
    lint_count = len(raw_lint) if isinstance(raw_lint, list) else 0

    with st.container():
        st.markdown(
            "<div class='context-title'>Context</div>",
            unsafe_allow_html=True,
        )
        st.caption("Page")
        st.write(ui_value("page", "WRITE"))
        st.caption("Scene")
        scene = narrative_value("selected_scene", "")
        st.write(scene if scene else "—")
        st.caption("Texture")
        st.write("On" if ui_value("texture_enabled") else "Off")
        st.caption("Simulation")
        st.write("On" if ui_value("simulator_enabled") else "Off")
        if lint_count:
            st.caption("Lint issues")
            st.markdown(f"⚠️ **{lint_count}**")

    last_action = narrative_value("last_pipeline_call", "")
    if last_action:
        st.caption(f"Last: {last_action}")


def _render_diagnostics_panel() -> None:
    last_error = narrative_value("last_error", "")
    developer_mode = ui_value("developer_mode", False)
    # Auto-expand the panel when there's an error so failures are never silent.
    with st.expander("Diagnostics", expanded=bool(last_error)):
        st.caption("Last action")
        st.write(narrative_value("last_pipeline_call", "—"))

        if last_error:
            st.error(last_error)
            traceback_text = narrative_value("last_traceback", "")
            if traceback_text and developer_mode:
                st.code(traceback_text, language="python")
        else:
            st.caption("No errors captured.")

        if developer_mode:
            contract = narrative_value("last_prompt_contract", {})
            if contract:
                st.caption("Prompt Contract")
                st.json(contract)

            if st.checkbox("Show session snapshot", key="debug_show_snapshot"):
                st.caption("Active scene ID")
                st.write(narrative_value("selected_scene", "(none)"))
                st.caption("Trajectory phase")
                last_result = narrative_value("last_result", {})
                simulate = last_result.get("simulate", {}) if isinstance(last_result, dict) else {}
                phase = simulate.get("trajectory_phase") if isinstance(simulate, dict) else None
                st.write(phase or "(unknown)")
                st.caption("Session state snapshot")
                st.json(session_state_snapshot())


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

def render_app() -> None:
    ensure_session_state()

    # 1. Apply theme first — CSS loads before any widget renders, so even the
    #    login screen and sidebar get the correct typography and colors.
    theme.apply_theme()

    # 2. Sidebar always renders — consistent chrome regardless of auth state.
    with st.sidebar:
        st.markdown("**Writing Harness**")
        st.caption("Navigation")
        _render_navigation()
        st.divider()
        provider = st.session_state.get("provider", "openai")
        model = st.session_state.get("model_name", "default")
        st.caption(f"Provider: {provider} · Model: {model}")
        st.divider()
        dev_mode = st.toggle(
            "Developer Mode",
            value=ui_value("developer_mode", False),
            key="sidebar_developer_mode",
            help="Shows prompt contract diagnostics, raw YAML panes, and error tracebacks.",
        )
        set_ui_value("developer_mode", dev_mode)

    # 3. Two-column main layout: content (wide) + context strip (narrow).
    main_col, ctx_col = st.columns([4, 1], gap="large")

    with main_col:
        # 4. Gate main content — login form renders here if not authenticated.
        #    Returns early so the right column context panel still renders.
        if not render_login_gate():
            return
        PAGE_HANDLERS[ui_value("page", "WRITE")]()

    with ctx_col:
        _render_context_panel()
        _render_diagnostics_panel()
