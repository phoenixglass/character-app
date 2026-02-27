"""Streamlit bootstrap for writer-first UI."""

from __future__ import annotations

import os
import json
import yaml
import streamlit as st
from datetime import date, datetime
from pathlib import Path

import streamlit as st

from harness import config as harness_config
from harness.cli import create_workspace
from harness.consequence import (
    load_trajectory_state,
    save_trajectory_state,
    extract_outcomes,
    apply_consequences,
    compile_behavior_constraints,
    detect_phase_transition,
    apply_phase_transition,
    score_scenarios,
    select_primary_scenario,
    activate_counterfactual_intrusions,
)
from harness.consequence.storage import reset_trajectory_state

st.set_page_config(page_title="Writing Harness", layout="wide", initial_sidebar_state="collapsed")

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Writing Harness",
    page_icon="\u270E",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ---------------------------------------------------------------------------
# Auto-initialize workspace if required files are missing
# ---------------------------------------------------------------------------
_required = [
    WORKSPACE_ROOT / "state.yaml",
    WORKSPACE_ROOT / "style_rules.yaml",
    WORKSPACE_ROOT / "banned_phrases.yaml",
]
if not all(p.exists() for p in _required):
    create_workspace(WORKSPACE_ROOT)

# ---------------------------------------------------------------------------
# Editorial CSS — light grayscale editorial
# ---------------------------------------------------------------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Playfair+Display:wght@400;500;600;700&family=Source+Serif+4:ital,wght@0,300;0,400;0,500;0,600;1,400&family=Inter:wght@300;400;500&display=swap');

/* ── Global ─────────────────────────────────────────────── */
.stApp {
    background-color: #ffffff;
}

/* Main content area — tighter max-width for readability */
.main .block-container {
    max-width: 1100px;
    padding-top: 1rem;
    padding-bottom: 4rem;
    padding-left: 3rem;
    padding-right: 3rem;
}

/* ── Masthead ──────────────────────────────────────────── */
.masthead {
    text-align: center;
    padding: 1.25rem 0 0.75rem 0;
    border-bottom: 2px solid #1a1a1a;
    margin-bottom: 1.25rem;
}
.masthead .date-line {
    font-family: 'Inter', -apple-system, sans-serif;
    font-size: 0.7rem;
    font-weight: 400;
    text-transform: uppercase;
    letter-spacing: 0.15em;
    color: #888888;
    margin-bottom: 0.35rem;
}
.masthead .title {
    font-family: 'Playfair Display', Georgia, serif;
    font-size: 2.4rem;
    font-weight: 700;
    color: #1a1a1a;
    letter-spacing: 0.04em;
    line-height: 1.1;
    margin: 0;
}
.masthead .rule-top {
    border: none;
    border-top: 1px solid #d0d0d0;
    margin: 0 0 0.5rem 0;
}

/* ── Typography ─────────────────────────────────────────── */

/* Page title area */
.stApp header {
    background-color: #ffffff !important;
    border-bottom: 1px solid #e0e0e0;
}

/* All headings: editorial serif */
h1, h2, h3 {
    font-family: 'Playfair Display', Georgia, 'Times New Roman', serif !important;
    color: #1a1a1a !important;
    font-weight: 500 !important;
    letter-spacing: -0.01em;
}

h1 {
    font-size: 2rem !important;
    border-bottom: 2px solid #1a1a1a;
    padding-bottom: 0.5rem;
    margin-bottom: 1.5rem !important;
}

h2, [data-testid="stSubheader"] {
    font-size: 1.35rem !important;
    font-weight: 500 !important;
    margin-top: 0.25rem !important;
    margin-bottom: 0.75rem !important;
    color: #2a2a2a !important;
}

h4 {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
    font-size: 0.7rem !important;
    font-weight: 500 !important;
    text-transform: uppercase !important;
    letter-spacing: 0.1em !important;
    color: #777777 !important;
    margin-top: 1.5rem !important;
    margin-bottom: 0.5rem !important;
    border-bottom: 1px solid #e0e0e0;
    padding-bottom: 0.35rem;
}

/* Body text */
p, li, span, div {
    font-family: 'Source Serif 4', Georgia, 'Times New Roman', serif;
    color: #2a2a2a;
}

/* Captions and small text */
.stCaption, [data-testid="stCaptionContainer"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
    color: #888888 !important;
    font-size: 0.78rem !important;
    letter-spacing: 0.01em;
}

/* ── Tabs ───────────────────────────────────────────────── */
.stTabs [data-baseweb="tab-list"] {
    gap: 0;
    border-bottom: 1px solid #d0d0d0;
    background: transparent;
    padding: 0;
}

.stTabs [data-baseweb="tab"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
    font-size: 0.78rem !important;
    font-weight: 400;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #888888;
    padding: 0.65rem 1.25rem;
    border: none;
    background: transparent !important;
    border-bottom: 2px solid transparent;
    transition: all 0.15s ease;
}

.stTabs [data-baseweb="tab"]:hover {
    color: #1a1a1a;
    background: transparent !important;
}

.stTabs [aria-selected="true"] {
    color: #1a1a1a !important;
    font-weight: 500;
    border-bottom: 2px solid #1a1a1a !important;
    background: transparent !important;
}

/* Tab highlight bar */
.stTabs [data-baseweb="tab-highlight"] {
    background-color: #1a1a1a !important;
}

/* Tab panel */
.stTabs [data-baseweb="tab-panel"] {
    padding-top: 1.75rem;
}

/* ── Sidebar ────────────────────────────────────────────── */
[data-testid="stSidebar"] {
    background-color: #f5f5f5 !important;
    border-right: 1px solid #d0d0d0;
}

[data-testid="stSidebar"] h1,
[data-testid="stSidebar"] h2,
[data-testid="stSidebar"] h3 {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
    font-size: 0.85rem !important;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    font-weight: 500 !important;
    color: #2a2a2a !important;
}

[data-testid="stSidebar"] .stDivider {
    border-color: #d0d0d0;
}

/* ── Form elements ──────────────────────────────────────── */
/* Text inputs and text areas */
.stTextInput input, .stTextArea textarea, .stSelectbox [data-baseweb="select"] {
    font-family: 'Source Serif 4', Georgia, serif !important;
    font-size: 0.9rem !important;
    background-color: #ffffff !important;
    border: 1px solid #c0c0c0 !important;
    border-radius: 2px !important;
    color: #2a2a2a !important;
    transition: border-color 0.15s ease;
}

.stTextInput input:focus, .stTextArea textarea:focus {
    border-color: #1a1a1a !important;
    box-shadow: none !important;
}

/* Input labels */
.stTextInput label, .stTextArea label, .stSelectbox label,
.stCheckbox label, .stRadio label, .stSlider label, .stNumberInput label {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
    font-size: 0.75rem !important;
    font-weight: 400 !important;
    color: #777777 !important;
    text-transform: uppercase;
    letter-spacing: 0.06em;
}

/* Number input */
.stNumberInput input {
    font-family: 'Inter', -apple-system, sans-serif !important;
    font-size: 0.9rem !important;
    background-color: #ffffff !important;
    border: 1px solid #c0c0c0 !important;
    border-radius: 2px !important;
    color: #2a2a2a !important;
}

/* Selectbox dropdown */
.stSelectbox [data-baseweb="select"] > div {
    background-color: #ffffff !important;
    border-radius: 2px !important;
}

/* Slider */
.stSlider [data-baseweb="slider"] [role="slider"] {
    background-color: #1a1a1a !important;
}
.stSlider [data-testid="stThumbValue"] {
    font-family: 'Inter', sans-serif !important;
    color: #2a2a2a !important;
}

/* Checkbox */
.stCheckbox label span {
    font-family: 'Inter', -apple-system, sans-serif !important;
    font-size: 0.82rem !important;
    text-transform: none !important;
    letter-spacing: normal !important;
    color: #3a3a3a !important;
}

/* Radio buttons */
.stRadio > div {
    gap: 0.35rem;
}
.stRadio label span {
    font-family: 'Inter', -apple-system, sans-serif !important;
    font-size: 0.82rem !important;
    text-transform: none !important;
    letter-spacing: normal !important;
    color: #3a3a3a !important;
}

/* ── Buttons ────────────────────────────────────────────── */
/* Secondary (outline) buttons: dark border + dark text on white */
.stButton button {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
    font-size: 0.75rem !important;
    font-weight: 500 !important;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    border: 1px solid #1a1a1a !important;
    border-radius: 2px !important;
    background-color: #ffffff !important;
    color: #1a1a1a !important;
    padding: 0.45rem 1.5rem !important;
    transition: all 0.15s ease;
}

.stButton button:hover {
    background-color: #1a1a1a !important;
    color: #ffffff !important;
}

/* Force visible label text/icons for all button internals */
.stButton button *,
.stFormSubmitButton button *,
.stDownloadButton button *,
button[data-testid^="stBaseButton"] * {
    color: inherit !important;
    -webkit-text-fill-color: currentColor !important;
    fill: currentColor !important;
}

/* Primary buttons: solid dark bg, white text — high contrast */
.stButton button[kind="primary"],
.stButton button[data-testid="stBaseButton-primary"] {
    background-color: #1a1a1a !important;
    color: #ffffff !important;
    border-color: #1a1a1a !important;
}

.stButton button[kind="primary"]:hover,
.stButton button[data-testid="stBaseButton-primary"]:hover {
    background-color: #333333 !important;
    color: #ffffff !important;
}

/* Form submit buttons: match primary style */
.stFormSubmitButton button {
    font-family: 'Inter', -apple-system, sans-serif !important;
    font-size: 0.75rem !important;
    font-weight: 500 !important;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    border-radius: 2px !important;
    background-color: #1a1a1a !important;
    color: #ffffff !important;
    border-color: #1a1a1a !important;
}

.stFormSubmitButton button:hover {
    background-color: #333333 !important;
    color: #ffffff !important;
}

/* Disabled buttons: keep readable contrast instead of faded invisible labels */
.stButton button:disabled,
.stFormSubmitButton button:disabled,
.stDownloadButton button:disabled,
button[data-testid^="stBaseButton"]:disabled {
    background-color: #f0f0f0 !important;
    border-color: #c8c8c8 !important;
    color: #666666 !important;
    opacity: 1 !important;
}

/* ── Alerts & status ────────────────────────────────────── */
.stSuccess, .stInfo, .stWarning, .stError {
    font-family: 'Inter', -apple-system, sans-serif !important;
    font-size: 0.82rem !important;
    border-radius: 2px !important;
}

[data-testid="stAlert"] {
    font-family: 'Inter', -apple-system, sans-serif !important;
    border-radius: 2px !important;
}

/* ── Expander ───────────────────────────────────────────── */
.stExpander {
    border: 1px solid #d0d0d0 !important;
    border-radius: 2px !important;
    background-color: #fafafa;
}

.stExpander summary {
    font-family: 'Inter', -apple-system, sans-serif !important;
    font-size: 0.82rem !important;
    font-weight: 400;
    color: #777777;
    text-transform: uppercase;
    letter-spacing: 0.06em;
}

/* ── Divider ────────────────────────────────────────────── */
hr, .stDivider [data-testid="stDivider"] {
    border-color: #d0d0d0 !important;
}

/* ── Markdown rendered in output areas ──────────────────── */
[data-testid="stMarkdownContainer"] p {
    font-family: 'Source Serif 4', Georgia, 'Times New Roman', serif;
    font-size: 1rem;
    line-height: 1.7;
    color: #2a2a2a;
}

/* Draft/revision output gets extra readability treatment */
[data-testid="stMarkdownContainer"] h3 {
    font-size: 1.1rem !important;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: #777777 !important;
    font-family: 'Inter', -apple-system, sans-serif !important;
    font-weight: 500 !important;
    margin-top: 1.5rem !important;
}

/* ── Spinner ────────────────────────────────────────────── */
.stSpinner > div {
    font-family: 'Inter', -apple-system, sans-serif !important;
    font-size: 0.82rem !important;
    color: #777777 !important;
}

/* ── Scrollbar (subtle) ─────────────────────────────────── */
::-webkit-scrollbar {
    width: 6px;
    height: 6px;
}
::-webkit-scrollbar-track {
    background: transparent;
}
::-webkit-scrollbar-thumb {
    background: #c0c0c0;
    border-radius: 3px;
}
::-webkit-scrollbar-thumb:hover {
    background: #999999;
}

/* ── Dialog / modal ────────────────────────────────────── */
[data-testid="stDialog"] [data-testid="stMarkdownContainer"] p {
    color: #2a2a2a;
}

/* ── Force all Streamlit text to dark on white ────────── */
/* Catch-all: override Streamlit default dark-mode text colors */
.stApp, .stApp .main, .stApp [data-testid="stAppViewContainer"],
.stApp [data-testid="stVerticalBlock"],
.stApp [data-testid="stHorizontalBlock"] {
    color: #2a2a2a !important;
}

/* Tab panels — make sure all children render dark text */
.stTabs [data-baseweb="tab-panel"] p,
.stTabs [data-baseweb="tab-panel"] span,
.stTabs [data-baseweb="tab-panel"] li,
.stTabs [data-baseweb="tab-panel"] div,
.stTabs [data-baseweb="tab-panel"] code {
    color: #2a2a2a !important;
}

/* Markdown containers everywhere */
[data-testid="stMarkdownContainer"],
[data-testid="stMarkdownContainer"] p,
[data-testid="stMarkdownContainer"] span,
[data-testid="stMarkdownContainer"] li,
[data-testid="stMarkdownContainer"] code,
[data-testid="stMarkdownContainer"] blockquote {
    color: #2a2a2a !important;
}

/* Info / status boxes keep their own colours but dark-text fallback */
[data-testid="stAlert"] p,
[data-testid="stAlert"] span {
    color: inherit !important;
}

/* Selectbox selected value text */
.stSelectbox [data-baseweb="select"] span {
    color: #2a2a2a !important;
}

/* Download button: dark bg, white text for good contrast */
.stDownloadButton button {
    font-family: 'Inter', -apple-system, sans-serif !important;
    font-size: 0.75rem !important;
    font-weight: 500 !important;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    background-color: #1a1a1a !important;
    color: #ffffff !important;
    border: 1px solid #1a1a1a !important;
    border-radius: 2px !important;
}
.stDownloadButton button:hover {
    background-color: #333333 !important;
    color: #ffffff !important;
}

/* Final button contrast override (must come after global text-forcing rules) */
button[data-testid^="stBaseButton"] {
    color: #1a1a1a !important;
}
button[data-testid^="stBaseButton"] * {
    color: inherit !important;
    -webkit-text-fill-color: currentColor !important;
    fill: currentColor !important;
}
button[data-testid="stBaseButton-primary"] {
    color: #ffffff !important;
}
button[data-testid="stBaseButton-primary"] * {
    color: #ffffff !important;
    -webkit-text-fill-color: #ffffff !important;
    fill: #ffffff !important;
}
/* Keep download button labels white on dark background */
.stDownloadButton button[data-testid^="stBaseButton"],
.stDownloadButton button[data-testid^="stBaseButton"] * {
    color: #ffffff !important;
    -webkit-text-fill-color: #ffffff !important;
    fill: #ffffff !important;
}
button[data-testid^="stBaseButton"]:disabled,
button[data-testid^="stBaseButton"][aria-disabled="true"] {
    background-color: #3a3a3a !important;
    border-color: #3a3a3a !important;
    color: #ffffff !important;
    opacity: 1 !important;
}
button[data-testid^="stBaseButton"]:disabled *,
button[data-testid^="stBaseButton"][aria-disabled="true"] * {
    color: #ffffff !important;
    -webkit-text-fill-color: #ffffff !important;
    fill: #ffffff !important;
}

/* ── Scene Mode ─────────────────────────────────────────── */
.sm-banner {
    background: #1a1a1a;
    color: #e0e0e0;
    padding: 0.55rem 1rem;
    border-radius: 2px;
    margin-bottom: 1rem;
    font-family: 'Inter', -apple-system, sans-serif;
    font-size: 0.7rem;
    letter-spacing: 0.03em;
    display: flex;
    flex-wrap: wrap;
    gap: 1.5rem;
    align-items: center;
    line-height: 1.5;
}
.sm-banner b {
    color: #777;
    font-size: 0.6rem;
    font-weight: 400;
    text-transform: uppercase;
    letter-spacing: 0.1em;
    margin-right: 0.2rem;
}
.sm-banner .sm-val { color: #ffffff; }
.sm-banner .sm-goal { color: #aaaaaa; font-style: italic; }
.sm-section-label {
    font-family: 'Inter', -apple-system, sans-serif;
    font-size: 0.6rem;
    font-weight: 500;
    text-transform: uppercase;
    letter-spacing: 0.12em;
    color: #999;
    padding: 0.5rem 0 0.3rem;
    border-bottom: 1px solid #e8e8e8;
    margin-bottom: 0.4rem;
}
.sm-signal-row {
    font-family: 'Inter', -apple-system, sans-serif;
    font-size: 0.75rem;
    display: flex;
    justify-content: space-between;
    padding: 0.12rem 0;
    border-bottom: 1px solid #f4f4f4;
    color: #444;
}
.sm-signal-label { color: #777; font-size: 0.72rem; }
.sm-up { color: #2a7d4a; font-weight: 500; }
.sm-dn { color: #c0392b; font-weight: 500; }
.sm-hi { color: #c07000; font-weight: 500; }
.sm-neutral { color: #555; }
.sm-pressure-block {
    font-family: 'Inter', -apple-system, sans-serif;
    font-size: 0.75rem;
    color: #333;
    padding: 0.2rem 0 0.3rem;
    border-bottom: 1px solid #f4f4f4;
}
.sm-pressure-label {
    font-size: 0.6rem;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: #999;
    display: block;
    margin-bottom: 0.1rem;
}
.sm-constraint-chip {
    display: inline-block;
    background: #f0f0f0;
    border: 1px solid #ddd;
    border-radius: 2px;
    font-family: 'Inter', -apple-system, sans-serif;
    font-size: 0.68rem;
    color: #444;
    padding: 0.1rem 0.45rem;
    margin: 0.15rem 0.15rem 0 0;
}
</style>
""", unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def get_settings() -> Settings:
    """Build a Settings object from sidebar values + env."""
    provider = st.session_state.get("provider", "openai")
    api_key = st.session_state.get("api_key", "")
    model = st.session_state.get("model_name", "gpt-4o")
    max_tokens = st.session_state.get("max_tokens", 4000)

    env_overrides: dict = {
        "provider": provider,
        "model_name": model,
        "max_tokens": max_tokens,
        "workspace_root": WORKSPACE_ROOT,
    }
    if provider == "anthropic":
        env_overrides["anthropic_api_key"] = api_key
    else:
        env_overrides["openai_api_key"] = api_key

    return Settings(**env_overrides)


def _apply_settings(s: Settings):
    """Monkey-patch the module-level settings so pipelines pick it up."""
    import harness.config as _cfg
    _cfg.settings = s


# ---------------------------------------------------------------------------
# Persistent settings (survive logout)
# ---------------------------------------------------------------------------
_SETTINGS_PATH = WORKSPACE_ROOT / ".settings.yaml"


def _load_saved_settings() -> dict:
    """Read saved UI settings from disk. Returns empty dict if none exist."""
    if _SETTINGS_PATH.exists():
        try:
            data = yaml.safe_load(_SETTINGS_PATH.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}
    return {}

from ui.router import render_app
from ui.session_state import init_session_state, set_ui_value, ui_value

_DEFAULT_WORKSPACE = Path(__file__).resolve().parent / "workspace"
WORKSPACE_ROOT = Path(os.environ.get("WORKSPACE_ROOT", str(_DEFAULT_WORKSPACE)))
os.environ.setdefault("WORKSPACE_ROOT", str(WORKSPACE_ROOT))


def _upsert_env(path: Path, updates: dict[str, str]) -> None:
    existing_lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    out_lines: list[str] = []
    seen: set[str] = set()
    for directory in candidate_dirs:
        if not directory.exists():
            continue
        for p in sorted(directory.glob("state*.yaml")):
            if not p.is_file():
                continue
            key = str(p.resolve()).lower()
            if key in seen:
                continue
            seen.add(key)
            paths.append(p)
    return paths


def list_world_locations() -> list[str]:
    """Load location names from World -> Locations files."""
    loc_dir = WORKSPACE_ROOT / "lore" / "locations"
    if not loc_dir.exists():
        return []
    names: list[str] = []
    for p in sorted(loc_dir.glob("*.txt")):
        first = p.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0].strip()
        if first:
            names.append(first)
    # Deduplicate while preserving order.
    seen = set()
    ordered = []
    for n in names:
        if n not in seen:
            seen.add(n)
            ordered.append(n)
    return ordered


def _slugify(text: str) -> str:
    slug = text.strip().replace(" ", "_").replace("—", "-")
    slug = "".join(c for c in slug if c.isalnum() or c in "_-")
    return slug or "untitled"


def _tail_excerpt(text: str, max_chars: int = 700) -> str:
    """Return a compact tail excerpt from recent draft text for scene handoff."""
    cleaned = (text or "").strip()
    if not cleaned:
        return ""
    paras = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
    tail = "\n\n".join(paras[-2:]) if paras else cleaned
    if len(tail) > max_chars:
        tail = tail[-max_chars:]
    return tail.strip()


def _build_scene_header(
    title: str,
    ledger: ContinuityLedger,
    seed_hint: str = "",
    seed_body: str = "",
) -> str:
    seed_line = f"{seed_hint.strip()}\n" if seed_hint.strip() else ""
    seed_block = f"\n\n{seed_body.strip()}\n" if seed_body.strip() else ""
    return (
        f"<!--\nCURRENT STATE (from state.yaml):\n"
        f"Location: {ledger.location_current}\n"
        f"Time: {ledger.time_of_day} | {ledger.date_or_day_count} | +{ledger.elapsed_time_since_last_scene}\n"
        f"Present: {', '.join(ledger.who_present)}\n"
        f"Goal: {ledger.scene_goal}\n"
        f"Tone: {ledger.tone_profile}\n"
        f"-->\n\n"
        f"# {title}\n\n"
        f"{seed_line}"
        f"{seed_block}"
    )


def _create_scene_from_state(title: str, seed_hint: str = "", seed_body: str = "") -> Path:
    scenes_dir = WORKSPACE_ROOT / "scenes"
    scenes_dir.mkdir(parents=True, exist_ok=True)
    base_slug = _slugify(title)
    scene_path = scenes_dir / f"{base_slug}.md"
    idx = 2
    while scene_path.exists():
        scene_path = scenes_dir / f"{base_slug}_{idx}.md"
        idx += 1

    ledger = load_continuity_ledger(WORKSPACE_ROOT / "state.yaml")
    scene_path.write_text(
        _build_scene_header(title, ledger, seed_hint=seed_hint, seed_body=seed_body),
        encoding="utf-8",
    )
    return scene_path


def render_violations(violations: list[LintViolation], label: str):
    if not violations:
        st.success(f"No {label} violations.")
        return
    for v in violations:
        icon = "\u274C" if v.severity == "error" else "\u26A0\uFE0F"
        line_info = f" (line {v.line_number})" if v.line_number else ""
        st.markdown(f"{icon} **{v.severity.upper()}**{line_info}: {v.message}")
        if v.context:
            st.caption(f"> {v.context}")


def _get_texture_policy() -> TexturePolicy:
    """Build a TexturePolicy from current session state."""
    enabled = st.session_state.get("texture_enabled", True)
    strength = st.session_state.get("texture_strength", 2) if enabled else 0
    budget = st.session_state.get("texture_surprise_budget", 2)
    return TexturePolicy(texture_strength=strength, surprise_budget=budget)


def _render_texture_panel(texture: "SceneTexture"):
    """Render the generated scene texture in a collapsible panel."""
    if texture is None or texture.provenance.get("texture_strength", 0) == 0:
        return
    with st.expander("Scene Texture (Imagination Layer)", expanded=True):
        st.markdown("""<div style="font-family:'Inter',sans-serif;font-size:0.72rem;
            color:#888;text-transform:uppercase;letter-spacing:0.1em;
            margin-bottom:0.5rem;">Generated scene texture — injected into prompt</div>""",
            unsafe_allow_html=True)

        col_a, col_b = st.columns(2)
        with col_a:
            if texture.ambient_sounds:
                st.markdown("**Ambient sounds**")
                for s in texture.ambient_sounds:
                    st.caption(f"• {s}")
            if texture.lighting_quirk:
                st.markdown("**Lighting**")
                st.caption(texture.lighting_quirk)
            if texture.smell_or_air:
                st.markdown("**Smell / air**")
                st.caption(texture.smell_or_air)
        with col_b:
            if texture.minor_objects:
                st.markdown("**Minor objects**")
                for o in texture.minor_objects:
                    st.caption(f"• {o}")
            if texture.micro_event:
                st.markdown("**Micro-event**")
                st.caption(texture.micro_event)

        if texture.irrelevant_detail:
            st.markdown("**Irrelevant detail** *(does not advance plot)*")
            st.info(texture.irrelevant_detail)

        prov = texture.provenance
        st.caption(
            f"seed={prov.get('seed','?')} | site={prov.get('site_type','?')} | "
            f"strength={prov.get('texture_strength','?')} | "
            f"surprise_used={prov.get('surprise_budget_used','?')}"
        )


# ---------------------------------------------------------------------------
# Scene Mode — version storage helpers
# ---------------------------------------------------------------------------

def _sm_versions_path(scene_path: Path) -> Path:
    return WORKSPACE_ROOT / "outputs" / f"{scene_path.stem}_versions.json"


def _sm_load_versions(scene_path: Path) -> list:
    vp = _sm_versions_path(scene_path)
    if vp.exists():
        try:
            return json.loads(vp.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def _sm_push_version(scene_path: Path, text: str, label: str, status: str) -> list:
    vers = _sm_load_versions(scene_path)
    vers.append({
        "label": label,
        "text": text,
        "status": status,
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
    })
    vp = _sm_versions_path(scene_path)
    vp.parent.mkdir(parents=True, exist_ok=True)
    vp.write_text(json.dumps(vers, indent=2, ensure_ascii=False), encoding="utf-8")
    return vers


# ---------------------------------------------------------------------------
# Sidebar: provider settings (persistent)
# ---------------------------------------------------------------------------

# On first load, seed session state from the saved settings file.
if "_settings_loaded" not in st.session_state:
    _saved = _load_saved_settings()
    if _saved:
        st.session_state.setdefault("provider", _saved.get("provider", "openai"))
        st.session_state.setdefault("api_key", _saved.get("api_key", ""))
        st.session_state.setdefault("model_name", _saved.get("model_name", "gpt-4o"))
        st.session_state.setdefault("max_tokens", _saved.get("max_tokens", 4000))
        # Imagination Layer defaults from saved settings
        st.session_state.setdefault("texture_enabled", _saved.get("texture_enabled", True))
        st.session_state.setdefault("texture_strength", _saved.get("texture_strength", 2))
        st.session_state.setdefault("texture_surprise_budget", _saved.get("texture_surprise_budget", 2))
    st.session_state["_settings_loaded"] = True

with st.sidebar:
    st.header("Settings")

    st.selectbox("Provider", ["openai", "anthropic"], key="provider")

    default_key = os.environ.get(
        "ANTHROPIC_API_KEY", os.environ.get("OPENAI_API_KEY", "")
    )
    st.text_input(
        "API Key",
        value=st.session_state.get("api_key", default_key),
        type="password",
        key="api_key",
    )

    default_model = (
        "gpt-4o"
        if st.session_state.get("provider", "openai") == "openai"
        else "claude-sonnet-4-5-20250929"
    )
    st.text_input(
        "Model",
        value=st.session_state.get("model_name", default_model),
        key="model_name",
    )
    st.number_input(
        "Max tokens", min_value=256, max_value=16384,
        value=st.session_state.get("max_tokens", 4000),
        key="max_tokens",
    )

    # Auto-save settings to disk whenever the sidebar renders.
    _save_ui_settings(
        st.session_state.get("provider", "openai"),
        st.session_state.get("api_key", ""),
        st.session_state.get("model_name", default_model),
        st.session_state.get("max_tokens", 4000),
    )

    st.divider()
    st.caption(f"Workspace: `{WORKSPACE_ROOT.resolve()}`")

    if st.button("Initialize workspace"):
        create_workspace(WORKSPACE_ROOT)
        st.success("Workspace initialized.")

# Apply settings globally so pipeline imports use them.
_apply_settings(get_settings())

# ---------------------------------------------------------------------------
# Masthead header
# ---------------------------------------------------------------------------
_today = date.today().strftime("%A, %B %d, %Y").upper()
st.markdown(f"""
<div class="masthead">
    <hr class="rule-top">
    <div class="date-line">{_today}</div>
    <div class="title">Writing Harness</div>
</div>
""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Help dialog
# ---------------------------------------------------------------------------
@st.dialog("How to use the Writing Harness", width="large")
def show_help():
    st.markdown("""
### Typical workflow

1. **New Scene** — Create a scene file. Write your seed text (the opening
   lines the AI will continue from).
2. **Draft** — Generate prose. After drafting, use the quick-advance form
   to update state for the next scene.
3. **Revise** — Run the draft through a revision pass to fix lint violations.
4. Repeat: create the next scene, draft, revise.

The **status bar** below the header always shows your current story state
(location, time, who's present) so you don't have to check manually.

**Settings are saved automatically** — your API key, provider, and model
survive page reloads and logouts.

---

### Tab reference

**New Scene** — Create and edit numbered scene files, pre-filled with
current state from `state.yaml`.

**Advance State** — Update what changed between scenes: location, time,
characters. The top fields (where, when, who) are the essentials; less
frequent fields like transport and physical constraints are collapsed.

**Draft** — Generate 600\u20131200 words from a scene file, or compress a
list of beats into a montage summary. After generation, **edit the text
directly** to teach the harness your preferences — it learns from your
corrections and applies them to future drafts. Then quick-advance the
state for the next scene.

**Revise** — Send a draft + its lint violations back to the AI for a
fix pass. You can edit the result to submit further corrections.

**World** — Manage lore, character profiles, and location descriptions.
These are auto-retrieved during drafting by keyword.

**Lint** — Check any text against style rules and continuity state.

**Config** — Edit the raw YAML files (`state.yaml`, `style_rules.yaml`,
`banned_phrases.yaml`). Also view and manage learned corrections.
Changes made in other tabs automatically sync here — use **Reload from
disk** if anything looks stale.

**Outputs** — Browse and export generated drafts (TXT, DOCX, PDF).
""")

@st.dialog("🧪 Scene Check", width="large")
def _sm_critic_dialog(text: str):
    """Run lint checks on the scene text and display results."""
    if not text.strip():
        st.info("No content to check — write or generate something first.")
        return
    _c_ledger = load_continuity_ledger(WORKSPACE_ROOT / "state.yaml")
    _c_style_rules = load_style_rules(WORKSPACE_ROOT / "style_rules.yaml")
    _c_banned = load_banned_phrases(WORKSPACE_ROOT / "banned_phrases.yaml")
    _c_sv = lint_style(text, _c_style_rules, _c_banned)
    _c_cv = lint_continuity(text, _c_ledger)
    _c_total = len(_c_sv) + len(_c_cv)
    if _c_total == 0:
        st.success("No violations found. Scene is clean.")
    else:
        st.warning(f"{_c_total} issue(s) found.")
    _cc1, _cc2 = st.columns(2)
    with _cc1:
        st.markdown("**Style violations**")
        render_violations(_c_sv, "style")
    with _cc2:
        st.markdown("**Continuity violations**")
        render_violations(_c_cv, "continuity")


_col_spacer, _col_help = st.columns([10, 1])
with _col_help:
    if st.button("Help", type="secondary"):
        show_help()

# ---------------------------------------------------------------------------
# State summary bar — always visible, reads directly from disk
# ---------------------------------------------------------------------------
_summary_state_path = WORKSPACE_ROOT / "state.yaml"
if _summary_state_path.exists():
    _summary_ledger = load_continuity_ledger(_summary_state_path)
    _who_str = ", ".join(_summary_ledger.who_present) if _summary_ledger.who_present else "—"
    st.markdown(f"""<div style="
        font-family: 'Inter', -apple-system, sans-serif;
        font-size: 0.72rem;
        color: #666;
        background: #f7f7f5;
        border: 1px solid #e0e0e0;
        border-radius: 2px;
        padding: 0.5rem 1rem;
        margin-bottom: 1rem;
        display: flex;
        gap: 2rem;
        flex-wrap: wrap;
        letter-spacing: 0.02em;
    ">
        <span><b style="text-transform:uppercase;color:#999;font-size:0.65rem;">Location</b>&ensp;{_summary_ledger.location_current}</span>
        <span><b style="text-transform:uppercase;color:#999;font-size:0.65rem;">Time</b>&ensp;{_summary_ledger.time_of_day} · {_summary_ledger.date_or_day_count}</span>
        <span><b style="text-transform:uppercase;color:#999;font-size:0.65rem;">Present</b>&ensp;{_who_str}</span>
        <span><b style="text-transform:uppercase;color:#999;font-size:0.65rem;">Goal</b>&ensp;{_summary_ledger.scene_goal or '—'}</span>
    </div>""", unsafe_allow_html=True)

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
(
    tab_scene,
    tab_write, tab_advance, tab_draft, tab_revise,
    tab_world, tab_lint, tab_config, tab_outputs, tab_trajectory,
) = st.tabs([
    "Scene Mode",
    "New Scene", "Advance State", "Draft", "Revise",
    "World", "Lint", "Config", "Outputs", "Trajectory",
])

# ---- Scene Mode ----------------------------------------------------------
with tab_scene:
    # ── Load current state ─────────────────────────────────────────────────
    _sm_state_path = WORKSPACE_ROOT / "state.yaml"
    _sm_ledger = load_continuity_ledger(_sm_state_path) if _sm_state_path.exists() else None
    _sm_scenes = list_scenes()
    _SM_ACTIVE_KEY = "sm_active_scene"

    # ── TOP BANNER — orientation strip ────────────────────────────────────
    if _sm_ledger:
        _sm_who = ", ".join(_sm_ledger.who_present) if _sm_ledger.who_present else "—"
        _sm_active_stem_raw = st.session_state.get(_SM_ACTIVE_KEY, "")
        _sm_scene_label = Path(_sm_active_stem_raw).stem if _sm_active_stem_raw else "—"
        st.markdown(f"""
<div class="sm-banner">
  <span><b>Project</b><span class="sm-val">Writing Harness</span></span>
  <span><b>Scene</b><span class="sm-val">{_sm_scene_label}</span></span>
  <span><b>Time</b><span class="sm-val">{_sm_ledger.time_of_day.title()} · {_sm_ledger.date_or_day_count}</span></span>
  <span><b>Location</b><span class="sm-val">{_sm_ledger.location_current}</span></span>
  <span><b>Present</b><span class="sm-val">{_sm_who}</span></span>
  <span class="sm-goal"><b>Goal</b><span class="sm-val">{_sm_ledger.scene_goal or "—"}</span></span>
</div>""", unsafe_allow_html=True)

    # ── THREE-COLUMN LAYOUT ───────────────────────────────────────────────
    sm_col_nav, sm_col_ed, sm_col_ctx = st.columns([1.4, 4, 2], gap="medium")

    # =========================================================================
    # LEFT: Scene Navigator
    # =========================================================================
    with sm_col_nav:
        st.markdown('<div class="sm-section-label">Scenes</div>', unsafe_allow_html=True)

        if st.button("+ New Scene", key="sm_new_btn", use_container_width=True):
            st.session_state["sm_creating"] = True

        if st.session_state.get("sm_creating"):
            _sm_new_title = st.text_input(
                "Title", key="sm_new_title", placeholder="Scene title…",
                label_visibility="collapsed",
            )
            _sm_nc1, _sm_nc2 = st.columns(2)
            with _sm_nc1:
                if st.button("Create", key="sm_create_ok", type="primary"):
                    if (_sm_new_title or "").strip():
                        _sm_created = _create_scene_from_state(_sm_new_title.strip())
                        st.session_state[_SM_ACTIVE_KEY] = str(_sm_created)
                        st.session_state.pop("sm_creating", None)
                        st.rerun()
                    else:
                        st.error("Enter a title.")
            with _sm_nc2:
                if st.button("Cancel", key="sm_create_cancel"):
                    st.session_state.pop("sm_creating", None)
                    st.rerun()

        st.divider()

        _sm_active_path_str = st.session_state.get(_SM_ACTIVE_KEY, "")
        for _sm_sp in _sm_scenes:
            _sm_is_sel = str(_sm_sp) == _sm_active_path_str
            _sm_btn_label = f"▶ {_sm_sp.stem}" if _sm_is_sel else _sm_sp.stem
            if st.button(
                _sm_btn_label,
                key=f"sm_nav_{_sm_sp.stem}",
                use_container_width=True,
                type="primary" if _sm_is_sel else "secondary",
            ):
                st.session_state[_SM_ACTIVE_KEY] = str(_sm_sp)
                # Clear delete-confirm when switching scenes
                st.session_state.pop("sm_confirm_delete", None)
                st.rerun()

        if not _sm_scenes:
            st.caption("No scenes yet.")

        # Per-scene quick tools (shown when a scene is selected)
        if _sm_active_path_str:
            _sm_ap_nav = Path(_sm_active_path_str)
            if _sm_ap_nav.exists():
                st.divider()
                st.markdown('<div class="sm-section-label">Scene Tools</div>', unsafe_allow_html=True)

                # Duplicate
                if st.button("⎘ Duplicate", key="sm_dup_btn", use_container_width=True):
                    _sm_dup_stem = f"{_sm_ap_nav.stem}_copy"
                    _sm_dup_path = _sm_ap_nav.parent / f"{_sm_dup_stem}.md"
                    _sm_dup_idx = 2
                    while _sm_dup_path.exists():
                        _sm_dup_path = _sm_ap_nav.parent / f"{_sm_dup_stem}_{_sm_dup_idx}.md"
                        _sm_dup_idx += 1
                    _sm_dup_path.write_text(
                        _sm_ap_nav.read_text(encoding="utf-8"), encoding="utf-8"
                    )
                    st.success(f"Created `{_sm_dup_path.name}`")
                    st.rerun()

                # Rename (inline expander)
                with st.expander("Rename"):
                    _sm_rename_val = st.text_input(
                        "New name", key="sm_rename_val",
                        value=_sm_ap_nav.stem,
                        label_visibility="collapsed",
                    )
                    if st.button("Apply", key="sm_rename_apply"):
                        _sm_dst = _sm_ap_nav.parent / f"{_sm_rename_val.strip()}.md"
                        if _sm_dst.exists():
                            st.error("Name already in use.")
                        elif _sm_rename_val.strip():
                            _sm_ap_nav.rename(_sm_dst)
                            st.session_state[_SM_ACTIVE_KEY] = str(_sm_dst)
                            st.rerun()

                # Delete
                if st.button("✕ Delete", key="sm_del_btn", use_container_width=True):
                    st.session_state["sm_confirm_delete"] = True

                if st.session_state.get("sm_confirm_delete"):
                    st.warning(f"Delete `{_sm_ap_nav.name}`?")
                    _sm_dc1, _sm_dc2 = st.columns(2)
                    with _sm_dc1:
                        if st.button("Yes", key="sm_del_confirm", type="primary"):
                            _sm_ap_nav.unlink()
                            st.session_state.pop(_SM_ACTIVE_KEY, None)
                            st.session_state.pop("sm_confirm_delete", None)
                            st.rerun()
                    with _sm_dc2:
                        if st.button("No", key="sm_del_abort"):
                            st.session_state.pop("sm_confirm_delete", None)
                            st.rerun()

                # Export
                st.download_button(
                    "↓ Export",
                    data=_sm_ap_nav.read_text(encoding="utf-8", errors="replace"),
                    file_name=f"{_sm_ap_nav.stem}.md",
                    mime="text/markdown",
                    key="sm_export_btn",
                    use_container_width=True,
                )

    # =========================================================================
    # CENTER: Editor
    # =========================================================================
    with sm_col_ed:
        _sm_ap_str = st.session_state.get(_SM_ACTIVE_KEY, "")

        if not _sm_ap_str:
            st.info("Select a scene from the navigator, or create a new one.")
        else:
            _sm_ap = Path(_sm_ap_str)
            if not _sm_ap.exists():
                st.error(f"Scene file `{_sm_ap.name}` not found.")
            else:
                _sm_stem = _sm_ap.stem
                _sm_status_key = f"sm_status_{_sm_stem}"
                _sm_ver_key = f"sm_versions_{_sm_stem}"

                # Initialise per-scene state
                if _sm_status_key not in st.session_state:
                    st.session_state[_sm_status_key] = "Draft"
                if _sm_ver_key not in st.session_state:
                    st.session_state[_sm_ver_key] = _sm_load_versions(_sm_ap)

                _sm_versions = st.session_state[_sm_ver_key]
                _sm_status_val = st.session_state[_sm_status_key]
                _sm_is_locked = _sm_status_val == "Locked"

                # ── Title + Status row ──────────────────────────────────────
                _sm_hdr_col, _sm_stat_col = st.columns([4, 1.5])
                with _sm_hdr_col:
                    st.text_input(
                        "Scene Title",
                        value=_sm_stem.replace("_", " "),
                        key=f"sm_title_{_sm_stem}",
                        label_visibility="collapsed",
                    )
                with _sm_stat_col:
                    _sm_stat_options = ["Draft", "Revised", "Locked"]
                    _sm_new_status = st.selectbox(
                        "Status",
                        _sm_stat_options,
                        index=_sm_stat_options.index(_sm_status_val),
                        key=_sm_status_key,
                        label_visibility="collapsed",
                    )
                    _sm_is_locked = _sm_new_status == "Locked"

                # ── Version selector ────────────────────────────────────────
                _sm_cur_ver = None  # None = live edit
                if _sm_versions:
                    _sm_ver_labels = (
                        ["Live edit"] +
                        [f"v{i+1} — {v['label']} ({v['ts']})" for i, v in enumerate(_sm_versions)]
                    )
                    _sm_ver_sel = st.selectbox(
                        "Version",
                        _sm_ver_labels,
                        key=f"sm_ver_sel_{_sm_stem}",
                    )
                    if _sm_ver_sel != "Live edit":
                        _sm_cur_ver = _sm_ver_labels.index(_sm_ver_sel) - 1  # offset for "Live edit"

                # ── Editor area ─────────────────────────────────────────────
                if _sm_cur_ver is not None and _sm_cur_ver < len(_sm_versions):
                    # Historical version — read-only
                    st.text_area(
                        "Version content",
                        value=_sm_versions[_sm_cur_ver]["text"],
                        height=500,
                        key=f"sm_ed_hist_{_sm_stem}_{_sm_cur_ver}",
                        disabled=True,
                        label_visibility="collapsed",
                    )
                    st.caption(
                        f"Viewing v{_sm_cur_ver + 1} — {_sm_versions[_sm_cur_ver]['label']}. "
                        "Select 'Live edit' to edit."
                    )
                else:
                    # Live edit
                    _sm_file_content = _sm_ap.read_text(encoding="utf-8", errors="replace")
                    st.text_area(
                        "Scene content",
                        value=_sm_file_content,
                        height=500,
                        key=f"sm_ed_{_sm_stem}",
                        disabled=_sm_is_locked,
                        label_visibility="collapsed",
                    )
                    if _sm_is_locked:
                        st.caption("Scene is locked. Unlock to edit.")

                # ── Bottom action bar (primary) ─────────────────────────────
                st.markdown(
                    '<div style="border-top:1px solid #e0e0e0;'
                    'margin-top:0.6rem;padding-top:0.6rem;"></div>',
                    unsafe_allow_html=True,
                )
                _sm_a1, _sm_a2, _sm_a3, _sm_a4 = st.columns(4)

                # Generate Draft
                with _sm_a1:
                    if st.button(
                        "Generate Draft",
                        type="primary",
                        key="sm_gen_btn",
                        disabled=_sm_is_locked,
                        use_container_width=True,
                    ):
                        if not st.session_state.get("api_key"):
                            st.error("API key required — open the sidebar.")
                        else:
                            with st.spinner("Drafting…"):
                                try:
                                    _sm_tp = _get_texture_policy()
                                    _sm_result = draft_scene(
                                        _sm_ap,
                                        WORKSPACE_ROOT,
                                        lore_k=8,
                                        use_lore=True,
                                        texture_policy=_sm_tp,
                                        use_consequence_engine=st.session_state.get(
                                            "consequence_engine_enabled", True
                                        ),
                                    )
                                    _sm_draft_text = _sm_result["draft_text"]
                                    _sm_out_dir = WORKSPACE_ROOT / "outputs"
                                    _sm_out_dir.mkdir(exist_ok=True)
                                    (_sm_out_dir / f"{_sm_stem}_draft.md").write_text(
                                        _sm_draft_text, encoding="utf-8"
                                    )
                                    _sm_new_vers = _sm_push_version(
                                        _sm_ap, _sm_draft_text, "Draft", "Draft"
                                    )
                                    st.session_state[_sm_ver_key] = _sm_new_vers
                                    st.session_state[f"sm_ed_{_sm_stem}"] = _sm_draft_text
                                    # Share with Trajectory tab
                                    _sm_post = {
                                        "draft_text": _sm_draft_text,
                                        "style_violations": _sm_result["style_violations"],
                                        "continuity_violations": _sm_result["continuity_violations"],
                                        "texture": _sm_result.get("texture"),
                                    }
                                    if _sm_result.get("consequence"):
                                        _sm_post["consequence"] = _sm_result["consequence"]
                                    st.session_state["_post_draft"] = _sm_post
                                    st.session_state["draft_scene"] = _sm_ap
                                    st.session_state[_sm_status_key] = "Draft"
                                    st.success("Draft generated.")
                                    st.rerun()
                                except Exception as _sm_gen_e:
                                    st.error(f"Draft failed: {_sm_gen_e}")

                # Revise Scene
                with _sm_a2:
                    if st.button(
                        "Revise Scene",
                        key="sm_revise_btn",
                        disabled=_sm_is_locked,
                        use_container_width=True,
                    ):
                        if not st.session_state.get("api_key"):
                            st.error("API key required — open the sidebar.")
                        else:
                            with st.spinner("Revising…"):
                                try:
                                    _sm_cur_text = (
                                        st.session_state.get(f"sm_ed_{_sm_stem}")
                                        or _sm_ap.read_text(encoding="utf-8", errors="replace")
                                    )
                                    _sm_rev_result = revise_draft(_sm_cur_text, WORKSPACE_ROOT)
                                    _sm_rev_text = _sm_rev_result["revised_text"]
                                    _sm_out_dir = WORKSPACE_ROOT / "outputs"
                                    _sm_out_dir.mkdir(exist_ok=True)
                                    (_sm_out_dir / f"{_sm_stem}_revised.md").write_text(
                                        _sm_rev_text, encoding="utf-8"
                                    )
                                    _sm_new_vers = _sm_push_version(
                                        _sm_ap, _sm_rev_text, "Revised", "Revised"
                                    )
                                    st.session_state[_sm_ver_key] = _sm_new_vers
                                    st.session_state[f"sm_ed_{_sm_stem}"] = _sm_rev_text
                                    st.session_state[_sm_status_key] = "Revised"
                                    st.success("Revision complete.")
                                    st.rerun()
                                except Exception as _sm_rev_e:
                                    st.error(f"Revise failed: {_sm_rev_e}")

                # Save Version
                with _sm_a3:
                    if st.button("Save Version", key="sm_save_ver_btn", use_container_width=True):
                        if _sm_cur_ver is None:
                            _sm_live = st.session_state.get(f"sm_ed_{_sm_stem}", "")
                            if _sm_live.strip():
                                _sm_ap.write_text(_sm_live, encoding="utf-8")
                                _sm_vn = len(st.session_state.get(_sm_ver_key, [])) + 1
                                _sm_new_vers = _sm_push_version(
                                    _sm_ap,
                                    _sm_live,
                                    f"v{_sm_vn} Manual",
                                    st.session_state.get(_sm_status_key, "Draft"),
                                )
                                st.session_state[_sm_ver_key] = _sm_new_vers
                                st.success(f"v{_sm_vn} saved.")
                                st.rerun()
                            else:
                                st.info("Nothing to save.")
                        else:
                            st.info("Switch to 'Live edit' to save a new version.")

                # Lock / Unlock
                with _sm_a4:
                    if _sm_is_locked:
                        if st.button("Unlock", key="sm_unlock_btn", use_container_width=True):
                            st.session_state[_sm_status_key] = "Revised"
                            st.rerun()
                    else:
                        if st.button("Lock Scene", key="sm_lock_btn", use_container_width=True):
                            st.session_state[_sm_status_key] = "Locked"
                            st.rerun()

                # ── Secondary row ────────────────────────────────────────────
                _sm_b1, _sm_b2, _sm_b3 = st.columns([1, 1, 2])
                with _sm_b1:
                    if st.button(
                        "Compare Versions",
                        key="sm_compare_btn",
                        disabled=len(_sm_versions) < 2,
                    ):
                        st.session_state["sm_compare_open"] = not st.session_state.get(
                            "sm_compare_open", False
                        )
                with _sm_b2:
                    if st.button(
                        "Save to file",
                        key="sm_save_file_btn",
                        disabled=_sm_is_locked,
                    ):
                        _sm_live = st.session_state.get(f"sm_ed_{_sm_stem}", "")
                        if _sm_live.strip():
                            _sm_ap.write_text(_sm_live, encoding="utf-8")
                            st.success("Saved to file.")

                # ── Version comparison panel ──────────────────────────────────
                if st.session_state.get("sm_compare_open") and len(_sm_versions) >= 2:
                    st.markdown("---")
                    st.markdown("**Compare Versions**")
                    _sm_vc1, _sm_vc2 = st.columns(2)
                    with _sm_vc1:
                        _sm_va = st.selectbox(
                            "Version A",
                            range(len(_sm_versions)),
                            format_func=lambda i: f"v{i+1} — {_sm_versions[i]['label']}",
                            key="sm_compare_a",
                        )
                        st.text_area(
                            "", value=_sm_versions[_sm_va]["text"],
                            height=280, disabled=True, key="sm_cmp_a_text",
                        )
                    with _sm_vc2:
                        _sm_vb = st.selectbox(
                            "Version B",
                            range(len(_sm_versions)),
                            format_func=lambda i: f"v{i+1} — {_sm_versions[i]['label']}",
                            index=min(1, len(_sm_versions) - 1),
                            key="sm_compare_b",
                        )
                        st.text_area(
                            "", value=_sm_versions[_sm_vb]["text"],
                            height=280, disabled=True, key="sm_cmp_b_text",
                        )

                # ── Lint results from last generation ─────────────────────────
                _sm_pd = st.session_state.get("_post_draft", {})
                if _sm_pd and (
                    _sm_pd.get("style_violations") or _sm_pd.get("continuity_violations")
                ):
                    with st.expander("Lint from last draft", expanded=False):
                        _sm_lc1, _sm_lc2 = st.columns(2)
                        with _sm_lc1:
                            st.markdown("**Style**")
                            render_violations(_sm_pd.get("style_violations", []), "style")
                        with _sm_lc2:
                            st.markdown("**Continuity**")
                            render_violations(_sm_pd.get("continuity_violations", []), "continuity")

    # =========================================================================
    # RIGHT: Context Panel
    # =========================================================================
    with sm_col_ctx:
        # Load trajectory
        _sm_traj = None
        try:
            _sm_traj = load_trajectory_state(WORKSPACE_ROOT)
        except Exception:
            pass

        # ── STORY STATE ──────────────────────────────────────────────────────
        with st.expander("Story State", expanded=True):
            if _sm_traj:
                _sm_phx = _sm_traj.phoenix
                _sm_him = _sm_traj.him

                def _sm_arrow(v, lo, hi, flip=False):
                    mid = (lo + hi) / 2.0
                    if v > mid:
                        css = "sm-dn" if flip else "sm-up"
                        return f'<span class="{css}">↑</span>'
                    elif v < mid:
                        css = "sm-up" if flip else "sm-dn"
                        return f'<span class="{css}">↓</span>'
                    return '<span class="sm-neutral">→</span>'

                def _sm_sig(label, value_str, trend=""):
                    return (
                        f'<div class="sm-signal-row">'
                        f'<span class="sm-signal-label">{label}</span>'
                        f'<span>{trend}&thinsp;{value_str}</span>'
                        f'</div>'
                    )

                _sm_html = ""
                _sm_html += _sm_sig(
                    "Trust",
                    f"{_sm_phx.trust_delta:+.2f}",
                    _sm_arrow(_sm_phx.trust_delta, -1, 1),
                )
                _sm_html += _sm_sig(
                    "Control Confidence",
                    f"{_sm_him.control_confidence:.2f}",
                    _sm_arrow(_sm_him.control_confidence, 0, 1),
                )
                _sm_html += _sm_sig(
                    "Attachment Risk",
                    f"{_sm_him.attachment_risk:.2f}",
                    _sm_arrow(_sm_him.attachment_risk, 0, 1, flip=True),
                )
                _sm_html += _sm_sig(
                    "Defiance",
                    f"{_sm_phx.defiance_vs_compliance:+.2f}",
                    _sm_arrow(_sm_phx.defiance_vs_compliance, -1, 1),
                )
                _sm_html += _sm_sig(
                    "Fatigue",
                    f"{_sm_phx.fatigue:.2f}",
                    _sm_arrow(_sm_phx.fatigue, 0, 1, flip=True),
                )
                _sm_html += _sm_sig(
                    "Curiosity Escalation",
                    f"{_sm_phx.curiosity_escalation:.2f}",
                    _sm_arrow(_sm_phx.curiosity_escalation, 0, 1),
                )

                # Phase / regime
                _sm_mp = getattr(_sm_traj, "meta_phase", None)
                if _sm_mp:
                    _sm_html += _sm_sig("Phase", str(getattr(_sm_mp, "regime", "—")))

                # Protocol Pressure derived from operational_caution
                _sm_oc = _sm_him.operational_caution
                if _sm_oc > 0.6:
                    _sm_press = '<span class="sm-hi">HIGH</span>'
                elif _sm_oc > 0.3:
                    _sm_press = '<span class="sm-neutral">MODERATE</span>'
                else:
                    _sm_press = '<span class="sm-up">LOW</span>'
                _sm_html += _sm_sig("Protocol Pressure", "", _sm_press)

                st.markdown(_sm_html, unsafe_allow_html=True)
            else:
                st.caption("No trajectory state loaded.")
                st.caption("Generate a scene to build trajectory.")

        # ── INEVITABLE PRESSURES ─────────────────────────────────────────────
        with st.expander("Inevitable Pressures", expanded=True):
            if _sm_ledger and _sm_traj:
                # Next must-event from PTE
                _sm_pte = getattr(_sm_traj, "pte_pending", None)
                if _sm_pte:
                    st.markdown(
                        f'<div class="sm-pressure-block">'
                        f'<span class="sm-pressure-label">Next Must Event</span>'
                        f'{_sm_pte.type}</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        '<div class="sm-pressure-block">'
                        '<span class="sm-pressure-label">Next Must Event</span>'
                        'none pending</div>',
                        unsafe_allow_html=True,
                    )

                # Institutional caution level
                _sm_inst = _sm_traj.him.operational_caution
                _sm_inst_str = (
                    "rising" if _sm_inst > 0.55 else
                    "stable" if _sm_inst > 0.3 else "low"
                )
                st.markdown(
                    f'<div class="sm-pressure-block">'
                    f'<span class="sm-pressure-label">Institutional Caution</span>'
                    f'{_sm_inst_str}</div>',
                    unsafe_allow_html=True,
                )

                # Attachment risk level
                _sm_att = _sm_traj.him.attachment_risk
                _sm_att_str = (
                    "high risk" if _sm_att > 0.6 else
                    "moderate" if _sm_att > 0.35 else "low"
                )
                st.markdown(
                    f'<div class="sm-pressure-block">'
                    f'<span class="sm-pressure-label">Attachment Risk</span>'
                    f'{_sm_att_str}</div>',
                    unsafe_allow_html=True,
                )

                # Privacy / time window from time_of_day
                _sm_tod_raw = (_sm_ledger.time_of_day or "").lower()
                _sm_priv = (
                    "narrow — late night" if any(x in _sm_tod_raw for x in ("late night", "night"))
                    else "open" if any(x in _sm_tod_raw for x in ("morning", "afternoon", "midday"))
                    else "moderate"
                )
                st.markdown(
                    f'<div class="sm-pressure-block">'
                    f'<span class="sm-pressure-label">Privacy Window</span>'
                    f'{_sm_priv}</div>',
                    unsafe_allow_html=True,
                )

                # Unresolved threads count
                _sm_threads = getattr(_sm_traj, "unresolved_threads", []) or []
                if _sm_threads:
                    st.markdown(
                        f'<div class="sm-pressure-block">'
                        f'<span class="sm-pressure-label">Open Threads</span>'
                        f'{len(_sm_threads)} unresolved</div>',
                        unsafe_allow_html=True,
                    )
            else:
                st.caption("—")

        # ── ACTIVE CONSTRAINTS ───────────────────────────────────────────────
        with st.expander("Active Constraints", expanded=False):
            # Texture profile
            _sm_tex_str_val = st.session_state.get("texture_strength", 2)
            _sm_tex_lbl = {0: "Off", 1: "Low", 2: "Moderate", 3: "Rich"}.get(_sm_tex_str_val, "?")
            st.markdown(
                f'<span class="sm-constraint-chip">Texture: {_sm_tex_lbl}</span>',
                unsafe_allow_html=True,
            )

            # Blacklist
            _sm_bl_path = WORKSPACE_ROOT / "banned_phrases.yaml"
            if _sm_bl_path.exists():
                st.markdown(
                    '<span class="sm-constraint-chip">Blacklist: Active</span>',
                    unsafe_allow_html=True,
                )

            # Phase chip
            if _sm_traj:
                _sm_mp2 = getattr(_sm_traj, "meta_phase", None)
                if _sm_mp2:
                    st.markdown(
                        f'<span class="sm-constraint-chip">'
                        f'Phase: {getattr(_sm_mp2, "regime", "—")}</span>',
                        unsafe_allow_html=True,
                    )

            st.markdown("")  # spacing

            # Behavior constraints from trajectory
            if _sm_traj:
                try:
                    _sm_bc = compile_behavior_constraints(_sm_traj)
                    if not _sm_bc.is_empty():
                        if _sm_bc.required_beats:
                            st.markdown("**Required beats**")
                            for _smb in _sm_bc.required_beats:
                                st.caption(f"• {_smb}")
                        if _sm_bc.forbidden_beats:
                            st.markdown("**Forbidden beats**")
                            for _smb in _sm_bc.forbidden_beats:
                                st.caption(f"✕ {_smb}")
                        if _sm_bc.tone_modifiers:
                            st.markdown("**Tone**")
                            for _smt in _sm_bc.tone_modifiers:
                                st.caption(f"» {_smt}")
                    else:
                        st.caption("No active constraints.")
                except Exception:
                    st.caption("Constraints unavailable.")
            else:
                st.caption("No trajectory loaded.")

        # ── QUICK TOOLS ──────────────────────────────────────────────────────
        with st.expander("Quick Tools", expanded=False):
            # Reload state from disk
            if st.button("↻ Reload State", key="sm_qt_reload", use_container_width=True):
                if "_adv_loaded" in st.session_state:
                    del st.session_state["_adv_loaded"]
                _invalidate_config_cache()
                st.rerun()

            # Scene Check — opens critic dialog
            _sm_ap_for_check = st.session_state.get(_SM_ACTIVE_KEY, "")
            if st.button("🧪 Scene Check", key="sm_qt_critic", use_container_width=True):
                _sm_check_text = ""
                if _sm_ap_for_check:
                    _sm_check_ap = Path(_sm_ap_for_check)
                    _sm_check_text = st.session_state.get(
                        f"sm_ed_{_sm_check_ap.stem}",
                        _sm_check_ap.read_text(encoding="utf-8", errors="replace")
                        if _sm_check_ap.exists() else "",
                    )
                _sm_critic_dialog(_sm_check_text)

            # Force Must Event
            if _sm_traj:
                _sm_has_pte = getattr(_sm_traj, "pte_pending", None) is not None
                if st.button(
                    "⚡ Force Must Event",
                    key="sm_qt_force_must",
                    use_container_width=True,
                    disabled=_sm_has_pte,
                ):
                    try:
                        _sm_scored_qt = score_scenarios(_sm_traj)
                        _sm_chosen_qt = select_primary_scenario(_sm_scored_qt)
                        if _sm_chosen_qt:
                            _sm_traj.pte_pending = _sm_chosen_qt
                            save_trajectory_state(_sm_traj, WORKSPACE_ROOT)
                            st.success(f"Must event set: {_sm_chosen_qt.type}")
                            st.rerun()
                        else:
                            st.info("No scenario available to force.")
                    except Exception as _sm_qt_e:
                        st.error(f"Failed: {_sm_qt_e}")

            st.caption("Full trajectory data → Trajectory tab")


# ---- New Scene -----------------------------------------------------------
with tab_write:
    st.subheader("Create & edit a scene")

    title = st.text_input("Scene title", value="Untitled Scene")
    st.caption(
        "The title becomes the filename. You can use any name — scenes "
        "don't have to be numbered or written in order."
    )
    if st.button("Create scene"):
        scene_path = _create_scene_from_state(title)
        st.success(f"Created `{scene_path.name}`")
        st.rerun()

    # List existing scenes for editing
    scenes = list_scenes()
    if scenes:
        chosen = st.selectbox("Edit scene", scenes, format_func=lambda p: p.name)
        content = chosen.read_text(encoding="utf-8", errors="replace")
        edited = st.text_area("Scene content", value=content, height=400, key=f"edit_{chosen.name}")
        if st.button("Save", key=f"save_{chosen.name}"):
            chosen.write_text(edited, encoding="utf-8")
            st.success("Saved.")

# ---- Advance State -------------------------------------------------------

# Time-of-day options used by the Advance State form.
from harness.time_utils import TOD_OPTIONS as _TOD_OPTIONS, advance_tod as _advance_tod, increment_day as _increment_day


def _load_adv_from_file():
    """Read state.yaml and push every value into session_state so widgets
    reflect the file contents (not stale user edits).

    IMPORTANT: This must only be called BEFORE widget rendering (i.e. before
    the tab_advance block), never after — Streamlit forbids setting widget-
    bound session_state keys after the widget has been rendered.
    """
    state_path = WORKSPACE_ROOT / "state.yaml"
    ledger = load_continuity_ledger(state_path)
    transport = ledger.transport_last_leg or {}
    phys = ledger.physical_constraints or {"injuries": [], "restraints": [], "fatigue": []}

    st.session_state["adv_location"] = ledger.location_current
    st.session_state["adv_location_prev"] = ledger.location_previous or ledger.location_current
    st.session_state["adv_vehicle"] = transport.get("vehicle", "")
    st.session_state["adv_from"] = transport.get("from", "")
    st.session_state["adv_to"] = transport.get("to", "")
    st.session_state["adv_duration"] = transport.get("duration", "")
    st.session_state["adv_tod"] = (
        ledger.time_of_day if ledger.time_of_day in _TOD_OPTIONS else _TOD_OPTIONS[0]
    )
    st.session_state["adv_day"] = ledger.date_or_day_count
    st.session_state["adv_elapsed"] = ledger.elapsed_time_since_last_scene
    st.session_state["adv_who"] = ", ".join(ledger.who_present)
    st.session_state["adv_rel_elapsed"] = ledger.relationship_elapsed_time or ""
    st.session_state["adv_rel_contact"] = ledger.relationship_last_contact or ""
    st.session_state["adv_rel_note"] = ledger.relationship_status_note or ""
    st.session_state["adv_injuries"] = ", ".join(phys.get("injuries", []))
    st.session_state["adv_restraints"] = ", ".join(phys.get("restraints", []))
    st.session_state["adv_fatigue"] = ", ".join(phys.get("fatigue", []))
    st.session_state["adv_persistent_objects"] = "\n".join(ledger.persistent_objects)
    st.session_state["adv_objects"] = "\n".join(ledger.devices_and_objects_in_scene)
    st.session_state["adv_goal"] = ledger.scene_goal
    st.session_state["adv_tone"] = ledger.tone_profile
    st.session_state["_adv_loaded"] = True


# Seed session state from file on first run, or after a save/reload request.
if "_adv_loaded" not in st.session_state:
    _load_adv_from_file()

with tab_advance:
    st.subheader("Advance State")
    st.caption(
        "Use this form to edit and save `workspace/state.yaml` directly."
    )

    st.subheader("Advance state for next scene")
    st.caption(
        "After you finish a scene, update the fields that changed here. "
        "Only touch what actually changed — everything else carries over. "
        "The top three fields (where, when, who) are the most important."
    )

    _adv_col_reload, _adv_col_spacer = st.columns([1, 5])
    with _adv_col_reload:
        if st.button("Reload from file", key="adv_reload"):
            del st.session_state["_adv_loaded"]
            _invalidate_config_cache()
            st.rerun()

    # == ESSENTIALS (always visible) ==
    st.markdown("#### Where, when, who")
    st.caption("The three things that change most often between scenes.")
    _location_options = list_world_locations()
    _curr_loc_value = st.session_state.get("adv_location", "")
    _prev_loc_value = st.session_state.get("adv_location_prev", "")
    for _v in (_curr_loc_value, _prev_loc_value):
        if _v and _v not in _location_options:
            _location_options.insert(0, _v)
    if not _location_options:
        _location_options = [_curr_loc_value or "Unknown"]

    col_loc1, col_loc2 = st.columns(2)
    with col_loc1:
        adv_location = st.selectbox(
            "Current location",
            _location_options,
            index=_location_options.index(_curr_loc_value) if _curr_loc_value in _location_options else 0,
            key="adv_location",
            help="Where is the next scene set?",
        )
    with col_loc2:
        adv_location_prev = st.selectbox(
            "Previous location",
            _location_options,
            index=_location_options.index(_prev_loc_value) if _prev_loc_value in _location_options else 0,
            key="adv_location_prev",
            help="Auto-filled from the last scene's location.",
        )

    col_time1, col_time2, col_time3 = st.columns(3)
    with col_time1:
        adv_tod = st.selectbox(
            "Time of day",
            _TOD_OPTIONS,
            key="adv_tod",
        )
    with col_time2:
        adv_day = st.text_input("Day count", key="adv_day")
    with col_time3:
        adv_elapsed = st.text_input(
            "Time since last scene",
            key="adv_elapsed",
            help="e.g. '30 minutes', '2 hours', 'overnight'",
        )

    adv_who = st.text_input(
        "Who is present (comma-separated)",
        key="adv_who",
        help="Characters in the room. The continuity linter checks these names appear in the draft.",
    )

    # == SCENE DIRECTION ==
    st.markdown("#### Scene direction")
    st.caption("What the next scene is driving toward.")
    adv_goal = st.text_input(
        "Scene goal",
        key="adv_goal",
        help="One-line intent, e.g. 'Establish first eye contact between Putin and Phoenix'",
    )
    adv_tone = st.text_input(
        "Tone profile",
        key="adv_tone",
        help="e.g. 'restrained, observational, unsentimental'",
    )

    # == LESS-FREQUENT FIELDS (collapsed by default) ==
    with st.expander("Transport — only if characters traveled between scenes"):
        col_t1, col_t2, col_t3, col_t4 = st.columns(4)
        with col_t1:
            adv_vehicle = st.text_input("Vehicle", key="adv_vehicle")
        with col_t2:
            adv_from = st.text_input("From", key="adv_from")
        with col_t3:
            adv_to = st.text_input("To", key="adv_to")
        with col_t4:
            adv_duration = st.text_input("Duration", key="adv_duration")

    with st.expander("Relationship tracker"):
        st.caption("How the central relationship has evolved.")
        col_r1, col_r2 = st.columns(2)
        with col_r1:
            adv_rel_elapsed = st.text_input(
                "Time since first contact",
                key="adv_rel_elapsed",
            )
        with col_r2:
            adv_rel_contact = st.text_input(
                "Last contact",
                key="adv_rel_contact",
                help="What form did the last interaction take?",
            )
        adv_rel_note = st.text_input(
            "Status note",
            key="adv_rel_note",
            help="Brief summary of relationship state, e.g. 'no contact; Phoenix is unaware'",
        )

    with st.expander("Physical constraints"):
        st.caption("Injuries, restraints, or fatigue that limit what characters can do.")
        adv_injuries = st.text_input(
            "Injuries (comma-separated, or blank)",
            key="adv_injuries",
        )
        adv_restraints = st.text_input(
            "Restraints (comma-separated, or blank)",
            key="adv_restraints",
        )
        adv_fatigue = st.text_input(
            "Fatigue (comma-separated, or blank)",
            key="adv_fatigue",
        )

    with st.expander("Objects"):
        st.caption(
            "**Persistent** objects follow characters between scenes (e.g. a phone, "
            "a document). **Scene** objects are specific to this location and reset."
        )
        adv_persistent_objects = st.text_area(
            "Persistent objects (one per line)",
            height=80,
            key="adv_persistent_objects",
        )
        adv_objects = st.text_area(
            "Scene objects (one per line)",
            height=100,
            key="adv_objects",
        )

    # == SAVE ==
    st.divider()
    if st.button("Save state", key="adv_save", type="primary"):
        def _split_csv(s: str) -> list:
            return [x.strip() for x in s.split(",") if x.strip()] if s.strip() else []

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
