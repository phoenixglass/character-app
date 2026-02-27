"""Streamlit bootstrap for writer-first UI."""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from harness.cli import create_workspace
from ui.router import render_app

_DEFAULT_WORKSPACE = Path(__file__).resolve().parent / "workspace"
WORKSPACE_ROOT = Path(os.environ.get("WORKSPACE_ROOT", str(_DEFAULT_WORKSPACE)))
os.environ.setdefault("WORKSPACE_ROOT", str(WORKSPACE_ROOT))

st.set_page_config(
    page_title="Writing Harness",
    page_icon="✎",
    layout="wide",
    initial_sidebar_state="expanded",
)

required = [
    WORKSPACE_ROOT / "state.yaml",
    WORKSPACE_ROOT / "style_rules.yaml",
    WORKSPACE_ROOT / "banned_phrases.yaml",
]
if not all(path.exists() for path in required):
    create_workspace(WORKSPACE_ROOT)

st.session_state["workspace_root"] = str(WORKSPACE_ROOT)
render_app()
