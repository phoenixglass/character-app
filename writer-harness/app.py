"""Streamlit bootstrap for writer-first UI."""

from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from harness import config as harness_config
from harness.cli import create_workspace
from ui.router import render_app
from ui.session_state import init_session_state, set_ui_value, ui_value

_DEFAULT_WORKSPACE = Path(__file__).resolve().parent / "workspace"
WORKSPACE_ROOT = Path(os.environ.get("WORKSPACE_ROOT", str(_DEFAULT_WORKSPACE)))
os.environ.setdefault("WORKSPACE_ROOT", str(WORKSPACE_ROOT))


def _upsert_env(path: Path, updates: dict[str, str]) -> None:
    existing_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out_lines: list[str] = []
    seen: set[str] = set()

    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            out_lines.append(line)
            continue

        key = stripped.split("=", 1)[0].strip()
        if key in updates:
            out_lines.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            out_lines.append(line)

    for key, value in updates.items():
        if key not in seen:
            out_lines.append(f"{key}={value}")

    path.write_text("\n".join(out_lines).rstrip() + "\n", encoding="utf-8")


def _provider_has_key(provider: str, openai_key: str, anthropic_key: str) -> bool:
    return bool(openai_key) if provider == "openai" else bool(anthropic_key)


def _render_login_gate() -> bool:
    if ui_value("authenticated", False):
        return True

    provider_default = os.environ.get("PROVIDER", harness_config.settings.provider).lower()
    provider_index = 0 if provider_default == "openai" else 1

    st.title("Login")
    st.caption("Set your LLM provider and API key to use the workspace.")

    provider = st.selectbox("Provider", ["openai", "anthropic"], index=provider_index, key="login_provider")
    openai_key = st.text_input("OPENAI_API_KEY", value=os.environ.get("OPENAI_API_KEY", ""), type="password", key="login_openai_key")
    anthropic_key = st.text_input("ANTHROPIC_API_KEY", value=os.environ.get("ANTHROPIC_API_KEY", ""), type="password", key="login_anthropic_key")

    c1, c2 = st.columns(2)
    do_login = c1.button("Login", use_container_width=True, key="login_submit")
    do_login_save = c2.button("Login & Save", use_container_width=True, key="login_submit_save")

    if do_login or do_login_save:
        if not _provider_has_key(provider, openai_key, anthropic_key):
            required = "OPENAI_API_KEY" if provider == "openai" else "ANTHROPIC_API_KEY"
            st.error(f"Enter {required} before continuing.")
            return False

        os.environ["PROVIDER"] = provider
        os.environ["OPENAI_API_KEY"] = openai_key
        os.environ["ANTHROPIC_API_KEY"] = anthropic_key

        harness_config.settings.provider = provider
        harness_config.settings.openai_api_key = openai_key
        harness_config.settings.anthropic_api_key = anthropic_key

        if do_login_save:
            _upsert_env(
                Path(".env"),
                {
                    "PROVIDER": provider,
                    "OPENAI_API_KEY": openai_key,
                    "ANTHROPIC_API_KEY": anthropic_key,
                },
            )

        set_ui_value("authenticated", True)
        st.rerun()

    st.stop()


st.set_page_config(
    page_title="Intelligence Writing Workspace",
    layout="wide",
    initial_sidebar_state="collapsed",
)

required = [
    WORKSPACE_ROOT / "state.yaml",
    WORKSPACE_ROOT / "style_rules.yaml",
    WORKSPACE_ROOT / "banned_phrases.yaml",
]
if not all(path.exists() for path in required):
    create_workspace(WORKSPACE_ROOT)

st.session_state["workspace_root"] = str(WORKSPACE_ROOT)
init_session_state()

_render_login_gate()
render_app()
