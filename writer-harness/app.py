"""Streamlit web UI for the Writing Harness."""

import os
import yaml
import streamlit as st
from pathlib import Path

# ---------------------------------------------------------------------------
# Bootstrap: resolve workspace root BEFORE importing harness internals so the
# settings singleton picks up any env-var override we set here.
# ---------------------------------------------------------------------------
WORKSPACE_ROOT = Path(os.environ.get("WORKSPACE_ROOT", "./workspace"))
os.environ.setdefault("WORKSPACE_ROOT", str(WORKSPACE_ROOT))

from harness.config import Settings
from harness.models import ContinuityLedger, LintViolation
from harness.pipelines.draft import (
    draft_scene,
    draft_summary,
    load_continuity_ledger,
    extract_seed_text,
)
from harness.pipelines.revise import revise_draft
from harness.lint.rules import load_style_rules, load_banned_phrases
from harness.lint.style import lint_style
from harness.lint.continuity import lint_continuity
from harness.cli import create_workspace

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------
st.set_page_config(page_title="Writing Harness", page_icon="\u270E", layout="wide")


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


# ---------------------------------------------------------------------------
# Sidebar: provider settings
# ---------------------------------------------------------------------------
with st.sidebar:
    st.header("Settings")

    st.selectbox("Provider", ["openai", "anthropic"], key="provider")

    default_key = os.environ.get(
        "ANTHROPIC_API_KEY", os.environ.get("OPENAI_API_KEY", "")
    )
    st.text_input("API Key", value=default_key, type="password", key="api_key")

    default_model = (
        "gpt-4o"
        if st.session_state.get("provider", "openai") == "openai"
        else "claude-3-5-sonnet-20241022"
    )
    st.text_input("Model", value=default_model, key="model_name")
    st.number_input("Max tokens", min_value=256, max_value=16384, value=4000, key="max_tokens")

    st.divider()
    st.caption(f"Workspace: `{WORKSPACE_ROOT.resolve()}`")

    if st.button("Initialize workspace"):
        create_workspace(WORKSPACE_ROOT)
        st.success("Workspace initialized.")

# Apply settings globally so pipeline imports use them.
_apply_settings(get_settings())

# ---------------------------------------------------------------------------
# Tabs
# ---------------------------------------------------------------------------
tab_write, tab_advance, tab_draft, tab_revise, tab_lint, tab_config, tab_outputs = st.tabs(
    ["New Scene", "Advance State", "Draft", "Revise", "Lint", "Config", "Outputs"]
)

# ---- New Scene -----------------------------------------------------------
with tab_write:
    st.subheader("Create & edit a scene")

    title = st.text_input("Scene title", value="Untitled Scene")
    if st.button("Create scene"):
        scenes_dir = WORKSPACE_ROOT / "scenes"
        scenes_dir.mkdir(parents=True, exist_ok=True)
        existing = list(scenes_dir.glob("*.md"))
        next_num = len(existing) + 1
        scene_path = scenes_dir / f"{next_num:04d}_scene.md"

        state_path = WORKSPACE_ROOT / "state.yaml"
        ledger = load_continuity_ledger(state_path)

        header = (
            f"<!--\nCURRENT STATE (from state.yaml):\n"
            f"Location: {ledger.location_current}\n"
            f"Time: {ledger.time_of_day} | {ledger.date_or_day_count} | +{ledger.elapsed_time_since_last_scene}\n"
            f"Present: {', '.join(ledger.who_present)}\n"
            f"Goal: {ledger.scene_goal}\n"
            f"Tone: {ledger.tone_profile}\n"
            f"-->\n\n"
            f"# Scene {next_num:04d} \u2014 {title}\n\n"
        )
        scene_path.write_text(header, encoding="utf-8")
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
_TOD_OPTIONS = [
    "early morning", "morning", "late morning", "midday",
    "early afternoon", "afternoon", "late afternoon",
    "evening", "late evening", "night", "late night", "pre-dawn",
]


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
    st.subheader("Advance state for next scene")
    st.caption("Update what changed after the last scene. This writes to state.yaml.")

    if st.button("Reload from file", key="adv_reload"):
        # Delete the loaded flag so the pre-widget loader re-runs on rerun.
        del st.session_state["_adv_loaded"]
        st.rerun()

    # -- Location --
    st.markdown("#### Location")
    col_loc1, col_loc2 = st.columns(2)
    with col_loc1:
        adv_location = st.text_input(
            "New current location",
            key="adv_location",
        )
    with col_loc2:
        adv_location_prev = st.text_input(
            "Previous location (auto-filled)",
            key="adv_location_prev",
            help="Defaults to where the last scene took place.",
        )

    # -- Transport --
    st.markdown("#### Transport (leave blank if no travel)")
    col_t1, col_t2, col_t3, col_t4 = st.columns(4)
    with col_t1:
        adv_vehicle = st.text_input("Vehicle", key="adv_vehicle")
    with col_t2:
        adv_from = st.text_input("From", key="adv_from")
    with col_t3:
        adv_to = st.text_input("To", key="adv_to")
    with col_t4:
        adv_duration = st.text_input("Duration", key="adv_duration")

    # -- Time --
    st.markdown("#### Time")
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
        adv_elapsed = st.text_input("Time since last scene", key="adv_elapsed")

    # -- Characters --
    st.markdown("#### Characters present")
    adv_who = st.text_input(
        "Who is present (comma-separated)",
        key="adv_who",
    )

    # -- Relationship --
    st.markdown("#### Relationship tracker")
    col_r1, col_r2 = st.columns(2)
    with col_r1:
        adv_rel_elapsed = st.text_input(
            "Relationship elapsed time",
            key="adv_rel_elapsed",
        )
    with col_r2:
        adv_rel_contact = st.text_input(
            "Last contact",
            key="adv_rel_contact",
        )
    adv_rel_note = st.text_input(
        "Status note",
        key="adv_rel_note",
    )

    # -- Physical constraints --
    st.markdown("#### Physical constraints")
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

    # -- Objects --
    st.markdown("#### Persistent objects (carry between scenes)")
    adv_persistent_objects = st.text_area(
        "Items characters carry across scenes (one per line)",
        height=80,
        key="adv_persistent_objects",
    )
    st.markdown("#### Scene objects (local to this scene)")
    adv_objects = st.text_area(
        "Items specific to this location (one per line)",
        height=100,
        key="adv_objects",
    )

    # -- Goal & tone --
    st.markdown("#### Next scene")
    adv_goal = st.text_input("Scene goal", key="adv_goal")
    adv_tone = st.text_input("Tone profile", key="adv_tone")

    # -- Preview & save --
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
        new_state = {
            "location_current": adv_location.strip(),
            "location_previous": adv_location_prev.strip(),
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
            "tone_profile": adv_tone.strip(),
        }

        with open(state_path, "w") as f:
            yaml.dump(new_state, f, default_flow_style=False)
        # Delete flag and rerun — the pre-widget loader will re-read the file.
        del st.session_state["_adv_loaded"]
        st.rerun()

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
            lore_k = st.slider("Lore snippets (k)", 0, 20, 8)
            no_lore = st.checkbox("Disable lore retrieval")

            if st.button("Draft scene"):
                if not st.session_state.get("api_key"):
                    st.error("Enter your API key in the sidebar first.")
                else:
                    with st.spinner("Drafting (calling LLM)..."):
                        try:
                            result = draft_scene(
                                scene_choice,
                                WORKSPACE_ROOT,
                                lore_k=lore_k,
                                use_lore=not no_lore,
                            )

                            # Save outputs
                            scene_num = scene_choice.stem.split("_")[0]
                            output_dir = WORKSPACE_ROOT / "outputs"
                            output_dir.mkdir(exist_ok=True)

                            draft_path = output_dir / f"{scene_num}_scene_draft.md"
                            draft_path.write_text(result["draft_text"], encoding="utf-8")

                            st.success(f"Draft saved to `{draft_path.name}`")
                            st.markdown("### Draft")
                            st.markdown(result["draft_text"])

                            col1, col2 = st.columns(2)
                            with col1:
                                render_violations(result["style_violations"], "style")
                            with col2:
                                render_violations(result["continuity_violations"], "continuity")
                        except Exception as e:
                            st.error(f"Draft failed: {e}")

    else:
        # Summary / montage mode
        st.markdown(
            "Enter one beat per line. Each beat is a story event to compress "
            "into 1\u20133 sentences of tight transitional prose."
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
        lore_k_s = st.slider("Lore snippets (k)", 0, 20, 8, key="summary_lore_k")
        no_lore_s = st.checkbox("Disable lore retrieval", key="summary_no_lore")

        if st.button("Generate summary"):
            if not st.session_state.get("api_key"):
                st.error("Enter your API key in the sidebar first.")
            elif not beats.strip():
                st.error("Enter at least one beat.")
            else:
                with st.spinner("Generating summary (calling LLM)..."):
                    try:
                        result = draft_summary(
                            beats,
                            WORKSPACE_ROOT,
                            lore_k=lore_k_s,
                            use_lore=not no_lore_s,
                        )

                        output_dir = WORKSPACE_ROOT / "outputs"
                        output_dir.mkdir(exist_ok=True)

                        # Number the summary output
                        existing = list(output_dir.glob("*_summary.md"))
                        next_num = len(existing) + 1
                        summary_path = output_dir / f"{next_num:04d}_summary.md"
                        summary_path.write_text(result["draft_text"], encoding="utf-8")

                        st.success(f"Summary saved to `{summary_path.name}`")
                        st.markdown("### Summary")
                        st.markdown(result["draft_text"])

                        if result["style_violations"]:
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

        if st.button("Revise draft"):
            if not st.session_state.get("api_key"):
                st.error("Enter your API key in the sidebar first.")
            else:
                with st.spinner("Revising (calling LLM)..."):
                    try:
                        draft_text = draft_choice.read_text(encoding="utf-8", errors="replace")
                        result = revise_draft(draft_text, WORKSPACE_ROOT)

                        scene_num = draft_choice.stem.split("_")[0]
                        output_dir = WORKSPACE_ROOT / "outputs"

                        final_path = output_dir / f"{scene_num}_scene_out.md"
                        final_path.write_text(result["revised_text"], encoding="utf-8")

                        st.success(f"Revised draft saved to `{final_path.name}`")
                        st.markdown("### Revised text")
                        st.markdown(result["revised_text"])

                        col1, col2 = st.columns(2)
                        with col1:
                            render_violations(result["style_violations"], "style")
                        with col2:
                            render_violations(result["continuity_violations"], "continuity")

                        remaining = len(result["style_violations"]) + len(result["continuity_violations"])
                        if strict and remaining > 0:
                            st.error(f"Strict mode: {remaining} violation(s) remain.")
                    except Exception as e:
                        st.error(f"Revise failed: {e}")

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

    if st.button("Run lint") and text_to_lint:
        state_path = WORKSPACE_ROOT / "state.yaml"
        ledger = load_continuity_ledger(state_path)

        banned_path = WORKSPACE_ROOT / "banned_phrases.yaml"
        banned = load_banned_phrases(banned_path)

        style_v = lint_style(text_to_lint, banned, scene_location=ledger.location_current)
        cont_v = lint_continuity(text_to_lint, ledger)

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

    config_files = {
        "state.yaml": WORKSPACE_ROOT / "state.yaml",
        "style_rules.yaml": WORKSPACE_ROOT / "style_rules.yaml",
        "banned_phrases.yaml": WORKSPACE_ROOT / "banned_phrases.yaml",
    }

    cfg_choice = st.selectbox("Config file", list(config_files.keys()), key="cfg_select")
    cfg_path = config_files[cfg_choice]

    if cfg_path.exists():
        raw = cfg_path.read_text(encoding="utf-8", errors="replace")
        edited_cfg = st.text_area("YAML content", value=raw, height=500, key=f"cfg_{cfg_choice}")
        if st.button("Save config", key="save_cfg"):
            # Validate YAML before saving
            try:
                yaml.safe_load(edited_cfg)
                cfg_path.write_text(edited_cfg, encoding="utf-8")
                st.success(f"Saved `{cfg_choice}`.")
            except yaml.YAMLError as e:
                st.error(f"Invalid YAML: {e}")
    else:
        st.warning(f"`{cfg_choice}` does not exist. Run **Initialize workspace** in the sidebar first.")

# ---- Outputs -------------------------------------------------------------
with tab_outputs:
    st.subheader("View outputs")

    outputs = list_outputs()
    if not outputs:
        st.info("No outputs yet.")
    else:
        out_choice = st.selectbox("Output file", outputs, format_func=lambda p: p.name, key="out_select")
        st.markdown(f"**{out_choice.name}**")
        st.markdown(out_choice.read_text(encoding="utf-8", errors="replace"))
