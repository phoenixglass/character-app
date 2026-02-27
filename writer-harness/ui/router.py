from __future__ import annotations

import streamlit as st

from ui import theme
from ui.layout import ensure_session_state
from ui.pages import export, state, tools, world, write


PAGES = {
    "WRITE": write.render,
    "WORLD": world.render,
    "STATE": state.render,
    "TOOLS": tools.render,
    "EXPORT": export.render,
}


def render_app() -> None:
    ensure_session_state()
    theme.apply_theme()
    theme.masthead()

    st.sidebar.title("Navigation")
    page = st.sidebar.radio("Mode", options=list(PAGES.keys()), index=0)
    st.session_state["page"] = page
    PAGES[page]()
