from __future__ import annotations

import os
from pathlib import Path

import streamlit as st

from harness import config as harness_config
from harness.critic.models import SimulatorConfig
from harness.pipelines.simulate import simulate_scene
from harness.lint.rules import load_banned_phrases
from harness.pipelines.draft import load_continuity_ledger
from harness.lint.style import lint_style
from harness.lint.continuity import lint_continuity
from ui.layout import current_scene_path, run_action, workspace_root


def _upsert_env(path: Path, updates: dict[str, str]) -> None:
    """Create or update a .env file with key/value entries."""
    existing_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    filtered_lines: list[str] = []
    seen = set()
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


def _apply_runtime_config(provider: str, openai_key: str, anthropic_key: str) -> None:
    """Apply provider/key settings immediately for this app process."""
    os.environ["PROVIDER"] = provider
    os.environ["OPENAI_API_KEY"] = openai_key
    os.environ["ANTHROPIC_API_KEY"] = anthropic_key

    harness_config.settings.provider = provider
    harness_config.settings.openai_api_key = openai_key
    harness_config.settings.anthropic_api_key = anthropic_key


_SEVERITY_ICON = {"error": "🔴", "warning": "🟡", "info": "🔵"}


def _render_violations(violations: list, label: str) -> None:
    """Render lint violations as a clean, readable list (no raw dict blobs)."""
    count = len(violations)
    if count == 0:
        st.success(f"No {label} violations found.")
        return
    errors = sum(1 for v in violations if getattr(v, "severity", None) == "error" or (isinstance(v, dict) and v.get("severity") == "error"))
    warnings = count - errors
    st.warning(f"{count} {label} violation(s): {errors} error(s), {warnings} warning(s)")
    with st.expander(f"View {label} violations", expanded=count <= 10):
        for v in violations:
            if hasattr(v, "model_dump"):
                d = v.model_dump()
            elif isinstance(v, dict):
                d = v
            else:
                st.caption(f"• {v}")
                continue
            sev = d.get("severity", "info")
            icon = _SEVERITY_ICON.get(sev, "•")
            line_ref = f" (line {d['line_number']})" if d.get("line_number") else ""
            msg = d.get("message", "")
            ctx = d.get("context", "")
            st.caption(f"{icon} {msg}{line_ref}")
            if ctx:
                st.code(ctx, language=None)
    st.caption("Full results saved — see **Output** page for details.")


def render(mode: str = "all") -> None:
    st.subheader("Tools")
    scene_path = current_scene_path()

    show_texture = mode in {"all", "texture"}
    show_simulator = mode in {"all", "simulator"}

    t1, t2 = st.columns(2)
    with t1:
        if show_texture:
            st.markdown("#### Lint utilities")
            if st.button("Run style lint", use_container_width=True, key="tools_run_style_lint", help="Scan the current draft for banned phrases and style rule violations. Results list every offending line."):
                text = st.session_state.get("draft_text", "")
                banned = load_banned_phrases(workspace_root() / "banned_phrases.yaml")
                violations = run_action("Style lint", lambda: lint_style(text, banned), persist_result="tool_style_lint")
                if violations is not None:
                    _render_violations(violations, "style")

            if st.button("Run continuity lint", use_container_width=True, key="tools_run_continuity_lint", help="Check the current draft for continuity errors — characters who shouldn't be present, wrong location references, timeline inconsistencies, etc."):
                text = st.session_state.get("draft_text", "")
                ledger = load_continuity_ledger(workspace_root() / "state.yaml")
                violations = run_action("Continuity lint", lambda: lint_continuity(text, ledger), persist_result="tool_continuity_lint")
                if violations is not None:
                    _render_violations(violations, "continuity")
        else:
            st.info("Texture page contains lint and texture-oriented checks.")

    with t2:
        if show_simulator:
            st.markdown("#### Simulation")
            if st.button("Run simulator", use_container_width=True, key="tools_run_simulator", help="Run the full narrative simulator on the scene selected on the Draft page. Tracks character decisions, consequences, and story trajectory."):
                if scene_path:
                    cfg = SimulatorConfig()
                    result = run_action("Simulator", lambda: simulate_scene(scene_path, workspace_root(), simulator_config=cfg), persist_result="tool_sim")
                    if result:
                        st.success("Simulation complete — results saved to Output page.")
                else:
                    st.warning("Select a scene on WRITE page first.")
        else:
            st.info("Simulator page focuses on full simulation runs.")

        st.markdown("#### Config")
        current_provider = os.environ.get("PROVIDER", harness_config.settings.provider)
        openai_key = st.text_input("OPENAI_API_KEY", value=os.environ.get("OPENAI_API_KEY", ""), type="password", key="tools_openai_key", help="Your OpenAI API key. Required when Provider is set to 'openai'. Get it from platform.openai.com.")
        anthropic_key = st.text_input("ANTHROPIC_API_KEY", value=os.environ.get("ANTHROPIC_API_KEY", ""), type="password", key="tools_anthropic_key", help="Your Anthropic API key. Required when Provider is set to 'anthropic'. Get it from console.anthropic.com.")
        provider = st.selectbox("Provider", ["openai", "anthropic"], index=0 if current_provider == "openai" else 1, key="tools_provider", help="Which AI service to use for drafting, revision, and simulation. Choose 'anthropic' for Claude, 'openai' for GPT models.")

        c1, c2 = st.columns(2)
        with c1:
            if st.button("Use for this session", use_container_width=True, key="tools_use_session", help="Apply the API key and provider settings right now for this session only. Settings will be lost when you restart the app."):
                _apply_runtime_config(provider, openai_key, anthropic_key)
                st.success("Provider settings applied for this Streamlit session.")
        with c2:
            if st.button("Save to .env", use_container_width=True, key="tools_save_env", help="Write the API key and provider settings to the .env file so they are automatically loaded every time the app starts"):
                _apply_runtime_config(provider, openai_key, anthropic_key)
                _upsert_env(
                    Path(".env"),
                    {
                        "PROVIDER": provider,
                        "OPENAI_API_KEY": openai_key,
                        "ANTHROPIC_API_KEY": anthropic_key,
                    },
                )
                st.success("Saved provider settings to .env.")

        st.caption("Tip: Use 'Save to .env' so your key persists after restart.")

    with st.expander("Diagnostics", expanded=bool(st.session_state.get("last_error"))):
        if st.session_state.get("last_error"):
            st.error(st.session_state["last_error"])
            st.code(st.session_state.get("last_traceback", ""))
        else:
            st.caption("No errors captured.")
