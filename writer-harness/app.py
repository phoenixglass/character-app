"""Streamlit web UI for the Writing Harness."""

import os
import time
import traceback
import yaml
import streamlit as st
from datetime import date, datetime, timezone
from pathlib import Path
from copy import deepcopy

# ---------------------------------------------------------------------------
# Bootstrap: resolve workspace root BEFORE importing harness internals so the
# settings singleton picks up any env-var override we set here.
# ---------------------------------------------------------------------------
_default_workspace = Path(__file__).resolve().parent / "workspace"
WORKSPACE_ROOT = Path(os.environ.get("WORKSPACE_ROOT", str(_default_workspace)))
os.environ.setdefault("WORKSPACE_ROOT", str(WORKSPACE_ROOT))

from harness.config import Settings
from harness.models import ContinuityLedger, LintViolation, TexturePolicy, SceneTexture
from harness.pipelines.draft import (
    draft_scene,
    draft_summary,
    load_continuity_ledger,
    extract_seed_text,
)
from harness.pipelines.simulate import simulate_scene
from harness.critic.models import SimulatorConfig
from harness.scene_texture import (
    generate_scene_texture,
    load_location_yaml,
    infer_site_type,
    TextureMemory,
)
from harness.scene_texture_validate import validate_texture
from harness.pipelines.revise import revise_draft
from harness.lint.rules import load_style_rules, load_banned_phrases
from harness.lint.style import lint_style
from harness.lint.continuity import lint_continuity
from harness.feedback import (
    compute_corrections,
    store_corrections,
    correction_count,
    store_memory_note,
    memory_note_count,
    import_scene_examples,
    scene_example_count,
)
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


def _safe_load_yaml(path: Path, *, default, expected_type: type):
    """Load YAML from disk, returning `default` on parse/type/read errors."""
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            parsed = yaml.safe_load(f)
    except (OSError, yaml.YAMLError):
        return default

    if parsed is None:
        return default
    if not isinstance(parsed, expected_type):
        return default
    return parsed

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


def _save_ui_settings(provider: str, api_key: str, model: str, max_tokens: int):
    """Persist sidebar settings to disk so they survive page reloads."""
    data = {
        "provider": provider,
        "api_key": api_key,
        "model_name": model,
        "max_tokens": max_tokens,
        # Imagination Layer settings
        "texture_enabled": st.session_state.get("texture_enabled", True),
        "texture_strength": st.session_state.get("texture_strength", 2),
        "texture_surprise_budget": st.session_state.get("texture_surprise_budget", 2),
    }
    _SETTINGS_PATH.write_text(yaml.dump(data, default_flow_style=False), encoding="utf-8")


def _invalidate_config_cache():
    """Clear cached Config-tab text areas so they re-read from disk on next render."""
    for key in list(st.session_state.keys()):
        if key.startswith("cfg_") or key.startswith("_cfg_sig_"):
            del st.session_state[key]


def list_scenes() -> list[Path]:
    scenes_dir = WORKSPACE_ROOT / "scenes"
    if not scenes_dir.exists():
        return []
    return sorted(scenes_dir.glob("*.md"))


def list_outputs() -> list[Path]:
    output_dir = WORKSPACE_ROOT / "outputs"
    if not output_dir.exists():
        return []
    return sorted(output_dir.glob("*.md"))


def list_external_state_snapshots() -> list[Path]:
    """Find state snapshot YAML files from common author folders."""
    candidate_dirs = [
        Path(r"C:\Users\phogo\OneDrive\Writing Harness"),
        Path.home() / "OneDrive" / "Writing Harness",
        WORKSPACE_ROOT,
    ]
    paths: list[Path] = []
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


def _score_badge(label: str, value: float, invert: bool = False) -> str:
    """Return an HTML badge coloured by score quality."""
    display = value if not invert else (1.0 - value)
    if display >= 0.75:
        bg, fg = "#e8f5e9", "#2e7d32"
    elif display >= 0.50:
        bg, fg = "#fff8e1", "#f57f17"
    else:
        bg, fg = "#ffebee", "#c62828"
    return (
        f'<span style="background:{bg};color:{fg};padding:2px 8px;'
        f'border-radius:3px;font-size:0.75rem;font-family:Inter,sans-serif;'
        f'font-weight:500;">{label}: {value:.2f}</span>'
    )


def _render_critic_report(simulator_result) -> None:
    """Render a Critic Report panel for the Writing Simulator output."""
    if simulator_result is None:
        return

    from harness.critic.models import SimulatorResult

    result: SimulatorResult = simulator_result

    verdict_color = "#2e7d32" if result.passed_on_iteration >= 0 else "#b71c1c"
    verdict_text = (
        f"PASSED on iteration {result.passed_on_iteration}"
        if result.passed_on_iteration >= 0
        else f"DID NOT PASS — used best of {result.total_iterations} iterations"
    )

    with st.expander("Critic Report (Writing Simulator)", expanded=True):
        st.markdown(
            f'<div style="font-family:Inter,sans-serif;font-size:0.72rem;'
            f'text-transform:uppercase;letter-spacing:0.1em;color:#888;'
            f'margin-bottom:0.5rem;">Editorial loop result</div>',
            unsafe_allow_html=True,
        )
        st.markdown(
            f'<div style="font-weight:600;color:{verdict_color};'
            f'font-family:Inter,sans-serif;font-size:0.9rem;'
            f'margin-bottom:1rem;">{verdict_text}</div>',
            unsafe_allow_html=True,
        )

        # Show scores for each iteration
        for record in result.versions:
            cr = record.critic_report
            iter_label = f"v{record.version}" + (" ✓" if cr.passed else " ✗")
            with st.expander(iter_label, expanded=(record == result.versions[-1])):
                # Score badges
                badges_html = " &ensp; ".join([
                    _score_badge("voice", cr.voice_score),
                    _score_badge("anti-cheese", cr.anti_cheese_score),
                    _score_badge("char. plausibility", cr.character_plausibility),
                    _score_badge("env. plausibility", cr.environmental_plausibility),
                    _score_badge("subtext", cr.subtext_density),
                    _score_badge("exposition leak", cr.exposition_leak, invert=True),
                    _score_badge("constraint", cr.constraint_compliance),
                ])
                st.markdown(badges_html, unsafe_allow_html=True)
                st.markdown("")

                # Genre leakage
                gl = cr.genre_leakage
                gl_html = " &ensp; ".join([
                    _score_badge("romance leak", gl.romance, invert=True),
                    _score_badge("thriller leak", gl.thriller, invert=True),
                    _score_badge("MFA leak", gl.mfa_workshop, invert=True),
                ])
                st.markdown(gl_html, unsafe_allow_html=True)
                st.markdown("")

                # Hard gates
                gate_col1, gate_col2 = st.columns(2)
                with gate_col1:
                    irrev_icon = "✓" if cr.irreversibility == "pass" else "✗"
                    st.caption(f"Irreversibility: {irrev_icon} {cr.irreversibility}")
                    if cr.missing_required_beats:
                        st.caption(f"Missing beats: {len(cr.missing_required_beats)}")
                        for b in cr.missing_required_beats[:3]:
                            st.caption(f"  • {b[:80]}")
                with gate_col2:
                    if cr.prohibited_moves_found:
                        st.caption(
                            f"Prohibited moves found: {len(cr.prohibited_moves_found)}"
                        )
                        for m in cr.prohibited_moves_found[:3]:
                            st.caption(f"  • {m[:80]}")
                    if cr.required_beats_found:
                        st.caption(f"Required beats present: {len(cr.required_beats_found)}")

                # Fail reasons
                if cr.fail_reasons:
                    st.markdown(
                        '<span style="color:#b71c1c;font-family:Inter,sans-serif;'
                        'font-size:0.78rem;font-weight:600;">FAIL REASONS</span>',
                        unsafe_allow_html=True,
                    )
                    for reason in cr.fail_reasons:
                        st.caption(f"  • {reason}")

                # Flagged sentences
                block_flags = [s for s in cr.sentences_to_fix if s.severity == "block"]
                tighten_flags = [s for s in cr.sentences_to_fix if s.severity == "tighten"]

                if block_flags:
                    st.markdown(
                        '<span style="color:#c62828;font-family:Inter,sans-serif;'
                        'font-size:0.78rem;font-weight:600;">FLAGGED (BLOCK)</span>',
                        unsafe_allow_html=True,
                    )
                    for sf in block_flags[:10]:
                        st.markdown(
                            f'<div style="background:#fff3f3;border-left:3px solid #ef5350;'
                            f'padding:4px 8px;margin:2px 0;font-family:Inter,sans-serif;'
                            f'font-size:0.75rem;">'
                            f'<b>[{sf.suggestion_type}]</b> {sf.reason}<br>'
                            f'<span style="color:#555;font-style:italic;">'
                            f'&ldquo;{sf.span[:120]}&rdquo;</span></div>',
                            unsafe_allow_html=True,
                        )

                if tighten_flags:
                    st.markdown(
                        '<span style="color:#e65100;font-family:Inter,sans-serif;'
                        'font-size:0.78rem;font-weight:600;">FLAGGED (TIGHTEN)</span>',
                        unsafe_allow_html=True,
                    )
                    for sf in tighten_flags[:5]:
                        st.caption(f"  [{sf.suggestion_type}] {sf.reason}")

                # Rewrite plan (if any)
                if record.rewrite_plan and record.rewrite_plan.operations:
                    st.markdown(
                        '<span style="color:#1565c0;font-family:Inter,sans-serif;'
                        'font-size:0.78rem;font-weight:600;">REWRITE PLAN APPLIED</span>',
                        unsafe_allow_html=True,
                    )
                    st.caption(
                        f"  {len(record.rewrite_plan.operations)} operations · "
                        f"stability target {record.rewrite_plan.stability_target:.0%}"
                    )
                    for op in record.rewrite_plan.operations[:5]:
                        st.caption(f"  [{op.type}] {op.instruction[:100]}")


def _get_simulator_config() -> SimulatorConfig:
    """Build a SimulatorConfig from current session state."""
    return SimulatorConfig(
        enabled=st.session_state.get("simulator_enabled", False),
        max_iterations=st.session_state.get("simulator_iterations", 3),
        stability=st.session_state.get("simulator_stability", 0.85),
        show_critic_report=True,
    )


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



def _init_session_state() -> None:
    defaults = {
        "nav_section": "Write",
        "active_scene_id": None,
        "active_scene_title": "",
        "draft_text": "",
        "versions": [],
        "trajectory_state": {},
        "settings": {
            "provider": st.session_state.get("provider", "openai"),
            "model": st.session_state.get("model_name", "gpt-4o"),
            "max_tokens": st.session_state.get("max_tokens", 4000),
        },
        "busy": False,
        "last_error": "",
        "last_traceback": "",
        "last_call_durations": {},
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def _run_pipeline_call(label: str, fn):
    st.session_state["busy"] = True
    start = time.perf_counter()
    try:
        with st.spinner(label):
            result = fn()
        st.toast(f"✅ {label} complete")
        st.session_state["last_error"] = ""
        st.session_state["last_traceback"] = ""
        return result
    except Exception as exc:  # noqa: BLE001
        st.session_state["last_error"] = str(exc)
        st.session_state["last_traceback"] = traceback.format_exc()
        st.toast(f"❌ {label} failed: {exc}")
        return None
    finally:
        st.session_state["busy"] = False
        st.session_state["last_call_durations"][label] = round(time.perf_counter() - start, 3)


def render_write() -> None:
    st.subheader("Scene Mode")
    ledger = load_continuity_ledger(WORKSPACE_ROOT / "state.yaml")
    present = ", ".join(ledger.who_present) if ledger.who_present else "—"
    st.markdown(
        f"**Project** writer-harness | **Scene** {st.session_state.get('active_scene_title') or '—'} | "
        f"**Location** {ledger.location_current} | **Time** {ledger.time_of_day} · {ledger.date_or_day_count} | "
        f"**Present** {present} | **Goal** {ledger.scene_goal or '—'}"
    )

    left, center, right = st.columns([1.2, 2.2, 1.2])
    scenes = list_scenes()

    with left:
        st.caption("Scenes")
        new_title = st.text_input("Create scene", key="write_new_scene_title")
        if st.button("Create", key="write_scene_create") and new_title.strip():
            scene_path = _create_scene_from_state(new_title.strip())
            st.session_state["active_scene_id"] = scene_path.name
            st.session_state["active_scene_title"] = scene_path.stem
            st.session_state["draft_text"] = scene_path.read_text(encoding="utf-8", errors="replace")
            st.toast(f"Created {scene_path.name}")

        selected = st.selectbox(
            "Scene list",
            options=[p.name for p in scenes] if scenes else [""],
            key="write_scene_picker",
            label_visibility="collapsed",
        )
        if selected:
            sel_path = WORKSPACE_ROOT / "scenes" / selected
            st.session_state["active_scene_id"] = selected
            st.session_state["active_scene_title"] = sel_path.stem
            if st.session_state["draft_text"] == "":
                st.session_state["draft_text"] = sel_path.read_text(encoding="utf-8", errors="replace")

    with center:
        st.session_state["draft_text"] = st.text_area(
            "Scene editor",
            value=st.session_state["draft_text"],
            height=520,
            key="write_draft_editor_widget",
        )

    with right:
        with st.expander("Context", expanded=True):
            traj = load_trajectory_state(WORKSPACE_ROOT)
            constraints = compile_behavior_constraints(traj)
            st.write("**Trajectory deltas**")
            st.json(traj.model_dump().get("meta_phase", {}))
            st.write("**Constraints**")
            st.code(constraints or "—")
            st.write("**Texture profile summary**")
            st.write(f"Strength: {st.session_state.get('texture_strength', 2)}")
            st.write("**Privacy/protocol pressure**")
            st.write(getattr(traj.meta_phase, "rule_overrides", {}) or "—")

    a1, a2, a3, a4 = st.columns(4)
    with a1:
        if st.button("Generate Draft", use_container_width=True, key="write_generate"):
            scene_id = st.session_state.get("active_scene_id")
            if scene_id:
                result = _run_pipeline_call("Generate Draft", lambda: draft_scene(WORKSPACE_ROOT / "scenes" / scene_id))
                if result:
                    st.session_state["draft_text"] = result["draft_text"]
            else:
                st.toast("Select or create a scene first")
    with a2:
        if st.button("Revise", use_container_width=True, key="write_revise"):
            result = _run_pipeline_call("Revise", lambda: revise_draft(st.session_state["draft_text"], WORKSPACE_ROOT))
            if result:
                st.session_state["draft_text"] = result["revised_text"]
    with a3:
        if st.button("Save Version", use_container_width=True, key="write_save_version"):
            st.session_state["versions"].append(st.session_state["draft_text"])
            scene_id = st.session_state.get("active_scene_id")
            if scene_id:
                (WORKSPACE_ROOT / "scenes" / scene_id).write_text(st.session_state["draft_text"], encoding="utf-8")
            st.toast("Version saved")
    with a4:
        if st.button("Compare", use_container_width=True, key="write_compare"):
            if st.session_state["versions"]:
                st.code(st.session_state["versions"][-1][:1000])


def render_revise() -> None:
    st.subheader("Revise")
    st.session_state["draft_text"] = st.text_area("Draft", st.session_state["draft_text"], height=400, key="revise_draft_widget")
    if st.button("Run Revise", key="revise_run"):
        result = _run_pipeline_call("Revise", lambda: revise_draft(st.session_state["draft_text"], WORKSPACE_ROOT))
        if result:
            st.session_state["draft_text"] = result["revised_text"]


def render_world() -> None:
    st.subheader("World & Lore")
    upload = st.file_uploader("Upload lore/state file", key="world_file_upload")
    if upload is not None:
        st.caption(f"Selected: {upload.name} ({upload.size} bytes)")
        if st.button("Process Upload", key="world_process_upload"):
            def _process_upload():
                target = WORKSPACE_ROOT / "lore" / upload.name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(upload.getbuffer())
                return target
            saved = _run_pipeline_call("Process Upload", _process_upload)
            if saved:
                st.toast(f"Saved {saved.name}")


def render_lint() -> None:
    st.subheader("Scene Check")
    txt = st.text_area("Text to lint", st.session_state["draft_text"], height=320, key="lint_text_widget")
    if st.button("Run Lint", key="lint_run"):
        ledger = load_continuity_ledger(WORKSPACE_ROOT / "state.yaml")
        style = lint_style(txt, load_banned_phrases(WORKSPACE_ROOT / "banned_phrases.yaml"), scene_location=ledger.location_current)
        continuity = lint_continuity(txt, ledger)
        render_violations(style, "Style")
        render_violations(continuity, "Continuity")


def render_config() -> None:
    st.subheader("Settings")
    provider = st.selectbox("Provider", ["openai", "anthropic"], key="settings_provider_widget")
    model = st.text_input("Model", value=st.session_state["settings"].get("model", "gpt-4o"), key="settings_model_widget")
    max_tokens = st.number_input("Max tokens", min_value=256, max_value=16000, value=int(st.session_state["settings"].get("max_tokens", 4000)), key="settings_tokens_widget")
    if st.button("Save settings", key="settings_save"):
        _save_ui_settings(provider, st.session_state.get("api_key", ""), model, int(max_tokens))
        st.session_state["settings"] = {"provider": provider, "model": model, "max_tokens": int(max_tokens)}
        st.toast("Settings saved")

    with st.expander("Diagnostics"):
        st.write("**last_error**", st.session_state.get("last_error", ""))
        st.code(st.session_state.get("last_traceback", "") or "No traceback")
        st.write("**session values**")
        st.json({
            "nav_section": st.session_state.get("nav_section"),
            "active_scene_id": st.session_state.get("active_scene_id"),
            "active_scene_title": st.session_state.get("active_scene_title"),
            "busy": st.session_state.get("busy"),
        })
        st.write("**last call durations**")
        st.json(st.session_state.get("last_call_durations", {}))


def render_outputs() -> None:
    st.subheader("Outputs")
    for output in list_outputs():
        st.write(output.name)


def render_trajectory() -> None:
    st.subheader("Story State")
    traj = load_trajectory_state(WORKSPACE_ROOT)
    st.session_state["trajectory_state"] = traj.model_dump()
    st.json(st.session_state["trajectory_state"])


def _render_router() -> None:
    _init_session_state()
    section = st.sidebar.radio(
        "Navigation",
        ["Write", "Revise", "World & Lore", "Scene Check", "Settings", "Outputs", "Story State"],
        index=0,
        key="nav_section",
    )
    if section == "Write":
        render_write()
    elif section == "Revise":
        render_revise()
    elif section == "World & Lore":
        render_world()
    elif section == "Scene Check":
        render_lint()
    elif section == "Settings":
        render_config()
    elif section == "Outputs":
        render_outputs()
    elif section == "Story State":
        render_trajectory()


_render_router()
st.stop()

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
(
    tab_write, tab_advance, tab_draft, tab_revise,
    tab_world, tab_lint, tab_config, tab_outputs, tab_trajectory,
) = st.tabs([
    "New Scene", "Advance State", "Draft", "Revise",
    "World", "Lint", "Config", "Outputs", "Trajectory",
])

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


_SCENE_MODE_OPTIONS = ["new_scene", "extend_scene", "same_time_new_location"]
_POWER_DYNAMICS_OPTIONS = [
    "principal controls environment",
    "negotiated meeting",
    "Phoenix under supervision",
    "adversarial",
    "ambiguous",
]


def _parse_elapsed_minutes(elapsed: str) -> int:
    text = (elapsed or "").strip().lower()
    if not text:
        return 0
    if "overnight" in text:
        return 8 * 60
    import re
    m = re.search(r"(\d+)", text)
    if not m:
        return 0
    value = int(m.group(1))
    if "hour" in text:
        return value * 60
    return value


def _compute_fatigue_strain(prev: int, elapsed: str, day_changed: bool = False) -> int:
    minutes = _parse_elapsed_minutes(elapsed)
    increment = 0
    if minutes > 0:
        increment = max(1, minutes // 120)
    if day_changed:
        increment += 1
    return max(0, int(prev or 0) + increment)


def _persist_world_state(*, state_path: Path, updates: dict) -> None:
    existing = _safe_load_yaml(state_path, default={}, expected_type=dict)

    merged = deepcopy(existing)
    merged.update(updates)

    with open(state_path, "w") as f:
        yaml.dump(merged, f, default_flow_style=False)


def _append_world_state_snapshot(scene_id: str, state_path: Path) -> None:
    """Append immutable scene snapshot history for continuity auditability."""
    current = _safe_load_yaml(state_path, default={}, expected_type=dict)

    history_path = WORKSPACE_ROOT / "world_state_history.yaml"
    history = []
    if history_path.exists():
        history = _safe_load_yaml(history_path, default=[], expected_type=list)

    history.append({
        "scene_id": scene_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "state": current,
    })

    with open(history_path, "w") as f:
        yaml.dump(history, f, default_flow_style=False)


def _apply_scene_mode_defaults(mode: str) -> None:
    """Apply canonical defaults based on continuation mode."""
    state_path = WORKSPACE_ROOT / "state.yaml"
    ledger = load_continuity_ledger(state_path)

    if mode == "extend_scene":
        st.session_state["adv_location_prev"] = ledger.location_current
        st.session_state["adv_location"] = ledger.location_current
        st.session_state["adv_tod"] = ledger.time_of_day if ledger.time_of_day in _TOD_OPTIONS else _TOD_OPTIONS[0]
        st.session_state["adv_day"] = ledger.date_or_day_count
        st.session_state["adv_elapsed"] = "0 minutes"
    elif mode == "same_time_new_location":
        st.session_state["adv_location_prev"] = ledger.location_current
        st.session_state["adv_tod"] = ledger.time_of_day if ledger.time_of_day in _TOD_OPTIONS else _TOD_OPTIONS[0]
        st.session_state["adv_day"] = ledger.date_or_day_count
        st.session_state["adv_elapsed"] = "0 minutes"
    else:  # new_scene
        next_tod = _advance_tod(ledger.time_of_day, steps=2)
        wrapped = (
            _TOD_OPTIONS.index(next_tod) < _TOD_OPTIONS.index(ledger.time_of_day)
            if ledger.time_of_day in _TOD_OPTIONS and next_tod in _TOD_OPTIONS
            else False
        )
        st.session_state["adv_location_prev"] = ledger.location_current
        st.session_state["adv_location"] = ledger.location_current
        st.session_state["adv_tod"] = next_tod
        st.session_state["adv_day"] = _increment_day(ledger.date_or_day_count) if wrapped else ledger.date_or_day_count
        st.session_state["adv_elapsed"] = "30 minutes"


def _record_scene_completion(scene_id: str) -> None:
    state_path = WORKSPACE_ROOT / "state.yaml"
    ledger = load_continuity_ledger(state_path)
    now = datetime.now(timezone.utc).isoformat()

    updates = {
        "last_scene_id": scene_id,
        "last_scene_generated_at": now,
        "last_known_locations": {
            "current": ledger.location_current,
            "previous": ledger.location_previous or ledger.location_current,
        },
        "location_previous": ledger.location_current,
        "location_current": ledger.location_current,
        "elapsed_time_since_last_scene": "0 minutes",
        "who_present": ledger.who_present,
        "devices_and_objects_in_scene": ledger.devices_and_objects_in_scene,
        "relationship_elapsed_time": ledger.relationship_elapsed_time or "",
        "relationship_last_contact": ledger.relationship_last_contact or "",
        "relationship_status_note": ledger.relationship_status_note or "",
        "physical_constraints": ledger.physical_constraints or {"injuries": [], "restraints": [], "fatigue": []},
        "unresolved_objects": ledger.unresolved_objects or ledger.devices_and_objects_in_scene,
        "open_threads": ledger.open_threads or ([ledger.scene_objective or ledger.scene_goal] if (ledger.scene_objective or ledger.scene_goal) else []),
        "fatigue_strain": _compute_fatigue_strain(ledger.fatigue_strain, ledger.elapsed_time_since_last_scene),
    }

    _persist_world_state(state_path=state_path, updates=updates)
    _append_world_state_snapshot(scene_id, state_path)


def _canon_summary(ledger: ContinuityLedger) -> str:
    present = ", ".join(ledger.who_present) if ledger.who_present else "No one recorded"
    constraints = ledger.physical_constraints or {}
    has_constraints = any(constraints.get(k) for k in ["injuries", "restraints", "fatigue"])
    constraints_text = "Physical constraints recorded." if has_constraints else "No physical constraints recorded."
    objective = ledger.scene_objective or ledger.scene_goal or "No objective recorded"
    unresolved = ", ".join(ledger.unresolved_objects) if ledger.unresolved_objects else "none"
    threads = ", ".join(ledger.open_threads) if ledger.open_threads else "none"
    return (
        f"Scene {ledger.last_scene_id or '(none)'}. {ledger.date_or_day_count}, {ledger.time_of_day}.\n"
        f"Location: {ledger.location_current} (prev: {ledger.location_previous or ledger.location_current}).\n"
        f"Present: {present}.\n"
        f"Objective: {objective}.\n"
        f"Unresolved objects: {unresolved}.\n"
        f"Open threads: {threads}.\n"
        f"{constraints_text}"
    )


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
    st.session_state["adv_strategic_goal"] = ledger.strategic_goal or ledger.scene_goal
    st.session_state["adv_scene_objective"] = ledger.scene_objective or ledger.scene_goal
    st.session_state["adv_tone"] = ledger.tone_profile
    st.session_state["adv_scene_mode"] = ledger.scene_mode if ledger.scene_mode in _SCENE_MODE_OPTIONS else _SCENE_MODE_OPTIONS[0]
    st.session_state["adv_power_dynamics"] = ledger.power_dynamics if ledger.power_dynamics in _POWER_DYNAMICS_OPTIONS else "ambiguous"
    st.session_state["adv_proximity"] = int(ledger.proximity_level or 0)
    st.session_state["adv_fatigue_strain"] = int(ledger.fatigue_strain or 0)
    st.session_state["adv_last_scene_id"] = ledger.last_scene_id or "(none)"
    st.session_state["adv_unresolved_objects"] = "\n".join(ledger.unresolved_objects)
    st.session_state["adv_open_threads"] = "\n".join(ledger.open_threads)

    # Auto-compute elapsed from timestamp when possible.
    raw = _safe_load_yaml(state_path, default={}, expected_type=dict)

    last_known = raw.get("last_known_locations") or {}
    st.session_state["adv_last_known_current"] = last_known.get("current", ledger.location_current)
    st.session_state["adv_last_known_previous"] = last_known.get("previous", ledger.location_previous or ledger.location_current)

    last_generated_at = raw.get("last_scene_generated_at")
    if last_generated_at:
        try:
            then = datetime.fromisoformat(last_generated_at.replace("Z", "+00:00"))
            mins = max(0, int((datetime.now(timezone.utc) - then).total_seconds() // 60))
            st.session_state["adv_elapsed"] = f"{mins} minutes"
        except Exception:
            pass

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

    st.caption("Scene mode is set by action buttons and used as hidden generation context.")
    mode_c1, mode_c2, mode_c3 = st.columns(3)
    with mode_c1:
        if st.button("New scene", key="mode_new_scene"):
            st.session_state["adv_scene_mode"] = "new_scene"
            _apply_scene_mode_defaults("new_scene")
    with mode_c2:
        if st.button("Extend scene", key="mode_extend_scene"):
            st.session_state["adv_scene_mode"] = "extend_scene"
            _apply_scene_mode_defaults("extend_scene")
    with mode_c3:
        if st.button("Same time, new location", key="mode_same_time_new_loc"):
            st.session_state["adv_scene_mode"] = "same_time_new_location"
            _apply_scene_mode_defaults("same_time_new_location")

    adv_goal = st.text_input(
        "Scene goal",
        key="adv_goal",
        help="Backwards-compatible field retained for older prompts and tools.",
    )
    adv_strategic_goal = st.text_input(
        "Strategic goal (long arc)",
        key="adv_strategic_goal",
        help="Long-horizon objective across scenes.",
    )
    adv_scene_objective = st.text_input(
        "Scene objective (immediate)",
        key="adv_scene_objective",
        help="Immediate action objective for this scene.",
    )
    adv_tone = st.text_input(
        "Tone profile",
        key="adv_tone",
        help="e.g. 'restrained, observational, unsentimental'",
    )

    power_c1, power_c2 = st.columns([2, 1])
    with power_c1:
        adv_power_dynamics = st.selectbox(
            "Power dynamics",
            _POWER_DYNAMICS_OPTIONS,
            key="adv_power_dynamics",
        )
    with power_c2:
        adv_proximity = st.selectbox(
            "Proximity level",
            [0, 1, 2, 3],
            key="adv_proximity",
            help="0=formal distance, 3=physical contact permitted",
        )

    st.caption(f"Auto-calculated fatigue/strain: {st.session_state.get('adv_fatigue_strain', 0)}")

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

    st.markdown("#### Continuity lock")
    st.caption("Read-only continuity preview from persisted canon.")
    st.text_input("Last scene ID", key="adv_last_scene_id", disabled=True)
    _lock_col1, _lock_col2 = st.columns(2)
    with _lock_col1:
        st.text_input("Last known current location", key="adv_last_known_current", disabled=True)
    with _lock_col2:
        st.text_input("Last known previous location", key="adv_last_known_previous", disabled=True)
    st.text_area("Unresolved objects", key="adv_unresolved_objects", height=80, disabled=True)
    st.text_area("Open threads", key="adv_open_threads", height=80, disabled=True)

    if st.button("Show Canon Summary", key="show_canon_summary"):
        st.info(_canon_summary(load_continuity_ledger(WORKSPACE_ROOT / "state.yaml")))

    # == SAVE ==
    st.divider()
    if st.button("Save state", key="adv_save", type="primary"):
        def _split_csv(s: str) -> list:
            return [x.strip() for x in s.split(",") if x.strip()] if s.strip() else []

        new_transport = {}
        if adv_vehicle.strip():
            new_transport = {
                "vehicle": adv_vehicle.strip(),
                "from": adv_from.strip(),
                "to": adv_to.strip(),
                "duration": adv_duration.strip(),
            }

        state_path = WORKSPACE_ROOT / "state.yaml"
        prior_state = _safe_load_yaml(state_path, default={}, expected_type=dict)
        prior_day = prior_state.get("date_or_day_count", "")

        new_state = {
            "location_current": adv_location.strip(),
            "location_previous": adv_location_prev.strip() or adv_location.strip(),
            "time_of_day": adv_tod,
            "date_or_day_count": adv_day.strip(),
            "elapsed_time_since_last_scene": adv_elapsed.strip(),
            "who_present": _split_csv(adv_who),
            "transport_last_leg": new_transport,
            "relationship_elapsed_time": adv_rel_elapsed.strip(),
            "relationship_last_contact": adv_rel_contact.strip(),
            "relationship_status_note": adv_rel_note.strip(),
            "physical_constraints": {
                "injuries": _split_csv(adv_injuries),
                "restraints": _split_csv(adv_restraints),
                "fatigue": _split_csv(adv_fatigue),
            },
            "persistent_objects": [
                line.strip() for line in adv_persistent_objects.split("\n") if line.strip()
            ],
            "devices_and_objects_in_scene": [
                line.strip() for line in adv_objects.split("\n") if line.strip()
            ],
            "scene_goal": adv_goal.strip(),
            "strategic_goal": adv_strategic_goal.strip(),
            "scene_objective": adv_scene_objective.strip(),
            "tone_profile": adv_tone.strip(),
            "scene_mode": st.session_state.get("adv_scene_mode", "new_scene"),
            "power_dynamics": adv_power_dynamics,
            "proximity_level": int(adv_proximity),
            "fatigue_strain": _compute_fatigue_strain(
                int(prior_state.get("fatigue_strain", 0) or 0),
                adv_elapsed.strip(),
                day_changed=prior_day != adv_day.strip(),
            ),
            "unresolved_objects": [
                line.strip() for line in st.session_state.get("adv_unresolved_objects", "").split("\n") if line.strip()
            ],
            "open_threads": [
                line.strip() for line in st.session_state.get("adv_open_threads", "").split("\n") if line.strip()
            ],
        }

        with open(state_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(new_state, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
        # Delete flag and rerun — the pre-widget loader will re-read the file.
        del st.session_state["_adv_loaded"]
        _invalidate_config_cache()
        st.success("Saved `state.yaml`.")
        st.rerun()

    st.divider()
    _state_path_adv = WORKSPACE_ROOT / "state.yaml"
    if _state_path_adv.exists():
        _state_raw_adv = _state_path_adv.read_text(encoding="utf-8", errors="replace")
        st.download_button(
            "Download current state.yaml",
            data=_state_raw_adv,
            file_name="state.yaml",
            mime="text/yaml",
            key="adv_download_state",
        )

        _uploaded_state = st.file_uploader(
            "Upload state.yaml",
            type=["yaml", "yml"],
            key="adv_upload_state",
            help="Upload a saved state snapshot to replace the current workspace state.",
        )
        if _uploaded_state is not None:
            if st.button("Apply uploaded state", type="primary", key="adv_apply_uploaded_state"):
                try:
                    _incoming_raw = _uploaded_state.getvalue().decode("utf-8", errors="replace")
                    _incoming_obj = yaml.safe_load(_incoming_raw)
                    if not isinstance(_incoming_obj, dict):
                        st.error("Uploaded YAML must be a mapping/object at the top level.")
                    else:
                        _state_path_adv.write_text(
                            yaml.safe_dump(
                                _incoming_obj,
                                default_flow_style=False,
                                sort_keys=False,
                                allow_unicode=True,
                            ),
                            encoding="utf-8",
                        )
                        if "_adv_loaded" in st.session_state:
                            del st.session_state["_adv_loaded"]
                        _invalidate_config_cache()
                        st.success("Uploaded state applied to `state.yaml`.")
                        st.rerun()
                except yaml.YAMLError as _e:
                    st.error(f"Invalid YAML: {_e}")

# ---- Draft ---------------------------------------------------------------
with tab_draft:
    st.subheader("Generate a draft")

    draft_mode = st.radio(
        "Mode",
        ["Full scene", "Summary / montage"],
        horizontal=True,
        key="draft_mode",
        help="Full scene: 600\u20131200 words of prose. Summary: 150\u2013400 words compressing a list of beats.",
    )

    if draft_mode == "Full scene":
        scenes = list_scenes()
        if not scenes:
            st.info("No scenes yet. Create one in the **New Scene** tab.")
        else:
            scene_choice = st.selectbox("Scene file", scenes, format_func=lambda p: p.name, key="draft_scene")
            _draft_ledger = load_continuity_ledger(WORKSPACE_ROOT / "state.yaml")
            st.caption(
                f"Using current state: {_draft_ledger.location_current} | "
                f"{_draft_ledger.time_of_day} | {_draft_ledger.date_or_day_count}"
            )
            col_d1, col_d2 = st.columns([2, 1])
            with col_d1:
                lore_k = st.slider("Lore snippets (k)", 0, 20, 8)
            with col_d2:
                no_lore = st.checkbox("Disable lore retrieval")

            # ---- Imagination Layer controls -----------------------------------
            with st.expander("Imagination Layer", expanded=False):
                st.caption(
                    "Generates physical scene texture (sounds, objects, micro-events) "
                    "and enforces its inclusion in the draft."
                )
                _il_col1, _il_col2, _il_col3 = st.columns(3)
                with _il_col1:
                    st.checkbox("Enable", value=True, key="texture_enabled")
                with _il_col2:
                    st.slider(
                        "Texture Strength",
                        min_value=0, max_value=3,
                        value=st.session_state.get("texture_strength", 2),
                        key="texture_strength",
                        help="0=off, 1=minimal, 2=moderate, 3=rich",
                    )
                with _il_col3:
                    st.number_input(
                        "Surprise Budget",
                        min_value=0, max_value=3,
                        value=st.session_state.get("texture_surprise_budget", 2),
                        key="texture_surprise_budget",
                        help="Max non-obvious details per scene (0–3)",
                    )

                # Preview / Regenerate Texture
                _preview_ledger = load_continuity_ledger(WORKSPACE_ROOT / "state.yaml")
                _il_btn_col, _il_info_col = st.columns([1, 3])
                with _il_btn_col:
                    _regen_clicked = st.button(
                        "Preview Texture", key="regen_texture",
                        help="Generate texture without drafting prose",
                    )
                if _regen_clicked or "_preview_texture" in st.session_state:
                    if _regen_clicked:
                        _policy = _get_texture_policy()
                        if _policy.texture_strength > 0:
                            _mem = TextureMemory(WORKSPACE_ROOT)
                            _preview_tex = generate_scene_texture(
                                scene_id=scene_choice.stem,
                                room_id=_preview_ledger.location_current,
                                time_of_day=_preview_ledger.time_of_day,
                                site_type=infer_site_type(_preview_ledger.location_current),
                                location_yaml=load_location_yaml(
                                    _preview_ledger.location_current, WORKSPACE_ROOT
                                ),
                                policy=_policy,
                                texture_memory=_mem,
                            )
                            st.session_state["_preview_texture"] = _preview_tex
                    if "_preview_texture" in st.session_state:
                        _render_texture_panel(st.session_state["_preview_texture"])
            # ------------------------------------------------------------------

            # ---- Writing Simulator Mode controls ------------------------------
            with st.expander("Writing Simulator Mode", expanded=False):
                st.caption(
                    "Adds an internal editorial loop: draft → critic → rewrite → repeat. "
                    "The critic scores voice, anti-cheese, genre leakage, beat compliance "
                    "and runs the blacklist filter. Targeted rewrites fix only flagged spans."
                )
                _sim_col1, _sim_col2, _sim_col3 = st.columns(3)
                with _sim_col1:
                    st.checkbox(
                        "Enable",
                        value=st.session_state.get("simulator_enabled", False),
                        key="simulator_enabled",
                        help="Off = single-pass generation (current behaviour). On = editor loop.",
                    )
                with _sim_col2:
                    st.slider(
                        "Max iterations",
                        min_value=1,
                        max_value=5,
                        value=st.session_state.get("simulator_iterations", 3),
                        key="simulator_iterations",
                        help="Number of draft-critique-rewrite cycles (default 3).",
                    )
                with _sim_col3:
                    st.slider(
                        "Stability",
                        min_value=0.50,
                        max_value=0.95,
                        step=0.05,
                        value=st.session_state.get("simulator_stability", 0.85),
                        key="simulator_stability",
                        help=(
                            "Fraction of text to keep unchanged per iteration. "
                            "0.85 = conservative (rewrite worst 10–20%). "
                            "0.50 = aggressive (rewrite up to half)."
                        ),
                        format="%.2f",
                    )
                if st.session_state.get("simulator_enabled", False):
                    _iters = st.session_state.get("simulator_iterations", 3)
                    _stab = st.session_state.get("simulator_stability", 0.85)
                    st.info(
                        f"Simulator ON — up to {_iters} iteration{'s' if _iters != 1 else ''} · "
                        f"stability {_stab:.0%} · critic report will appear after generation."
                    )
            # ------------------------------------------------------------------

            if st.button("Draft scene", type="primary"):
                if not st.session_state.get("api_key"):
                    st.error("Enter your API key in the sidebar first.")
                else:
                    _sim_cfg = _get_simulator_config()
                    _spinner_msg = (
                        f"Writing Simulator — up to {_sim_cfg.max_iterations} iterations…"
                        if _sim_cfg.enabled
                        else "Drafting..."
                    )
                    with st.spinner(_spinner_msg):
                        try:
                            _tp = _get_texture_policy()
                            result = simulate_scene(
                                scene_choice,
                                WORKSPACE_ROOT,
                                simulator_config=_sim_cfg,
                                lore_k=lore_k,
                                use_lore=not no_lore,
                                texture_policy=_tp,
                                use_consequence_engine=st.session_state.get("consequence_engine_enabled", True),
                            )

                            # Save outputs — derive name from scene filename.
                            scene_stem = scene_choice.stem
                            output_dir = WORKSPACE_ROOT / "outputs"
                            output_dir.mkdir(exist_ok=True)

                            draft_path = output_dir / f"{scene_stem}_draft.md"
                            draft_path.write_text(result["draft_text"], encoding="utf-8")
                            _record_scene_completion(scene_stem)

                            st.success(f"Draft saved to `{draft_path.name}`")

                            # Stash for post-draft advance form (rendered outside callback)
                            _post = {
                                "draft_text": result["draft_text"],
                                "style_violations": result["style_violations"],
                                "continuity_violations": result["continuity_violations"],
                                "texture": result.get("texture"),
                                "simulator": result.get("simulator"),
                            }
                            if result.get("consequence"):
                                _post["consequence"] = result["consequence"]
                            st.session_state["_post_draft"] = _post
                            st.session_state["draft_edit_area"] = result["draft_text"]
                            st.session_state["draft_memory_note"] = ""
                            # Clear any stale preview texture
                            st.session_state.pop("_preview_texture", None)
                        except Exception as e:
                            st.error(f"Draft failed: {e}")

            # --- Post-draft display + edit-and-teach (outside the button callback) ---
            if "_post_draft" in st.session_state:
                pd = st.session_state["_post_draft"]
                st.divider()

                # Texture panel (shown above the draft editor)
                if pd.get("texture") is not None:
                    _render_texture_panel(pd["texture"])

                # Critic Report panel (shown when Writing Simulator Mode was used)
                if pd.get("simulator") is not None:
                    _render_critic_report(pd["simulator"])

                # Correction count badge
                _n_corrections = correction_count(WORKSPACE_ROOT)
                _n_notes = memory_note_count(WORKSPACE_ROOT)
                _corr_label = f" ({_n_corrections} corrections learned)" if _n_corrections else ""
                _note_label = f", {_n_notes} memory note{'s' if _n_notes != 1 else ''}" if _n_notes else ""
                st.markdown(f"### Edit & Teach{_corr_label}{_note_label}")
                st.caption(
                    "Edit the draft below. When you submit, the harness learns from "
                    "your changes and memory notes, and applies them immediately."
                )

                _draft_edited = st.text_area(
                    "Draft (edit to teach)",
                    value=pd["draft_text"],
                    height=500,
                    key="draft_edit_area",
                )
                _draft_memory_note = st.text_area(
                    "Memory note (optional, factual rule to remember)",
                    height=90,
                    key="draft_memory_note",
                    placeholder="Example: Continuity Offices have no windows.",
                )

                _col_submit, _col_accept, _col_spacer = st.columns([1, 1, 3])
                with _col_submit:
                    if st.button("Submit corrections", type="primary", key="submit_corrections"):
                        original = pd["draft_text"]
                        edited = _draft_edited
                        scene_name = st.session_state.get("draft_scene", None)
                        scene_label = scene_name.stem if scene_name else "unknown"
                        note_text = _draft_memory_note.strip()

                        has_text_changes = original.strip() != edited.strip()
                        if not has_text_changes and not note_text:
                            st.info("No changes or memory note detected.")
                        else:
                            parts = []

                            if has_text_changes:
                                corrections = compute_corrections(original, edited)
                                if corrections:
                                    store_corrections(scene_label, corrections, WORKSPACE_ROOT)

                                    # Update the stored draft to the edited version
                                    st.session_state["_post_draft"]["draft_text"] = edited

                                    # Save edited version to outputs and sync the active draft
                                    if scene_name:
                                        output_dir = WORKSPACE_ROOT / "outputs"
                                        edited_path = output_dir / f"{scene_name.stem}_edited.md"
                                        edited_path.write_text(edited, encoding="utf-8")
                                        draft_sync_path = output_dir / f"{scene_name.stem}_draft.md"
                                        draft_sync_path.write_text(edited, encoding="utf-8")

                                    replacements = sum(1 for c in corrections if c["type"] == "replacement")
                                    deletions = sum(1 for c in corrections if c["type"] == "deletion")
                                    insertions = sum(1 for c in corrections if c["type"] == "insertion")
                                    if replacements:
                                        parts.append(f"{replacements} replacement{'s' if replacements != 1 else ''}")
                                    if deletions:
                                        parts.append(f"{deletions} deletion{'s' if deletions != 1 else ''}")
                                    if insertions:
                                        parts.append(f"{insertions} insertion{'s' if insertions != 1 else ''}")
                                else:
                                    st.info("Text changed, but no sentence-level corrections were extracted.")

                            if note_text:
                                store_memory_note(scene_label, note_text, WORKSPACE_ROOT)
                                st.session_state["draft_memory_note"] = ""
                                parts.append("1 memory note")

                            if parts:
                                st.success(
                                    "Learned "
                                    + ", ".join(parts)
                                    + ". Changes apply immediately to Draft and Revise."
                                )
                with _col_accept:
                    if st.button("Accept as-is", key="accept_draft"):
                        st.success("Draft accepted without corrections.")

                st.markdown("#### Next Scene Actions")
                st.caption(
                    "Create the next scene scaffold directly from the current state, "
                    "or progress to a new location and create the scene in one step."
                )
                _next_scene_ledger = load_continuity_ledger(WORKSPACE_ROOT / "state.yaml")
                next_who = st.text_input(
                    "Next scene characters (comma-separated)",
                    value=", ".join(_next_scene_ledger.who_present),
                    key="draft_next_who",
                    placeholder="e.g. Putin, Patrushev",
                )
                _act_col1, _act_col2 = st.columns(2)
                with _act_col1:
                    if st.button("Continue Current Scene (Same Location)", key="draft_continue_same_loc"):
                        state_path = WORKSPACE_ROOT / "state.yaml"
                        existing_state = _safe_load_yaml(state_path, default={}, expected_type=dict)
                        if next_who.strip():
                            existing_state["who_present"] = [
                                x.strip() for x in next_who.split(",") if x.strip()
                            ]
                            with open(state_path, "w", encoding="utf-8") as f:
                                yaml.safe_dump(existing_state, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
                            if "_adv_loaded" in st.session_state:
                                del st.session_state["_adv_loaded"]
                            _invalidate_config_cache()

                        scene_name = st.session_state.get("draft_scene", None)
                        base = scene_name.stem if scene_name else "scene"
                        next_title = f"{base} - Continuation"
                        carry_text = _tail_excerpt(pd.get("draft_text", ""))
                        created = _create_scene_from_state(
                            next_title,
                            seed_hint=(
                                "Continue directly from the previous scene in the same location. "
                                "Do not rewrite the excerpt below; start with the next beat."
                            ),
                            seed_body=(
                                (
                                    "[END OF PREVIOUS SCENE EXCERPT — CONTEXT ONLY]\n\n"
                                    f"{carry_text}"
                                ) if carry_text else ""
                            ),
                        )
                        st.success(f"Created `{created.name}`.")
                        st.rerun()
                with _act_col2:
                    next_location = st.text_input(
                        "New location for next scene",
                        key="draft_next_location",
                        placeholder="e.g. Novo-Ogaryovo — Private Study",
                    )
                    if st.button("Progress To New Location", key="draft_progress_new_loc"):
                        if not next_location.strip():
                            st.error("Enter a new location first.")
                        else:
                            state_path = WORKSPACE_ROOT / "state.yaml"
                            existing_state = _safe_load_yaml(state_path, default={}, expected_type=dict)
                            existing_state["location_previous"] = existing_state.get("location_current", "")
                            existing_state["location_current"] = next_location.strip()
                            if next_who.strip():
                                existing_state["who_present"] = [
                                    x.strip() for x in next_who.split(",") if x.strip()
                                ]
                            with open(state_path, "w", encoding="utf-8") as f:
                                yaml.safe_dump(existing_state, f, default_flow_style=False, sort_keys=False, allow_unicode=True)

                            if "_adv_loaded" in st.session_state:
                                del st.session_state["_adv_loaded"]
                            _invalidate_config_cache()

                            scene_name = st.session_state.get("draft_scene", None)
                            base = scene_name.stem if scene_name else "scene"
                            next_title = f"{base} - {next_location.strip()}"
                            carry_text = _tail_excerpt(pd.get("draft_text", ""))
                            created = _create_scene_from_state(
                                next_title,
                                seed_hint=(
                                    f"Arrive at {next_location.strip()} and continue from the previous scene. "
                                    "Do not rewrite the excerpt below; start with the next beat."
                                ),
                                seed_body=(
                                    (
                                        "[END OF PREVIOUS SCENE EXCERPT — CONTEXT ONLY]\n\n"
                                        f"{carry_text}"
                                    ) if carry_text else ""
                                ),
                            )
                            st.success(f"State updated and created `{created.name}`.")
                            st.rerun()

                st.divider()
                col1, col2 = st.columns(2)
                with col1:
                    st.markdown("### Style")
                    render_violations(pd["style_violations"], "style")
                with col2:
                    st.markdown("### Continuity")
                    render_violations(pd["continuity_violations"], "continuity")

                # Quick-advance state for the next scene
                st.divider()
                _qa_state_path = WORKSPACE_ROOT / "state.yaml"
                _qa_ledger = load_continuity_ledger(_qa_state_path)
                _next_tod = _advance_tod(_qa_ledger.time_of_day, steps=2)
                _wrapped = (
                    _TOD_OPTIONS.index(_next_tod)
                    < _TOD_OPTIONS.index(_qa_ledger.time_of_day)
                    if _qa_ledger.time_of_day in _TOD_OPTIONS and _next_tod in _TOD_OPTIONS
                    else False
                )
                _next_day = _increment_day(_qa_ledger.date_or_day_count) if _wrapped else _qa_ledger.date_or_day_count

                with st.expander("Advance state for next scene", expanded=True):
                    with st.form("quick_advance_form"):
                        st.caption(
                            "Pre-filled from current state. Edit anything, then save. "
                            "Time of day advances ~2 slots per scene by default."
                        )
                        qa_c1, qa_c2, qa_c3 = st.columns(3)
                        with qa_c1:
                            qa_tod = st.selectbox(
                                "Time of day",
                                _TOD_OPTIONS,
                                index=_TOD_OPTIONS.index(_next_tod) if _next_tod in _TOD_OPTIONS else 0,
                                key="qa_tod",
                            )
                        with qa_c2:
                            qa_day = st.text_input("Day count", value=_next_day, key="qa_day")
                        with qa_c3:
                            qa_elapsed = st.text_input(
                                "Elapsed since this scene",
                                value="30 minutes",
                                key="qa_elapsed",
                            )

                        qa_loc = st.text_input(
                            "Location (next scene)",
                            value=_qa_ledger.location_current,
                            key="qa_location",
                        )
                        qa_who = st.text_input(
                            "Who present (comma-separated)",
                            value=", ".join(_qa_ledger.who_present),
                            key="qa_who",
                        )
                        qa_goal = st.text_input(
                            "Next scene goal",
                            value=_qa_ledger.scene_goal,
                            key="qa_goal",
                        )

                        if st.form_submit_button("Save state", type="primary"):
                            state_path = WORKSPACE_ROOT / "state.yaml"
                            existing_state = _safe_load_yaml(state_path, default={}, expected_type=dict)
                            existing_state["location_previous"] = existing_state.get("location_current", "")
                            existing_state["location_current"] = qa_loc.strip()
                            existing_state["time_of_day"] = qa_tod
                            existing_state["date_or_day_count"] = qa_day.strip()
                            existing_state["elapsed_time_since_last_scene"] = qa_elapsed.strip()
                            existing_state["who_present"] = [
                                x.strip() for x in qa_who.split(",") if x.strip()
                            ]
                            existing_state["scene_goal"] = qa_goal.strip()
                            with open(state_path, "w", encoding="utf-8") as f:
                                yaml.safe_dump(existing_state, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
                            # Invalidate advance-state and config caches so they re-read
                            if "_adv_loaded" in st.session_state:
                                del st.session_state["_adv_loaded"]
                            _invalidate_config_cache()
                            del st.session_state["_post_draft"]
                            st.success("State advanced.")
                            st.rerun()

    else:
        # Summary / montage mode
        st.caption(
            "Enter one beat per line. Each beat is a story event to compress "
            "into 1\u20133 sentences of tight transitional prose."
        )

        # Location endpoints for multi-location summaries
        st.markdown("#### Journey endpoints")
        _state_path = WORKSPACE_ROOT / "state.yaml"
        _ledger = load_continuity_ledger(_state_path)
        col_loc_start, col_loc_end = st.columns(2)
        with col_loc_start:
            summary_start = st.text_input(
                "Starting location",
                value=_ledger.location_current,
                key="summary_start_loc",
            )
        with col_loc_end:
            summary_end = st.text_input(
                "Ending location",
                key="summary_end_loc",
                help="Where characters end up. State.yaml will be updated after generation.",
            )

        beats = st.text_area(
            "Beats",
            height=250,
            key="summary_beats",
            placeholder=(
                "Operatives pick her up from her house in a fake work van\n"
                "Drive to private airport\n"
                "Fly on private jet across the Atlantic\n"
                "Land at military airstrip, transfer to black sedan\n"
                "Drive to compound\n"
                "Deposit her in interrogation room"
            ),
        )
        col_s1, col_s2 = st.columns([2, 1])
        with col_s1:
            lore_k_s = st.slider("Lore snippets (k)", 0, 20, 8, key="summary_lore_k")
        with col_s2:
            no_lore_s = st.checkbox("Disable lore retrieval", key="summary_no_lore")

        if st.button("Generate summary", type="primary"):
            if not st.session_state.get("api_key"):
                st.error("Enter your API key in the sidebar first.")
            elif not beats.strip():
                st.error("Enter at least one beat.")
            else:
                with st.spinner("Generating summary..."):
                    try:
                        result = draft_summary(
                            beats,
                            WORKSPACE_ROOT,
                            lore_k=lore_k_s,
                            use_lore=not no_lore_s,
                            start_location=summary_start.strip() or None,
                            end_location=summary_end.strip() or None,
                        )

                        output_dir = WORKSPACE_ROOT / "outputs"
                        output_dir.mkdir(exist_ok=True)

                        # Number the summary output
                        existing = list(output_dir.glob("*_summary.md"))
                        next_num = len(existing) + 1
                        summary_path = output_dir / f"{next_num:04d}_summary.md"
                        summary_path.write_text(result["draft_text"], encoding="utf-8")
                        _record_scene_completion(summary_path.stem)

                        st.success(f"Summary saved to `{summary_path.name}`")

                        # Update state.yaml with ending location if provided
                        if summary_end.strip():
                            state_path = WORKSPACE_ROOT / "state.yaml"
                            state_data = _safe_load_yaml(state_path, default={}, expected_type=dict)
                            state_data["location_previous"] = state_data.get("location_current", "")
                            state_data["location_current"] = summary_end.strip()
                            with open(state_path, "w", encoding="utf-8") as f:
                                yaml.safe_dump(state_data, f, default_flow_style=False, sort_keys=False, allow_unicode=True)
                            st.info(f"State updated: location \u2192 {summary_end.strip()}")
                            # Reset advance-state and config caches so they re-read
                            if "_adv_loaded" in st.session_state:
                                del st.session_state["_adv_loaded"]
                            _invalidate_config_cache()

                        st.divider()
                        st.markdown("### Summary")
                        st.markdown(result["draft_text"])

                        if result["style_violations"]:
                            st.divider()
                            render_violations(result["style_violations"], "style")
                    except Exception as e:
                        st.error(f"Summary failed: {e}")

# ---- Revise --------------------------------------------------------------
with tab_revise:
    st.subheader("Revise a draft")

    drafts = [p for p in list_outputs() if "draft" in p.name]
    if not drafts:
        st.info("No drafts yet. Generate one in the **Draft** tab.")
    else:
        draft_choice = st.selectbox("Draft file", drafts, format_func=lambda p: p.name, key="revise_draft")
        strict = st.checkbox("Strict mode (fail if violations remain)")

        # Show current draft
        with st.expander("Preview draft"):
            st.markdown(draft_choice.read_text(encoding="utf-8", errors="replace"))

        if st.button("Revise draft", type="primary"):
            if not st.session_state.get("api_key"):
                st.error("Enter your API key in the sidebar first.")
            else:
                with st.spinner("Revising..."):
                    try:
                        draft_text = draft_choice.read_text(encoding="utf-8", errors="replace")
                        result = revise_draft(draft_text, WORKSPACE_ROOT)

                        # Strip _draft suffix to get the base scene name.
                        base_stem = draft_choice.stem.removesuffix("_draft")
                        output_dir = WORKSPACE_ROOT / "outputs"

                        final_path = output_dir / f"{base_stem}_revised.md"
                        final_path.write_text(result["revised_text"], encoding="utf-8")

                        st.success(f"Revised draft saved to `{final_path.name}`")

                        # Store for edit-and-teach
                        st.session_state["_post_revise"] = {
                            "revised_text": result["revised_text"],
                            "style_violations": result["style_violations"],
                            "continuity_violations": result["continuity_violations"],
                            "scene_stem": base_stem,
                            "strict": strict,
                        }

                    except Exception as e:
                        st.error(f"Revise failed: {e}")

        # --- Post-revise display + edit-and-teach ---
        if "_post_revise" in st.session_state:
            pr = st.session_state["_post_revise"]
            st.divider()
            st.markdown("### Edit & Teach (Revised)")
            st.caption(
                "Edit the revised text below. Submit to teach the harness your preferences."
            )

            _rev_edited = st.text_area(
                "Revised text (edit to teach)",
                value=pr["revised_text"],
                height=500,
                key="revise_edit_area",
            )
            _rev_memory_note = st.text_area(
                "Memory note (optional, factual rule to remember)",
                height=90,
                key="revise_memory_note",
                placeholder="Example: Continuity Offices have no windows.",
            )

            _col_rev_submit, _col_rev_accept, _col_rev_spacer = st.columns([1, 1, 3])
            with _col_rev_submit:
                if st.button("Submit corrections", type="primary", key="submit_revise_corrections"):
                    original = pr["revised_text"]
                    edited = _rev_edited
                    note_text = _rev_memory_note.strip()
                    has_text_changes = original.strip() != edited.strip()
                    if not has_text_changes and not note_text:
                        st.info("No changes or memory note detected.")
                    else:
                        parts = []
                        if has_text_changes:
                            corrections = compute_corrections(original, edited)
                            if corrections:
                                store_corrections(pr["scene_stem"], corrections, WORKSPACE_ROOT)

                                # Save edited version
                                output_dir = WORKSPACE_ROOT / "outputs"
                                edited_path = output_dir / f"{pr['scene_stem']}_edited.md"
                                edited_path.write_text(edited, encoding="utf-8")

                                st.session_state["_post_revise"]["revised_text"] = edited

                                replacements = sum(1 for c in corrections if c["type"] == "replacement")
                                deletions = sum(1 for c in corrections if c["type"] == "deletion")
                                if replacements:
                                    parts.append(f"{replacements} replacement{'s' if replacements != 1 else ''}")
                                if deletions:
                                    parts.append(f"{deletions} deletion{'s' if deletions != 1 else ''}")
                            else:
                                st.info("Text changed, but no sentence-level corrections were extracted.")

                        if note_text:
                            store_memory_note(pr["scene_stem"], note_text, WORKSPACE_ROOT)
                            st.session_state["revise_memory_note"] = ""
                            parts.append("1 memory note")

                        if parts:
                            st.success(
                                "Learned "
                                + ", ".join(parts)
                                + ". Changes apply immediately to Draft and Revise."
                            )
            with _col_rev_accept:
                if st.button("Accept as-is", key="accept_revise"):
                    st.success("Revision accepted.")

            st.divider()
            col1, col2 = st.columns(2)
            with col1:
                st.markdown("### Style")
                render_violations(pr["style_violations"], "style")
            with col2:
                st.markdown("### Continuity")
                render_violations(pr["continuity_violations"], "continuity")

            remaining = len(pr["style_violations"]) + len(pr["continuity_violations"])
            if pr.get("strict") and remaining > 0:
                st.error(f"Strict mode: {remaining} violation(s) remain.")

# ---- World (Lore / Characters / Locations) -------------------------------
with tab_world:
    _world_section = st.radio(
        "Section", ["Lore", "Characters", "Locations"],
        horizontal=True, key="world_section",
    )

    _lore_dir = WORKSPACE_ROOT / "lore"
    _lore_dir.mkdir(parents=True, exist_ok=True)

    # ── Lore ──────────────────────────────────────────────────────────
    if _world_section == "Lore":
        st.subheader("Lore entries")
        st.caption(
            "General world-building notes, rules, and reference material. "
            "These are retrieved by keyword during drafting."
        )

        _lore_files = sorted(
            p for p in _lore_dir.glob("*")
            if p.suffix in (".txt", ".md")
            and "_character" not in p.stem
            and p.stem != "locations"
        )

        if _lore_files:
            _lore_choice = st.selectbox(
                "Entry", _lore_files,
                format_func=lambda p: p.stem.replace("_", " ").title(),
                key="lore_select",
            )
            _lore_raw = _lore_choice.read_text(encoding="utf-8", errors="replace")
            _lore_edited = st.text_area(
                "Content", value=_lore_raw, height=400,
                key=f"lore_edit_{_lore_choice.stem}",
            )
            col_ls, col_ld = st.columns([1, 1])
            with col_ls:
                if st.button("Save", key="lore_save"):
                    _lore_choice.write_text(_lore_edited, encoding="utf-8")
                    st.success(f"Saved `{_lore_choice.name}`.")
            with col_ld:
                if st.button("Delete", key="lore_delete"):
                    _lore_choice.unlink()
                    st.success(f"Deleted `{_lore_choice.name}`.")
                    st.rerun()
        else:
            st.info("No lore entries yet. Create one below.")

        st.divider()
        st.markdown("#### New entry")
        _new_lore_name = st.text_input(
            "Filename (without extension)", key="new_lore_name",
            placeholder="e.g. kremlin_protocol",
        )
        _new_lore_body = st.text_area(
            "Content", height=200, key="new_lore_body",
            placeholder="Write lore notes here...",
        )
        if st.button("Create entry", key="lore_create"):
            if not _new_lore_name.strip():
                st.error("Enter a filename.")
            else:
                slug = _new_lore_name.strip().lower().replace(" ", "_")
                dest = _lore_dir / f"{slug}.txt"
                if dest.exists():
                    st.error(f"`{dest.name}` already exists.")
                else:
                    dest.write_text(_new_lore_body, encoding="utf-8")
                    st.success(f"Created `{dest.name}`.")
                    st.rerun()

    # ── Characters ────────────────────────────────────────────────────
    elif _world_section == "Characters":
        st.subheader("Character profiles")
        st.caption(
            "Each character gets a lore file (`name_character.txt`) that is "
            "retrieved during drafting when the character's name appears."
        )

        _char_files = sorted(_lore_dir.glob("*_character.*"))

        if _char_files:
            _char_choice = st.selectbox(
                "Character", _char_files,
                format_func=lambda p: p.stem.replace("_character", "").replace("_", " ").title(),
                key="char_select",
            )
            _char_raw = _char_choice.read_text(encoding="utf-8", errors="replace")
            _char_edited = st.text_area(
                "Profile", value=_char_raw, height=400,
                key=f"char_edit_{_char_choice.stem}",
            )
            col_cs, col_cd = st.columns([1, 1])
            with col_cs:
                if st.button("Save", key="char_save"):
                    _char_choice.write_text(_char_edited, encoding="utf-8")
                    st.success(f"Saved `{_char_choice.name}`.")
            with col_cd:
                if st.button("Delete", key="char_delete"):
                    _char_choice.unlink()
                    st.success(f"Deleted `{_char_choice.name}`.")
                    st.rerun()
        else:
            st.info("No character profiles yet. Create one below.")

        st.divider()
        st.markdown("#### New character")
        _new_char_name = st.text_input(
            "Character name", key="new_char_name",
            placeholder="e.g. Petrov",
        )
        _new_char_body = st.text_area(
            "Profile", height=200, key="new_char_body",
            placeholder="About this character:\nKey traits, background, behavioral notes...",
        )
        if st.button("Create character", key="char_create"):
            if not _new_char_name.strip():
                st.error("Enter a character name.")
            else:
                slug = _new_char_name.strip().lower().replace(" ", "_")
                dest = _lore_dir / f"{slug}_character.txt"
                if dest.exists():
                    st.error(f"`{dest.name}` already exists.")
                else:
                    dest.write_text(_new_char_body, encoding="utf-8")
                    st.success(f"Created `{dest.name}`.")
                    st.rerun()

    # ── Locations ─────────────────────────────────────────────────────
    else:
        st.subheader("Locations")
        st.caption(
            "Named places used in the story. Each location is stored as a "
            "separate file in the lore directory so it can be retrieved by keyword."
        )

        _loc_dir = WORKSPACE_ROOT / "lore" / "locations"
        _loc_dir.mkdir(parents=True, exist_ok=True)

        # Migrate legacy locations.txt into per-file entries on first run
        _legacy_loc = WORKSPACE_ROOT / "lore" / "locations.txt"
        if _legacy_loc.exists() and not list(_loc_dir.glob("*.txt")):
            _blocks = _legacy_loc.read_text(encoding="utf-8").strip().split("\n\n")
            for _block in _blocks:
                _lines = _block.strip().split("\n", 1)
                if _lines:
                    _loc_name = _lines[0].strip()
                    _loc_body = _lines[1].strip() if len(_lines) > 1 else ""
                    _loc_slug = _loc_name.lower().replace(" ", "_").replace("\u2014", "-")
                    _loc_slug = "".join(c for c in _loc_slug if c.isalnum() or c in "_-")
                    (_loc_dir / f"{_loc_slug}.txt").write_text(
                        f"{_loc_name}\n{_loc_body}", encoding="utf-8",
                    )
            _legacy_loc.rename(_legacy_loc.with_suffix(".txt.bak"))
            st.info("Migrated legacy `locations.txt` into individual files.")
            st.rerun()

        _loc_files = sorted(_loc_dir.glob("*.txt"))

        if _loc_files:
            _loc_choice = st.selectbox(
                "Location", _loc_files,
                format_func=lambda p: p.read_text(encoding="utf-8").split("\n", 1)[0].strip(),
                key="loc_select",
            )
            _loc_raw = _loc_choice.read_text(encoding="utf-8", errors="replace")
            _loc_edited = st.text_area(
                "Details", value=_loc_raw, height=300,
                key=f"loc_edit_{_loc_choice.stem}",
            )
            col_lo_s, col_lo_d = st.columns([1, 1])
            with col_lo_s:
                if st.button("Save", key="loc_save"):
                    _loc_choice.write_text(_loc_edited, encoding="utf-8")
                    st.success(f"Saved `{_loc_choice.name}`.")
            with col_lo_d:
                if st.button("Delete", key="loc_delete"):
                    _loc_choice.unlink()
                    st.success(f"Deleted `{_loc_choice.name}`.")
                    st.rerun()
        else:
            st.info("No locations yet. Create one below.")

        st.divider()
        st.markdown("#### New location")
        _new_loc_name = st.text_input(
            "Location name", key="new_loc_name",
            placeholder="e.g. Valdai Residence",
        )
        _new_loc_body = st.text_area(
            "Description", height=150, key="new_loc_body",
            placeholder="Physical description, mood, what scenes happen here...",
        )
        if st.button("Create location", key="loc_create"):
            if not _new_loc_name.strip():
                st.error("Enter a location name.")
            else:
                slug = _new_loc_name.strip().lower().replace(" ", "_").replace("\u2014", "-")
                slug = "".join(c for c in slug if c.isalnum() or c in "_-")
                dest = _loc_dir / f"{slug}.txt"
                if dest.exists():
                    st.error(f"`{dest.name}` already exists.")
                else:
                    dest.write_text(
                        f"{_new_loc_name.strip()}\n{_new_loc_body}", encoding="utf-8",
                    )
                    st.success(f"Created `{dest.name}`.")
                    st.rerun()

# ---- Lint ----------------------------------------------------------------
with tab_lint:
    st.subheader("Lint any text")

    lint_source = st.radio("Source", ["Paste text", "Choose file"], horizontal=True)

    text_to_lint = ""
    if lint_source == "Paste text":
        text_to_lint = st.text_area("Text to lint", height=300, key="lint_paste")
    else:
        all_files = list_scenes() + list_outputs()
        if all_files:
            lint_file = st.selectbox("File", all_files, format_func=lambda p: p.name, key="lint_file")
            text_to_lint = lint_file.read_text(encoding="utf-8", errors="replace")
            with st.expander("File contents"):
                st.text(text_to_lint)
        else:
            st.info("No files in workspace yet.")

    if st.button("Run lint", type="primary") and text_to_lint:
        state_path = WORKSPACE_ROOT / "state.yaml"
        ledger = load_continuity_ledger(state_path)

        banned_path = WORKSPACE_ROOT / "banned_phrases.yaml"
        banned = load_banned_phrases(banned_path)

        style_v = lint_style(text_to_lint, banned, scene_location=ledger.location_current)
        cont_v = lint_continuity(text_to_lint, ledger)

        st.divider()
        col1, col2 = st.columns(2)
        with col1:
            st.markdown("### Style")
            render_violations(style_v, "style")
        with col2:
            st.markdown("### Continuity")
            render_violations(cont_v, "continuity")

# ---- Config --------------------------------------------------------------
with tab_config:
    st.subheader("Edit configuration files")
    st.caption(
        "Edit the raw YAML files that drive the harness. Changes made in "
        "Advance State or Draft automatically update state.yaml — use the "
        "reload button below if the text looks stale."
    )

    config_files = {
        "state.yaml": WORKSPACE_ROOT / "state.yaml",
        "style_rules.yaml": WORKSPACE_ROOT / "style_rules.yaml",
        "banned_phrases.yaml": WORKSPACE_ROOT / "banned_phrases.yaml",
    }
    for _snap in list_external_state_snapshots():
        if _snap.name.lower().startswith("state_"):
            config_files[f"state snapshot: {_snap.name}"] = _snap

    cfg_choice = st.selectbox("Config file", list(config_files.keys()), key="cfg_select")
    cfg_path = config_files[cfg_choice]

    if cfg_path.exists():
        # Reload button — clears the cached text_area so it re-reads from disk.
        if st.button("Reload from disk", key="cfg_reload"):
            _invalidate_config_cache()
            if "_adv_loaded" in st.session_state:
                del st.session_state["_adv_loaded"]
            st.rerun()

        raw = cfg_path.read_text(encoding="utf-8", errors="replace")
        cfg_key = f"cfg_{cfg_choice}"
        sig_key = f"_cfg_sig_{cfg_choice}"
        file_sig = f"{cfg_path.stat().st_mtime_ns}:{cfg_path.stat().st_size}"
        if st.session_state.get(sig_key) != file_sig:
            st.session_state.pop(cfg_key, None)
            st.session_state[sig_key] = file_sig
        edited_cfg = st.text_area("YAML content", value=raw, height=500, key=f"cfg_{cfg_choice}")

        # Visual diff: show when the editor contents differ from what's on disk.
        if edited_cfg.strip() != raw.strip():
            st.info("You have unsaved edits.")

        if st.button("Save config", key="save_cfg", type="primary"):
            # Validate YAML before saving
            try:
                yaml.safe_load(edited_cfg)
                cfg_path.write_text(edited_cfg, encoding="utf-8")
                # Sync other tabs: if state.yaml was edited, refresh Advance State.
                if cfg_choice == "state.yaml" and "_adv_loaded" in st.session_state:
                    del st.session_state["_adv_loaded"]
                _invalidate_config_cache()
                st.success(f"Saved `{cfg_choice}`.")
                st.rerun()
            except yaml.YAMLError as e:
                st.error(f"Invalid YAML: {e}")
    else:
        st.warning(f"`{cfg_choice}` does not exist. Run **Initialize workspace** in the sidebar first.")

    # -- State snapshots -----------------------------------------------------
    st.divider()
    st.markdown("#### State snapshots")
    st.caption(
        "Load a saved `state*.yaml` snapshot into `workspace/state.yaml`."
    )
    _state_snapshots = list_external_state_snapshots()
    if _state_snapshots:
        _state_snap = st.selectbox(
            "Available state snapshots",
            _state_snapshots,
            format_func=lambda p: p.name,
            key="state_snapshot_select",
        )
        st.caption(str(_state_snap))
        if st.button("Apply snapshot to state.yaml", key="apply_state_snapshot_btn", type="primary"):
            try:
                _raw_state = _state_snap.read_text(encoding="utf-8", errors="replace")
                _parsed_state = yaml.safe_load(_raw_state)
                if not isinstance(_parsed_state, dict):
                    raise ValueError("State snapshot must be a YAML mapping/object.")
                (WORKSPACE_ROOT / "state.yaml").write_text(_raw_state, encoding="utf-8")
                if "_adv_loaded" in st.session_state:
                    del st.session_state["_adv_loaded"]
                _invalidate_config_cache()
                st.success(f"Loaded `{_state_snap.name}` into `state.yaml`.")
                st.rerun()
            except Exception as e:
                st.error(f"Failed to apply snapshot: {e}")
    else:
        st.info(
            "No snapshot files found. Add files like `state_*.yaml` under "
            r"`C:\Users\phogo\OneDrive\Writing Harness`."
        )

    # -- Learned corrections viewer --
    st.divider()
    st.markdown("#### Learned corrections")
    _corr_path = WORKSPACE_ROOT / ".corrections.json"
    _n_total = correction_count(WORKSPACE_ROOT)
    if _n_total > 0:
        st.caption(f"{_n_total} correction{'s' if _n_total != 1 else ''} learned from your edits. "
                   "These are injected into future drafts automatically.")
        with st.expander("View corrections"):
            import json as _json
            _corr_data = _json.loads(_corr_path.read_text(encoding="utf-8"))
            for _entry in reversed(_corr_data):
                st.markdown(f"**{_entry['scene']}** — {_entry['timestamp'][:10]}")
                for _c in _entry["corrections"]:
                    if _c["type"] == "replacement":
                        st.markdown(f"&ensp;&ensp;~~{_c['original'][:80]}~~  \n"
                                    f"&ensp;&ensp;{_c['edited'][:80]}")
                    elif _c["type"] == "deletion":
                        st.markdown(f"&ensp;&ensp;~~{_c['original'][:80]}~~ (removed)")
                    elif _c["type"] == "insertion":
                        st.markdown(f"&ensp;&ensp;+ {_c['edited'][:80]} (added)")
                st.markdown("---")
        if st.button("Clear all corrections", key="clear_corrections"):
            _corr_path.unlink()
            st.success("Corrections cleared.")
            st.rerun()
    else:
        st.caption(
            "No corrections yet. Edit a draft in the Draft or Revise tab "
            "and submit your changes to start teaching the harness."
        )

    # -- Imported scene examples --
    st.divider()
    st.markdown("#### Imported scene exemplars")
    _examples_path = WORKSPACE_ROOT / ".scene_examples.json"
    _n_examples = scene_example_count(WORKSPACE_ROOT)

    _default_scene_source = r"C:\Users\phogo\OneDrive\Writing Harness\Scenes.txt"
    _scene_source_input = st.text_input(
        "Scene source (.txt path)",
        value=st.session_state.get("scene_source_path", _default_scene_source),
        key="scene_source_path",
    )
    _scene_source = Path(_scene_source_input).expanduser()

    _col_import, _col_clear = st.columns([1, 1])
    with _col_import:
        if st.button("Import scenes", key="import_scene_examples_btn", type="primary"):
            try:
                _result = import_scene_examples(_scene_source, WORKSPACE_ROOT)
                st.success(
                    f"Imported {_result['imported']} scene exemplar(s) "
                    f"({_result['parsed']} parsed, {_result['skipped']} skipped duplicates)."
                )
                st.rerun()
            except FileNotFoundError as e:
                st.error(str(e))
            except Exception as e:
                st.error(f"Import failed: {e}")

    with _col_clear:
        if st.button("Clear imported exemplars", key="clear_scene_examples_btn"):
            if _examples_path.exists():
                _examples_path.unlink()
                st.success("Imported scene exemplars cleared.")
                st.rerun()
            else:
                st.info("No imported exemplars to clear.")

    if _n_examples > 0:
        st.caption(
            f"{_n_examples} scene exemplar{'s' if _n_examples != 1 else ''} imported. "
            "These are injected into Draft/Revise prompts as style examples."
        )
        with st.expander("View imported exemplars"):
            import json as _json
            _examples_data = _json.loads(_examples_path.read_text(encoding="utf-8"))
            for _entry in reversed(_examples_data):
                _scene = _entry.get("scene", "unknown")
                _ts = (_entry.get("timestamp") or "")[:10]
                _source = _entry.get("source", "")
                _excerpt = (_entry.get("excerpt") or "").strip()
                st.markdown(f"**{_scene}** — {_ts}")
                if _source:
                    st.caption(_source)
                st.code(_excerpt[:1200], language="markdown")
                st.markdown("---")
    else:
        st.caption(
            "No imported exemplars yet. Import a `SCENE - TITLE` text file to "
            "teach the harness your scene rhythm and voice from prior prose."
        )

# ---- Outputs -------------------------------------------------------------
with tab_outputs:
    st.subheader("View outputs")

    outputs = list_outputs()
    if not outputs:
        st.info("No outputs yet.")
    else:
        out_choice = st.selectbox("Output file", outputs, format_func=lambda p: p.name, key="out_select")

        _out_text = out_choice.read_text(encoding="utf-8", errors="replace")
        _out_stem = out_choice.stem

        st.divider()

        try:
            from harness.export import to_txt, to_docx, to_pdf

            _exp_fmt = st.radio(
                "Export format", ["txt", "docx", "pdf"],
                horizontal=True, key="export_fmt",
            )

            if _exp_fmt == "txt":
                _exp_data = to_txt(_out_text)
                _exp_mime = "text/plain"
                _exp_ext = "txt"
            elif _exp_fmt == "docx":
                _exp_data = to_docx(_out_text, title=_out_stem)
                _exp_mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                _exp_ext = "docx"
            else:
                _exp_data = to_pdf(_out_text, title=_out_stem)
                _exp_mime = "application/pdf"
                _exp_ext = "pdf"

            st.download_button(
                label=f"Download as .{_exp_ext}",
                data=_exp_data,
                file_name=f"{_out_stem}.{_exp_ext}",
                mime=_exp_mime,
                key="export_btn",
            )
        except ImportError:
            st.warning(
                "Export requires `python-docx` and `reportlab`. "
                "Install them with: `pip install python-docx reportlab`"
            )

        st.divider()
        st.markdown(_out_text)

# ---- Trajectory (Consequence Engine) -------------------------------------
with tab_trajectory:
    st.subheader("Trajectory Engine")
    st.caption(
        "Psychological state accumulated across scenes. "
        "Variables constrain future scene behavior mechanically — "
        "actions leave residue that haunts later choices."
    )

    # ── Enable/disable toggle stored in session_state ─────────────────────
    if "consequence_engine_enabled" not in st.session_state:
        st.session_state["consequence_engine_enabled"] = True

    _eng_col, _eng_reset_col = st.columns([3, 1])
    with _eng_col:
        st.session_state["consequence_engine_enabled"] = st.toggle(
            "Enable Consequence Engine",
            value=st.session_state["consequence_engine_enabled"],
            help="When ON, each scene updates psychological state and future scenes are constrained by it.",
        )
    with _eng_reset_col:
        if st.button("Reset trajectory", help="Wipe all accumulated state and start fresh."):
            reset_trajectory_state(WORKSPACE_ROOT)
            if "_traj_state" in st.session_state:
                del st.session_state["_traj_state"]
            st.success("Trajectory state reset.")
            st.rerun()

    st.divider()

    # ── Load current state ────────────────────────────────────────────────
    _traj = load_trajectory_state(WORKSPACE_ROOT)

    st.markdown("#### Phase")
    st.markdown(f"**Current phase:** `{_traj.phase.current_phase}`")
    if _traj.phase_shift:
        _from_phase = (
            _traj.phase_history[-1].from_phase if _traj.phase_history else "unknown"
        )
        st.warning(
            "PHASE SHIFT — "
            f"{_traj.phase_shift_type or 'UNKNOWN'} ({_from_phase} → {_traj.phase.current_phase})"
        )

    _phase_override = st.text_input(
        "Override phase (debug)",
        value=_traj.phase.current_phase,
        help="Debug only: set a phase value and persist it immediately.",
    )
    if st.button("Apply phase override", key="apply_phase_override_btn"):
        _traj.phase.current_phase = (_phase_override or _traj.phase.current_phase).strip()
        _traj.phase_shift = False
        save_trajectory_state(_traj, WORKSPACE_ROOT)
        st.success(f"Phase set to {_traj.phase.current_phase}.")
        st.rerun()

    if _traj.phase_history:
        st.markdown("**Phase history:**")
        for _evt in reversed(_traj.phase_history[-10:]):
            st.markdown(
                f"- `{_evt.scene_id}` — {_evt.phase_shift_type}: {_evt.from_phase} → {_evt.to_phase}"
            )

    _recent_transition = (
        st.session_state.get("_post_draft", {}).get("consequence", {}) or {}
    ).get("transition")
    if _recent_transition:
        st.warning(
            f"Phase transition: {_recent_transition.from_regime} → {_recent_transition.to_regime} "
            f"({_recent_transition.transition_type})."
        )

    st.markdown("#### Current Regime")
    st.markdown(f"**{_traj.meta_phase.regime}** (stability: {_traj.meta_phase.regime_stability:.2f})")
    if _traj.meta_phase.rule_overrides:
        st.caption("Active rule overrides:")
        for _k, _vals in _traj.meta_phase.rule_overrides.items():
            if isinstance(_vals, list):
                for _v in _vals:
                    st.markdown(f"- {_k}: {_v}")
            else:
                st.markdown(f"- {_k}: {_vals}")

    if _traj.meta_phase.regime_history:
        st.markdown("#### Regime Transition History")
        for _event in reversed(_traj.meta_phase.regime_history[-10:]):
            st.markdown(
                f"- `{_event.scene_id}`: **{_event.from_regime} → {_event.to_regime}** "
                f"({_event.transition_type}) — {_event.trigger_summary}"
            )

    st.divider()

    def _pct(v: float, lo: float = 0.0, hi: float = 1.0) -> int:
        """Convert float to 0–100 for display."""
        return int(round((v - lo) / (hi - lo) * 100))

    def _signed_bar(v: float, label: str, help_text: str = ""):
        """Render a signed variable as a progress bar centered at 50."""
        pct = _pct(v, -1.0, 1.0)
        col_label, col_bar, col_val = st.columns([2, 4, 1])
        with col_label:
            st.caption(label)
        with col_bar:
            st.progress(pct, text="")
        with col_val:
            st.caption(f"{v:+.2f}")

    def _unit_bar(v: float, label: str, help_text: str = ""):
        """Render a unit [0..1] variable as a progress bar."""
        pct = _pct(v, 0.0, 1.0)
        col_label, col_bar, col_val = st.columns([2, 4, 1])
        with col_label:
            st.caption(label)
        with col_bar:
            st.progress(pct, text="")
        with col_val:
            st.caption(f"{v:.2f}")

    # ── Phoenix ───────────────────────────────────────────────────────────
    col_phoenix, col_him = st.columns(2)
    with col_phoenix:
        st.markdown("#### Phoenix")
        phx = _traj.phoenix
        _signed_bar(phx.trust_delta, "trust delta", "Net trust toward him [-1..+1]")
        _unit_bar(phx.perceived_leverage, "perceived leverage")
        _unit_bar(phx.risk_tolerance, "risk tolerance")
        _signed_bar(phx.defiance_vs_compliance, "defiance ↔ compliance",
                    "−1 = compliant, +1 = defiant")
        _unit_bar(phx.attraction_confusion, "attraction confusion")
        _unit_bar(phx.fatigue, "fatigue")
        _unit_bar(phx.humiliation_residue, "humiliation residue")
        _unit_bar(phx.curiosity_escalation, "curiosity escalation")

    # ── Him ───────────────────────────────────────────────────────────────
    with col_him:
        st.markdown("#### Him")
        him = _traj.him
        _unit_bar(him.control_confidence, "control confidence")
        _unit_bar(him.unpredictability_tolerance, "unpredictability tolerance")
        _unit_bar(him.attachment_risk, "attachment risk")
        _unit_bar(him.operational_caution, "operational caution")
        _signed_bar(him.curiosity_vs_suspicion, "curiosity ↔ suspicion",
                    "−1 = suspicious, +1 = curious")
        _unit_bar(him.willingness_break_protocol, "willingness break protocol")

    st.divider()

    # ── Predicted Tension (PTE) ───────────────────────────────────────────
    st.markdown("#### Predicted Tension (next scene)")
    _pte_min = st.slider("min_urgency_to_enforce", 0.0, 1.0, 0.55, 0.01, key="pte_min_urgency")
    _pte_repeat = st.slider("repetition_window", 1, 12, 5, 1, key="pte_repetition_window")
    _pte_max_beats = st.slider("max_required_beats", 1, 4, 2, 1, key="pte_max_required_beats")
    _pte_third_party = st.checkbox("allow_third_party_intrusion", value=True, key="pte_allow_third_party")

    from harness.consequence.models import PTEPolicy
    _policy = PTEPolicy(
        min_urgency_to_enforce=_pte_min,
        repetition_window=_pte_repeat,
        max_required_beats=_pte_max_beats,
        allow_third_party_intrusion=_pte_third_party,
    )
    _scored_live = score_scenarios(_traj, policy=_policy)
    _chosen_live = select_primary_scenario(_scored_live, policy=_policy)

    if _scored_live:
        for _idx, _sc in enumerate(_scored_live[:5], start=1):
            _badge = " **← chosen**" if _chosen_live and _chosen_live.type == _sc.type else ""
            st.markdown(f"{_idx}. **{_sc.type}** — urgency `{_sc.urgency:.2f}` / confidence `{_sc.confidence:.2f}`{_badge}")
            if _sc.trigger_conditions:
                st.caption("Triggers: " + "; ".join(_sc.trigger_conditions))

    _choices = [s.type for s in _scored_live]
    if _choices:
        _default_idx = _choices.index(_chosen_live.type) if _chosen_live else 0
        _override = st.selectbox("Manual override scenario", options=_choices, index=_default_idx, key="pte_override")
        _manual = next((x for x in _scored_live if x.type == _override), None)
        if st.button("Apply PTE override", key="pte_apply_override"):
            _traj.pte_pending = _manual
            save_trajectory_state(_traj, WORKSPACE_ROOT)
            st.success(f"Pending scenario set to {_override}.")
            st.rerun()
    # ── Active perception bias + required misread ───────────────────────
    st.markdown("#### Active Perception Bias")
    _bias_phx = _traj.perception_bias_active.phoenix
    _bias_him = _traj.perception_bias_active.him
    _bp_col1, _bp_col2 = st.columns(2)
    with _bp_col1:
        st.markdown("**Phoenix**")
        st.caption(
            f"bias: `{_bias_phx.bias or 'none'}` · intensity: `{_bias_phx.intensity:.2f}` "
            f"· source: `{_bias_phx.source_cf_id or 'n/a'}`"
        )
    with _bp_col2:
        st.markdown("**Him**")
        st.caption(
            f"bias: `{_bias_him.bias or 'none'}` · intensity: `{_bias_him.intensity:.2f}` "
            f"· source: `{_bias_him.source_cf_id or 'n/a'}`"
        )

    st.markdown("#### Required Misread for next scene")
    _rm = _traj.required_misread_next_scene
    if _rm is None:
        st.caption("None currently required.")
    else:
        st.markdown(
            f"- owner: `{_rm.owner}`\n"
            f"- bias: `{_rm.bias}`\n"
            f"- intensity: `{_rm.intensity:.2f}`\n"
            f"- constraint: {_rm.constraint}\n"
            f"- allowed cues: {', '.join(_rm.allowed_cues)}\n"
            f"- forbid plot breaking: `{_rm.forbid_plot_breaking}`"
        )

    st.divider()

    # ── Active behavior constraints ───────────────────────────────────────
    _constraints = compile_behavior_constraints(_traj)
    st.markdown("#### Active Behavior Constraints (next scene)")
    if _constraints.is_empty():
        st.info("No active constraints — trajectory is neutral.")
    else:
        if _constraints.required_beats:
            st.markdown("**Required beats:**")
            for b in _constraints.required_beats:
                st.markdown(f"- {b}")
        if _constraints.forbidden_beats:
            st.markdown("**Forbidden beats:**")
            for b in _constraints.forbidden_beats:
                st.markdown(f"- {b}")
        if _constraints.tone_modifiers:
            st.markdown("**Tone modifiers:**")
            for t in _constraints.tone_modifiers:
                st.markdown(f"- {t}")
        if _constraints.raw_rationale:
            st.caption(_constraints.raw_rationale)

    st.divider()

    # ── Boundaries crossed + unresolved threads ───────────────────────────
    _bc_col, _th_col = st.columns(2)
    with _bc_col:
        st.markdown("#### Boundaries crossed")
        if _traj.boundaries_crossed:
            for b in _traj.boundaries_crossed:
                st.markdown(f"- `{b}`")
        else:
            st.caption("None yet.")

    with _th_col:
        st.markdown("#### Unresolved threads")
        if _traj.unresolved_threads:
            for t in _traj.unresolved_threads:
                st.markdown(f"- {t}")
        else:
            st.caption("None yet.")

    # ── Debts ─────────────────────────────────────────────────────────────
    if _traj.debts:
        st.markdown("#### Debts")
        for d in reversed(_traj.debts[-10:]):
            _settled = " ~~settled~~" if d.settled else ""
            st.markdown(
                f"- **{d.debtor}** owes **{d.creditor}**: _{d.description}_ "
                f"(scene: `{d.scene_label}`){_settled}"
            )

    st.divider()

    # ── Last scene changelog ──────────────────────────────────────────────
    st.markdown("#### Last scene changelog")
    _post = st.session_state.get("_post_draft", {})
    _consequence = _post.get("consequence", {}) if _post else {}
    _changelog = _consequence.get("changelog", [])

    if _changelog:
        for entry in _changelog:
            arrow = "▲" if entry.new_value > entry.old_value else "▼"
            st.markdown(
                f"- `{entry.variable}` {arrow} "
                f"{entry.old_value:.3f} → {entry.new_value:.3f} — _{entry.reason}_"
            )
    else:
        st.caption("No changelog yet. Generate a scene to see what changed.")

    # ── Gate report ───────────────────────────────────────────────────────
    _gate = _consequence.get("gate_report")
    if _gate:
        st.divider()
        st.markdown("#### Irreversibility gate")
        if _gate.accepted:
            st.success(_gate.reason)
            for trigger in _gate.triggered_by:
                st.caption(f"✓ {trigger}")
        else:
            st.error(_gate.reason)
            st.caption(_gate.failed_because)

    st.divider()

    # ── Recompute consequences for last scene ─────────────────────────────
    st.markdown("#### Recompute consequences for last scene")
    st.caption(
        "If you edited the draft after generation, recompute the consequence "
        "signals from the current text. This resets trajectory state to reflect "
        "the edited scene rather than the original draft."
    )

    _post_draft_text = (_post or {}).get("draft_text", "")
    _recompute_scene_text = st.text_area(
        "Scene text to recompute from",
        value=_post_draft_text,
        height=200,
        key="traj_recompute_text",
    )
    _recompute_label = st.text_input(
        "Scene label (for debt/thread records)",
        value=st.session_state.get("draft_scene", Path("unknown")).stem
        if st.session_state.get("draft_scene") else "unknown",
        key="traj_recompute_label",
    )

    if st.button("Recompute consequences", key="traj_recompute_btn"):
        if not _recompute_scene_text.strip():
            st.warning("Paste or generate scene text first.")
        else:
            import copy
            _fresh_state = load_trajectory_state(WORKSPACE_ROOT)
            # Reload without the last outcome (remove it so we can redo)
            if _fresh_state.last_scene_outcomes:
                _fresh_state.last_scene_outcomes.pop()

            _state_before_rc = copy.deepcopy(_fresh_state)
            _signals_rc = extract_outcomes(
                _recompute_scene_text, scene_label=_recompute_label
            )
            _updated_rc, _changelog_rc = apply_consequences(
                _fresh_state, _signals_rc, scene_label=_recompute_label
            )
            _transition_rc = detect_phase_transition(_state_before_rc, _updated_rc, _updated_rc)
            if _transition_rc:
                apply_phase_transition(_updated_rc, _transition_rc)
            _scored_rc = score_scenarios(_updated_rc)
            _chosen_rc = select_primary_scenario(_scored_rc)
            _updated_rc.pte_pending = _chosen_rc
            _updated_rc, _scene_contract = activate_counterfactual_intrusions(_updated_rc)
            save_trajectory_state(_updated_rc, WORKSPACE_ROOT)

            # Update session state so changelog panel refreshes
            if "_post_draft" not in st.session_state:
                st.session_state["_post_draft"] = {}
            st.session_state["_post_draft"]["consequence"] = {
                "trajectory_state": _updated_rc,
                "outcome_signals": _signals_rc,
                "changelog": _changelog_rc,
                "transition": _transition_rc,
                "pte_scored": _scored_rc,
                "pte_chosen": _chosen_rc,
            }

            st.success(
                f"Recomputed: {len(_changelog_rc)} state change(s) applied. "
                "Trajectory state updated."
            )
            st.rerun()
