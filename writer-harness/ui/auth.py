"""Authentication gate and settings persistence.

Kept in its own module (not inside ui/pages/) to avoid circular imports:
  router.py → auth.py → session_state.py  (no cycle)
  router.py → pages/tools.py              (no cycle)

If auth were inside tools.py, router would import tools, and tools already
imports from layout which imports from session_state — still fine structurally,
but mixing auth concerns into a page module makes future refactors harder.
"""
from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from harness import config as harness_config
from ui.session_state import set_ui_value, ui_value


# ---------------------------------------------------------------------------
# Env file helpers
# ---------------------------------------------------------------------------

def upsert_env(path: Path, updates: dict[str, str]) -> None:
    """Create or update key=value lines in a .env file without clobbering comments."""
    existing_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    filtered_lines: list[str] = []
    seen: set[str] = set()
    for line in existing_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            filtered_lines.append(line)
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in updates:
            filtered_lines.append(f"{key}={updates[key]}")
            seen.add(key)
        else:
            filtered_lines.append(line)
    for key, value in updates.items():
        if key not in seen:
            filtered_lines.append(f"{key}={value}")
    path.write_text("\n".join(filtered_lines).rstrip() + "\n", encoding="utf-8")


def apply_runtime_config(provider: str, openai_key: str, anthropic_key: str) -> None:
    """Push provider/key settings into the live process immediately."""
    os.environ["PROVIDER"] = provider
    os.environ["OPENAI_API_KEY"] = openai_key
    os.environ["ANTHROPIC_API_KEY"] = anthropic_key
    harness_config.settings.provider = provider
    harness_config.settings.openai_api_key = openai_key
    harness_config.settings.anthropic_api_key = anthropic_key


# ---------------------------------------------------------------------------
# Login gate
# ---------------------------------------------------------------------------

def render_login_gate() -> bool:
    """Render login UI if not authenticated.

    Returns True when the user is authenticated (caller should proceed).
    Returns False after rendering the login form (caller should return early).

    Design note: the sidebar and theme are always rendered before this is
    called, so the login screen inherits the full app chrome rather than
    appearing completely unstyled.
    """
    if ui_value("authenticated", False):
        return True

    provider_default = os.environ.get("PROVIDER", harness_config.settings.provider).lower()
    provider_index = 0 if provider_default == "openai" else 1

    st.title("Writing Harness")
    st.caption("Enter your LLM provider and API key to begin.")

    provider = st.selectbox(
        "Provider",
        ["openai", "anthropic"],
        index=provider_index,
        key="login_provider",
    )
    openai_key = st.text_input(
        "OPENAI_API_KEY",
        value=os.environ.get("OPENAI_API_KEY", ""),
        type="password",
        key="login_openai_key",
    )
    anthropic_key = st.text_input(
        "ANTHROPIC_API_KEY",
        value=os.environ.get("ANTHROPIC_API_KEY", ""),
        type="password",
        key="login_anthropic_key",
    )

    c1, c2 = st.columns(2)
    do_login = c1.button("Login", use_container_width=True, key="login_submit")
    do_login_save = c2.button(
        "Login & Save to .env",
        use_container_width=True,
        key="login_submit_save",
        help="Saves credentials to .env so they load automatically on next startup.",
    )

    if do_login or do_login_save:
        needs_key = "OPENAI_API_KEY" if provider == "openai" else "ANTHROPIC_API_KEY"
        has_key = bool(openai_key) if provider == "openai" else bool(anthropic_key)
        if not has_key:
            st.error(f"Enter {needs_key} before continuing.")
            return False

        apply_runtime_config(provider, openai_key, anthropic_key)

        if do_login_save:
            upsert_env(
                Path(".env"),
                {
                    "PROVIDER": provider,
                    "OPENAI_API_KEY": openai_key,
                    "ANTHROPIC_API_KEY": anthropic_key,
                },
            )
            st.toast("Credentials saved to .env", icon="✅")

        set_ui_value("authenticated", True)
        st.rerun()

    return False
