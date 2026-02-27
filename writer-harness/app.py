"""Writing Harness — bootstrap.

This file must contain exactly one st.set_page_config() call, placed before
any other st.* call. All UI logic lives in ui/. All pipeline logic lives in
harness/. This file is intentionally minimal.
"""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

# ── Page config — must be the first st.* call in the process ─────────────────
st.set_page_config(
    page_title="Writing Harness",
    page_icon="✎",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Workspace path ────────────────────────────────────────────────────────────
_DEFAULT_WORKSPACE = Path(__file__).resolve().parent / "workspace"
WORKSPACE_ROOT = Path(os.environ.get("WORKSPACE_ROOT", str(_DEFAULT_WORKSPACE)))
os.environ.setdefault("WORKSPACE_ROOT", str(WORKSPACE_ROOT))

# ── Auto-create workspace files if any required files are missing ─────────────
from harness.cli import create_workspace  # noqa: E402

_required = [
    WORKSPACE_ROOT / "state.yaml",
    WORKSPACE_ROOT / "style_rules.yaml",
    WORKSPACE_ROOT / "banned_phrases.yaml",
]
if not all(p.exists() for p in _required):
    create_workspace(WORKSPACE_ROOT)

# ── Session state + render ────────────────────────────────────────────────────
from ui.session_state import init_session_state  # noqa: E402
from ui.router import render_app  # noqa: E402

# Stamp workspace path into session state before init so all helpers can read it.
st.session_state.setdefault("workspace_root", str(WORKSPACE_ROOT))
init_session_state()
render_app()
