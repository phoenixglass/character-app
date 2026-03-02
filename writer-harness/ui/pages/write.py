from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st
import yaml

from harness.critic.models import SimulatorConfig
from harness.lint.rules import load_banned_phrases
from harness.lint.style import lint_style
from harness.pipelines.draft import draft_scene, draft_summary, load_continuity_ledger
from harness.pipelines.revise import revise_draft
from harness.pipelines.simulate import simulate_scene
from harness.pipelines.quality import produce_gold
from harness.scene_texture import generate_scene_texture, infer_site_type, load_location_yaml
from ui.artifacts import sanitize_prose
from ui.layout import (
    add_version,
    build_texture_policy,
    create_scene,
    current_scene_path,
    default_state_path,
    list_scenes,
    load_scene_setup,
    load_scene_text,
    load_ui_state,
    run_action,
    save_scene_setup,
    save_scene_text,
    save_ui_state,
    scene_dir,
    scene_setup_path,
    workspace_root,
)
from harness.feedback import load_recent_memory_notes, store_memory_note
from ui.session_state import narrative_value, set_narrative_value, set_ui_value, ui_value

SCENE_SETUP_HINT_KEYS = {
    "date_or_day_count",
    "location_current",
    "time_of_day",
    "who_present",
    "scene_goal",
    "tone",
    "constraints",
}

DEFAULT_LOCATION_OPTIONS = ["Valdai Residence", "Kremlin", "Moscow Apartment", "Unknown"]
TIME_OF_DAY_OPTIONS = [
    "Early morning",
    "Morning",
    "Late morning",
    "Early afternoon",
    "Afternoon",
    "Late afternoon",
    "Evening",
    "Late evening",
    "Night",
    "Late night",
    "Pre-dawn",
]

# ── Lane constants ────────────────────────────────────────────────────────────
_LANE_NO_PROSE = "No prose draft yet. Setup/context loaded without changing your draft."
_LANE_YAML_ROUTED = "File contained setup data (not prose). Editor unchanged; setup populated."
_LANE_CONTEXT_ROUTED = "File contained a state comment block. Context updated; editor unchanged."


# ── Text-payload classifier ───────────────────────────────────────────────────

def classify_text_payload(text: str) -> str:
    """Classify a text payload into one of four lanes.

    Returns
    -------
    "prose"        — regular narrative text; goes into the draft editor.
    "setup_yaml"   — YAML dict with scene-setup keys; routes to scene_setup lane.
    "context_block"— HTML comment block containing ``CURRENT STATE``; routes to context lane.
    "unknown"      — could not be classified; caller decides.
    """
    stripped = text.strip()
    if not stripped:
        return "unknown"
    if stripped.startswith("<!--") and "CURRENT STATE" in stripped.upper():
        return "context_block"
    try:
        parsed = yaml.safe_load(stripped)
    except yaml.YAMLError:
        parsed = None
    if isinstance(parsed, dict) and set(parsed).intersection(SCENE_SETUP_HINT_KEYS):
        return "setup_yaml"
    return "prose"


# ── Legacy alias kept for internal callers (maps to new classifier) ───────────

def _classify_loaded_content(payload: str) -> str:
    """Internal wrapper used by save/load helpers (maps legacy labels)."""
    kind = classify_text_payload(payload)
    if kind == "setup_yaml":
        return "setup"
    if kind == "context_block":
        return "context"
    return "prose"


# ── Setup helpers ─────────────────────────────────────────────────────────────

def _as_setup_dict(payload: str) -> dict | None:
    try:
        parsed = yaml.safe_load(payload)
    except yaml.YAMLError:
        return None
    if not isinstance(parsed, dict):
        return None
    if not set(parsed).intersection(SCENE_SETUP_HINT_KEYS):
        return None
    return parsed


def _looks_like_context_comment(payload: str) -> bool:
    stripped = payload.lstrip()
    return stripped.startswith("<!--") and "CURRENT STATE" in stripped.upper()


def _split_leading_context_comment(payload: str) -> tuple[str, str]:
    """Return (leading_context_comment, remaining_text)."""
    stripped = payload.lstrip()
    if not stripped.startswith("<!--"):
        return "", payload
    end_idx = stripped.find("-->")
    if end_idx == -1:
        return "", payload
    comment = stripped[: end_idx + 3]
    if "CURRENT STATE" not in comment.upper():
        return "", payload
    remainder = stripped[end_idx + 3 :].lstrip("\n\r ")
    return comment, remainder


def _setup_from_context_comment(payload: str) -> dict:
    """Extract setup-like fields from a leading CURRENT STATE comment block."""
    comment, _ = _split_leading_context_comment(payload)
    if not comment:
        return {}
    body = comment.removeprefix("<!--").removesuffix("-->")
    key_map = {
        "location": "location_current",
        "time": "time_of_day",
        "present": "who_present",
        "goal": "scene_goal",
        "tone": "tone",
        "constraints": "constraints",
    }
    parsed: dict[str, Any] = {}
    for raw_line in body.splitlines():
        line = raw_line.strip().strip("-").strip()
        if not line or ":" not in line:
            continue
        key, value = line.split(":", 1)
        mapped = key_map.get(key.strip().lower())
        if not mapped:
            continue
        cleaned = value.strip()
        if mapped == "who_present":
            parsed[mapped] = [part.strip() for part in cleaned.split(",") if part.strip()]
        else:
            parsed[mapped] = cleaned
    return parsed


def _setup_yaml_from_dict(scene_setup: dict) -> str:
    return yaml.safe_dump(scene_setup, allow_unicode=True, sort_keys=False).strip()


def _normalize_setup(scene_setup: dict | None) -> dict:
    if not isinstance(scene_setup, dict):
        return {}
    normalized = dict(scene_setup)
    who_present = normalized.get("who_present", [])
    if isinstance(who_present, str):
        normalized["who_present"] = [name.strip() for name in who_present.split(",") if name.strip()]
    elif not isinstance(who_present, list):
        normalized["who_present"] = []
    return normalized


def _default_setup_from_ledger() -> dict:
    ledger = load_continuity_ledger(workspace_root() / "state.yaml")
    return {
        "location_current": ledger.location_current,
        "time_of_day": ledger.time_of_day,
        "date_or_day_count": ledger.date_or_day_count,
        "who_present": ledger.who_present,
        "scene_goal": ledger.scene_goal,
        "tone": "",
        "constraints": "",
    }


def _set_scene_setup(scene_setup: dict) -> None:
    normalized = _normalize_setup(scene_setup)
    set_narrative_value("scene_setup", normalized)
    set_narrative_value("scene_setup_yaml", _setup_yaml_from_dict(normalized))
    set_narrative_value("context_cards", normalized)


def _ingest_non_prose(payload: str, kind: str) -> None:
    if kind == "setup":
        setup = _as_setup_dict(payload)
        if setup:
            _set_scene_setup(setup)
            set_narrative_value("context_cards", setup)
    elif kind == "context":
        note = payload.strip()
        set_narrative_value("loaded_context_note", note)
        set_narrative_value("context_cards", {"Current Context": note[:1200]})


# ── Setup validation ──────────────────────────────────────────────────────────

def _validate_setup_for_draft(setup: dict) -> list[str]:
    """Return list of human-readable error messages for missing/invalid setup fields."""
    errors: list[str] = []
    location = str(setup.get("location_current", "")).strip()
    if not location or location.lower() in ("unknown", "not set", ""):
        errors.append("Location is missing or set to 'Unknown'. Set a real location before drafting.")
    who = setup.get("who_present", [])
    if not isinstance(who, list):
        who = []
    if not any(str(w).strip() for w in who):
        errors.append("'Present' is empty. Add at least one character before drafting.")
    goal = str(setup.get("scene_goal", "")).strip()
    if not goal:
        errors.append("Scene goal is empty. Set a goal so the model knows what to accomplish.")
    return errors


# ── Prompt contract ───────────────────────────────────────────────────────────

def _build_prompt_contract(
    action: str,
    scene_id: str,
    scene_path: Path | None,
    setup: dict,
    lore_ids: list[str] | None = None,
    voice_ids: list[str] | None = None,
    draft_source: str = "unknown",
    setup_source: str = "runtime_override",
) -> dict[str, Any]:
    """Build and store the prompt contract for a pipeline call."""
    contract: dict[str, Any] = {
        "action": action,
        "scene_id": scene_id,
        "scene_path": str(scene_path) if scene_path else None,
        "setup": {
            "location": setup.get("location_current", ""),
            "time": setup.get("time_of_day", ""),
            "present": setup.get("who_present", []),
            "goal": setup.get("scene_goal", ""),
        },
        "toggles": {
            "simulator": narrative_value("qs_enabled", True),
            "atmosphere": bool(st.session_state.get("texture_enabled", True)),
            "detail_level": int(st.session_state.get("texture_strength", 2)),
            "randomness": int(st.session_state.get("texture_surprise", 2)),
            "tension_protocol": bool(narrative_value("tension_protocol_enabled", True)),
            "tension_llm_lint": bool(narrative_value("tension_llm_lint_enabled", False)),
        },
        "retrieval": {
            "lore_ids": lore_ids or [],
            "voice_ids": voice_ids or [],
        },
        "sources": {
            "setup_source": setup_source,
            "draft_source": draft_source,
        },
    }
    set_narrative_value("last_prompt_contract", contract)
    return contract


# ── Location options ──────────────────────────────────────────────────────────

def _load_locations_from_world() -> list[str]:
    locations_path = workspace_root() / "world" / "locations.yaml"
    if not locations_path.exists():
        return []
    try:
        parsed = yaml.safe_load(locations_path.read_text(encoding="utf-8", errors="replace"))
    except yaml.YAMLError:
        return []

    def _extract(payload) -> list[str]:
        values: list[str] = []
        if isinstance(payload, str):
            cleaned = payload.strip()
            if cleaned:
                values.append(cleaned)
        elif isinstance(payload, list):
            for item in payload:
                values.extend(_extract(item))
        elif isinstance(payload, dict):
            for key in ("name", "location", "title"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    values.append(value.strip())
            for value in payload.values():
                values.extend(_extract(value))
        return values

    deduped: list[str] = []
    for location in _extract(parsed):
        if location not in deduped:
            deduped.append(location)
    return deduped


def _load_locations_from_lore_directory() -> list[str]:
    locations_dir = workspace_root() / "lore" / "locations"
    if not locations_dir.exists():
        return []

    locations: list[str] = []
    for path in sorted(locations_dir.glob("*.txt")):
        candidate = path.stem.replace("_", " ").replace("-", " ").strip()
        if not candidate:
            continue
        normalized = " ".join(word.capitalize() for word in candidate.split())
        if normalized not in locations:
            locations.append(normalized)
    return locations


def _locations_from_existing_scenes() -> list[str]:
    locations: list[str] = []
    for path in list_scenes():
        setup = load_scene_setup(path)
        if not setup:
            setup = _as_setup_dict(load_scene_text(path)) or {}
        location = str(setup.get("location_current", "")).strip() if isinstance(setup, dict) else ""
        if location and location not in locations:
            locations.append(location)
    return locations


def _location_options() -> list[str]:
    options = (
        _load_locations_from_world()
        or _load_locations_from_lore_directory()
        or _locations_from_existing_scenes()
        or DEFAULT_LOCATION_OPTIONS
    )
    if "Custom" not in options:
        options = [*options, "Custom"]
    return options


# ── Scene load/save ───────────────────────────────────────────────────────────

def _load_selected_scene() -> None:
    path = current_scene_path()
    if not path:
        return

    setup = load_scene_setup(path)
    if setup:
        _set_scene_setup(setup)
        setup_source = "per-scene setup file"
    else:
        _set_scene_setup(_default_setup_from_ledger())
        setup_source = "state.yaml"

    loaded_text = load_scene_text(path)
    context_setup = _setup_from_context_comment(loaded_text)
    if context_setup:
        merged_setup = _normalize_setup({**narrative_value("scene_setup", {}), **context_setup})
        _set_scene_setup(merged_setup)
        if setup_source == "state.yaml":
            setup_source = "scene state comment"

    context_comment, context_remainder = _split_leading_context_comment(loaded_text)
    if context_comment:
        set_narrative_value("loaded_context_note", context_comment.strip())

    if context_remainder.strip():
        loaded_text = context_remainder

    kind = _classify_loaded_content(loaded_text)
    set_narrative_value("loaded_scene_kind", kind)

    if kind == "prose":
        # Keep draft_text and draft_text_prose in sync
        set_narrative_value("draft_text", loaded_text)
        set_narrative_value("draft_text_prose", loaded_text)
        set_narrative_value("context_cards", _normalize_setup(narrative_value("scene_setup", {})))
        set_narrative_value("lane_notice", "")
        set_narrative_value("load_scene_feedback", {"setup": True, "context": True, "prose": True, "setup_source": setup_source})
        return

    _ingest_non_prose(loaded_text, kind)
    # Do NOT overwrite the editor for non-prose content.
    lane_msg = _LANE_YAML_ROUTED if kind == "setup" else _LANE_CONTEXT_ROUTED
    set_narrative_value("lane_notice", lane_msg)
    set_narrative_value("load_scene_feedback", {"setup": True, "context": True, "prose": False, "setup_source": setup_source})


def _result_text(result: dict | None) -> str:
    if not isinstance(result, dict):
        return ""
    return str(result.get("text") or result.get("draft_text") or result.get("revised_text") or "")


def _apply_pending_draft_text_update() -> None:
    pending = narrative_value("pending_draft_text")
    if pending is not None:
        set_narrative_value("pending_draft_text", None)
        set_narrative_value("draft_text", pending)
        set_narrative_value("draft_text_prose", pending)


def _queue_draft_text_update(text: str) -> None:
    set_narrative_value("pending_draft_text", text)
    st.rerun()


def _save_draft(scene_path: Path, text: str) -> None:
    kind = _classify_loaded_content(text)
    if kind != "prose":
        _ingest_non_prose(text, kind)
        set_narrative_value("loaded_scene_kind", kind)
        st.toast("Non-prose output routed to setup/context. Draft file was not overwritten.", icon="⚠️")
        return
    save_scene_text(scene_path, text)
    _auto_save_session_state()
    st.toast("Draft saved", icon="✅")


def _sync_editor_to_narrative() -> None:
    val = st.session_state.get("draft_text", "")
    set_narrative_value("draft_text", val)
    set_narrative_value("draft_text_prose", val)


def _sync_scene_setup_yaml() -> None:
    set_narrative_value("scene_setup_yaml", st.session_state.get("scene_setup_yaml", ""))


def _auto_save_session_state() -> None:
    if ui_value("auto_save_drafts", True):
        save_ui_state()


def _on_scene_selector_change() -> None:
    selected = st.session_state.get("write_scene_selector", "")
    if selected:
        set_narrative_value("selected_scene", selected)
        _load_selected_scene()


# ── Context card renderer ─────────────────────────────────────────────────────

def _render_context_card(label: str, value: str) -> None:
    st.markdown(
        f"""
        <div class='context-panel'>
          <div class='context-title'>{label}</div>
          <div>{value or '—'}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


# ── Main render ───────────────────────────────────────────────────────────────

def render() -> None:
    _apply_pending_draft_text_update()

    dev_mode = ui_value("developer_mode", False)

    with st.expander("How to use the Writing Surface"):
        st.markdown(
            """
1. Select a scene on the left.
2. Click **Load Scene** to populate the editor and setup fields.
3. Fill in Location, Time, Present, and Goal — required before drafting.
4. Write or edit prose in the center editor.
5. Click **Draft Scene** to generate. Missing setup = hard stop with a clear message.
6. Use **Save Setup** to persist setup per scene. Use **Save Draft** to persist prose.
"""
        )

    scenes = list_scenes()
    if scenes and not narrative_value("selected_scene"):
        set_narrative_value("selected_scene", scenes[0].name)
        _load_selected_scene()

    col_left, col_main, col_right = st.columns([1.2, 2.6, 1.5], gap="large")

    with col_left:
        st.subheader("Draft Registry", help="Choose which scene draft to work on.")
        query = st.text_input("Search", key="write_scene_search", help="Type part of a scene name to filter the list.")
        scene_names = [p.name for p in scenes if query.lower() in p.name.lower()]
        selected = ""
        if scene_names:
            current_selection = narrative_value("selected_scene", "")
            if current_selection not in scene_names:
                current_selection = scene_names[0]
            selected = st.selectbox(
                "Scenes",
                options=scene_names,
                index=scene_names.index(current_selection),
                key="write_scene_selector",
                on_change=_on_scene_selector_change,
            )
            set_narrative_value("selected_scene", selected)

        if selected and st.button(
            "Load scene",
            use_container_width=True,
            key="write_load_scene",
            help="Load this scene's setup and prose into the editor. If the file contains setup YAML or a state comment, it is routed to the appropriate lane — the prose editor is only updated when actual prose is found.",
        ):
            _load_selected_scene()

        if selected:
            selected_path = scene_dir() / selected
            if selected_path.exists():
                st.download_button(
                    "Download selected scene",
                    data=selected_path.read_bytes(),
                    file_name=selected_path.name,
                    mime="text/markdown",
                    use_container_width=True,
                    key="write_download_selected_scene",
                )

        load_feedback = narrative_value("load_scene_feedback", {})
        if isinstance(load_feedback, dict) and load_feedback:
            st.success("Scene loaded")
            st.caption("Loaded components:")
            st.caption(f"- Setup ({'✓' if load_feedback.get('setup') else '✗'}, source: {load_feedback.get('setup_source', '?')})")
            st.caption(f"- Context {'✓' if load_feedback.get('context') else '✗'}")
            prose_status = "✓ (inserted into Draft editor)" if load_feedback.get("prose") else "✗ (none found)"
            st.caption(f"- Prose {prose_status}")
            if not load_feedback.get("prose"):
                st.info(_LANE_NO_PROSE)

        # Lane notice banner (set after any load that doesn't put prose in editor)
        lane_notice = narrative_value("lane_notice", "")
        if lane_notice:
            st.info(lane_notice)

        new_name = st.text_input("New scene name", key="write_new_scene_name")
        c1, c2 = st.columns(2)
        if c1.button(
            "Create",
            use_container_width=True,
            key="write_create_scene",
            help="Create a new empty scene using the provided name.",
        ) and new_name.strip():
            path = create_scene(new_name)
            set_narrative_value("selected_scene", path.name)
            set_narrative_value("draft_text", "")
            set_narrative_value("draft_text_prose", "")
            set_narrative_value("loaded_scene_kind", "prose")
            set_narrative_value("lane_notice", "")
            _set_scene_setup(_default_setup_from_ledger())
            st.toast("Scene created", icon="✅")
            _auto_save_session_state()
            st.rerun()
        if c2.button(
            "Duplicate",
            use_container_width=True,
            key="write_duplicate_scene",
            help="Create a copy of the selected scene and its setup.",
        ) and selected:
            source = scene_dir() / selected
            dupe = create_scene(f"{Path(selected).stem}_copy")
            save_scene_text(dupe, source.read_text(encoding="utf-8", errors="replace"))
            setup = load_scene_setup(source)
            if setup:
                save_scene_setup(dupe, setup)
            st.toast("Scene duplicated", icon="✅")
            _auto_save_session_state()
            st.rerun()

        rename = st.text_input("Rename selected", key="write_rename_scene")
        if st.button("Rename", use_container_width=True, key="write_rename_action") and selected and rename.strip():
            target = scene_dir() / selected
            renamed = scene_dir() / f"{rename.strip().replace(' ', '_')}{target.suffix}"
            if target != renamed:
                target.rename(renamed)
                setup_source = scene_setup_path(target)
                setup_target = scene_setup_path(renamed)
                if setup_source.exists():
                    setup_source.rename(setup_target)
            set_narrative_value("selected_scene", renamed.name)
            st.toast("Scene renamed", icon="✅")
            _auto_save_session_state()
            st.rerun()

        confirm_delete = st.checkbox("Confirm delete", key="write_confirm_delete")
        if st.button("Delete", use_container_width=True, type="secondary", key="write_delete_scene") and selected and confirm_delete:
            scene_file = scene_dir() / selected
            scene_file.unlink(missing_ok=True)
            scene_setup_path(scene_file).unlink(missing_ok=True)
            set_narrative_value("selected_scene", "")
            st.toast("Scene deleted", icon="✅")
            _auto_save_session_state()
            st.rerun()

    with col_main:
        st.subheader("Draft", help="Write your scene prose here. This editor shows prose only — setup and context are in separate lanes.")
        st.caption("Scene Setup — saved per scene. Fill in all fields before drafting.")

        setup = _normalize_setup(narrative_value("scene_setup", {}) or _default_setup_from_ledger())
        r1, r2, r3, r4 = st.columns(4)

        # ── Location ──────────────────────────────────────────────────────────
        location_options = _location_options()
        current_location = str(setup.get("location_current", "")).strip()
        location_choice = current_location if current_location in location_options else "Custom"
        if location_choice not in location_options:
            location_choice = location_options[0]
        selected_location = r1.selectbox(
            "Location",
            options=location_options,
            index=location_options.index(location_choice),
            key="write_location_select",
            help="Where the scene happens. Required before drafting.",
        )
        custom_location = r1.text_input(
            "Custom location",
            value=current_location if location_choice == "Custom" else "",
            key="write_location_custom",
            placeholder="Type a location…",
        )
        setup["location_current"] = selected_location if selected_location != "Custom" else custom_location.strip()

        # ── Time ──────────────────────────────────────────────────────────────
        current_time = str(setup.get("time_of_day", "")).strip()
        time_options = [*TIME_OF_DAY_OPTIONS, "Custom"]
        time_choice = current_time if current_time in time_options else "Custom"
        selected_time = r2.selectbox(
            "Time",
            options=time_options,
            index=time_options.index(time_choice),
            key="write_time_select",
            help="Time of day for the scene.",
        )
        custom_time = r2.text_input(
            "Custom time",
            value=current_time if time_choice == "Custom" else "",
            key="write_time_custom",
            placeholder="e.g. mid-morning",
        )
        setup["time_of_day"] = selected_time if selected_time != "Custom" else custom_time.strip()

        # ── Present ───────────────────────────────────────────────────────────
        setup["who_present"] = [
            name.strip()
            for name in r3.text_input(
                "Present",
                value=", ".join(setup.get("who_present", [])),
                key="write_present",
                help="Comma-separated list of characters in the scene. Required before drafting.",
                placeholder="e.g. Phoenix, Putin",
            ).split(",")
            if name.strip()
        ]

        # ── Goal ──────────────────────────────────────────────────────────────
        setup["scene_goal"] = r4.text_input(
            "Goal",
            value=str(setup.get("scene_goal", "")),
            key="write_goal",
            help="What this scene needs to accomplish. Required before drafting.",
            placeholder="e.g. Phoenix confronts him about the letter",
        )

        # ── Tone & Constraints ────────────────────────────────────────────────
        setup["tone"] = st.text_area(
            "Scene Prompt",
            value=str(setup.get("tone", "")),
            key="write_tone",
            height=100,
            help="Write the tone, mood, and any specific guidance for this draft. Injected directly into the draft prompt.",
            placeholder="e.g. restrained and observational; no dialogue in the opening paragraph; emphasize the silence between them",
        )
        setup["constraints"] = st.text_area(
            "Constraints",
            value=str(setup.get("constraints", "")),
            key="write_constraints",
            help="Any must-follow constraints for this draft.",
            placeholder="e.g. No dialogue in the first paragraph",
        )

        # Sync setup back to session state immediately after every widget render.
        _set_scene_setup(setup)

        # ── Draft editor ──────────────────────────────────────────────────────
        st.text_area(
            "Draft",
            key="draft_text",
            height=520,
            on_change=_sync_editor_to_narrative,
            help="Write prose only. Setup and context are shown in separate panels.",
        )

        # ── Scene Setup expander (Developer Mode shows raw YAML) ──────────────
        with st.expander("Scene Setup", expanded=False):
            st.caption("Structured setup for this scene. Edit the fields above, or paste YAML here in Developer Mode.")
            if dev_mode:
                st.text_area("Scene Setup YAML", key="scene_setup_yaml", height=220, on_change=_sync_scene_setup_yaml)
                if st.button("Apply setup edits", key="write_apply_setup_yaml"):
                    parsed = _as_setup_dict(narrative_value("scene_setup_yaml", ""))
                    if parsed is None:
                        st.warning("Could not parse setup. Please use scene setup keys and valid structured format.")
                    else:
                        _set_scene_setup(parsed)
                        st.toast("Setup updated", icon="✅")
            else:
                st.caption("Enable Developer Mode (sidebar) to edit YAML directly.")

            selected_path = current_scene_path()
            if selected_path and narrative_value("loaded_scene_kind") == "setup":
                st.info("This scene file currently contains setup data, not prose.")
                if st.button("Convert to setup file", key="write_convert_setup"):
                    parsed = _as_setup_dict(load_scene_text(selected_path))
                    if parsed is None:
                        st.warning("Couldn't convert because setup parsing failed.")
                    else:
                        save_scene_setup(selected_path, parsed)
                        save_scene_text(selected_path, "")
                        _set_scene_setup(parsed)
                        set_narrative_value("loaded_scene_kind", "setup")
                        st.toast("Converted: setup moved to sidecar file. Scene draft cleared.", icon="✅")
                        st.rerun()

        with st.expander("Version snapshots", expanded=False):
            for idx, version in enumerate(reversed(narrative_value("versions", [])[-12:]), 1):
                st.caption(f"{idx}. {version['timestamp']} — {version['label']}")
                st.code(version["text"][:800])

        with st.expander("Draft Notes", expanded=False):
            st.caption(
                "Record continuity corrections and world facts here. "
                "Notes are saved and injected into every future draft prompt."
            )
            note_input = st.text_area(
                "Note",
                key="write_memory_note_input",
                height=100,
                placeholder='e.g. "the continuity rooms do not have windows"; "Phoenix never uses formal titles with him"',
            )
            if st.button("Save Note", key="write_save_memory_note", use_container_width=True):
                scene_path = current_scene_path()
                scene_name = scene_path.stem if scene_path else "general"
                clean_note = note_input.strip() if note_input else ""
                if clean_note:
                    store_memory_note(scene_name, clean_note, workspace_root())
                    st.toast("Note saved — will be injected into future drafts", icon="✅")
                else:
                    st.warning("Note is empty.")
            recent_notes = load_recent_memory_notes(workspace_root(), limit=10)
            if recent_notes:
                st.caption(f"Saved notes ({len(recent_notes)}):")
                for n in recent_notes:
                    scene_tag = n.get("scene", "?")
                    note_text = n.get("note", "")
                    if note_text:
                        st.caption(f"[{scene_tag}] {note_text}")
            else:
                st.caption("No notes saved yet.")

    with col_right:
        st.subheader("Writing Controls", help="Writing actions and tools.")
        st.checkbox("Writing Simulator", key="qs_enabled", help="Enables scene planning and quality judging before generating the final draft.")
        st.selectbox("Mode", ["FAST", "STANDARD", "HARDCORE"], key="qs_mode", help="FAST: single pass. STANDARD: plan + judge + optional rewrite. HARDCORE: always rewrites.")
        st.toggle("Auto-save draft/session", key="auto_save_drafts", help="When enabled, saving a draft or setup also snapshots UI + narrative state to workspace/.ui_state.yaml.")
        s1, s2 = st.columns(2)
        if s1.button("Save app state", use_container_width=True, key="write_save_app_state"):
            path = save_ui_state()
            st.toast(f"State saved: {path.name}", icon="✅")
        if s2.button("Load app state", use_container_width=True, key="write_load_app_state"):
            if load_ui_state():
                st.toast("State restored", icon="✅")
                st.rerun()
            else:
                st.warning("No valid saved state file was found.")
        state_path = default_state_path()
        if state_path.exists():
            st.download_button(
                "Download app state",
                data=state_path.read_bytes(),
                file_name=state_path.name,
                mime="application/x-yaml",
                use_container_width=True,
                key="write_download_app_state",
            )
        st.checkbox("Atmosphere", key="texture_enabled", help="Adds environmental detail suggestions (sounds, lighting, objects) to generated prose.")
        st.slider("Detail level", 0, 3, key="texture_strength", help="How many atmospheric details to inject (0 = off).")
        st.slider("Randomness", 0, 5, key="texture_surprise", help="How many unusual/unexpected details to include.")
        st.checkbox(
            "Tension Protocol",
            key="tension_protocol_enabled",
            help="Scene Tension Protocol: plans wants/obstacles/delta before writing, then lints for filler and missing scene change. Default ON.",
        )
        if dev_mode:
            st.checkbox(
                "LLM Lint (Tension)",
                key="tension_llm_lint_enabled",
                help="Use an additional LLM call to validate tension protocol compliance. Slower but stronger.",
            )

        if st.button(
            "Preview atmosphere notes",
            use_container_width=True,
            key="write_inject_texture",
            help="Generate atmosphere notes for the current location without drafting.",
        ):
            ledger = load_continuity_ledger(workspace_root() / "state.yaml")
            location = setup.get("location_current") or ledger.location_current
            location_yaml = load_location_yaml(str(location), workspace_root())
            site_type = str(location_yaml.get("site_type")) if isinstance(location_yaml, dict) and location_yaml.get("site_type") else infer_site_type(str(location))
            texture = generate_scene_texture(
                scene_id=narrative_value("selected_scene", "preview"),
                room_id=str(location),
                time_of_day=str(setup.get("time_of_day") or ledger.time_of_day),
                site_type=site_type,
                location_yaml=location_yaml,
                policy=build_texture_policy(),
            )
            st.caption(f"Atmosphere profile: {site_type}")
            # Render texture cleanly — avoid dumping raw dicts/lists as blobs
            if isinstance(texture, str):
                st.markdown(texture)
            elif isinstance(texture, dict):
                for _tex_key, _tex_val in texture.items():
                    if _tex_val:
                        st.caption(str(_tex_key).replace("_", " ").title())
                        if isinstance(_tex_val, (dict, list)):
                            st.json(_tex_val)
                        else:
                            st.write(str(_tex_val))
            elif texture is not None:
                st.write(str(texture))

        with st.expander("Show reasoning", expanded=False):
            st.caption(f"Loaded lane: {narrative_value('loaded_scene_kind', 'unknown')}")
            if narrative_value("qs_last_plan"):
                st.write({"plan": narrative_value("qs_last_plan")})
            if narrative_value("qs_last_judge"):
                st.write({"judge": narrative_value("qs_last_judge")})
            if narrative_value("qs_last_bundle"):
                st.write({"applied_constraints": narrative_value("qs_last_bundle")})
            if dev_mode:
                contract = narrative_value("last_prompt_contract", {})
                if contract:
                    st.caption("Prompt Contract (Developer Mode)")
                    st.json(contract)

        with st.expander("Tension Protocol", expanded=False):
            tension_intent = narrative_value("tension_last_intent", {})
            tension_lint = narrative_value("tension_last_lint", {})
            if tension_intent:
                st.caption("Planner Output")
                _wants = tension_intent.get("wants_5min", {})
                _obstacles = tension_intent.get("obstacles", {})
                if _wants:
                    st.markdown("**Wants (5 min):**")
                    for _char, _want in _wants.items():
                        st.markdown(f"- {_char}: {_want}")
                if _obstacles:
                    st.markdown("**Obstacles:**")
                    for _char, _obs in _obstacles.items():
                        st.markdown(f"- {_char}: {_obs}")
                if tension_intent.get("exposure_risk"):
                    st.markdown(f"**Exposure risk:** {tension_intent['exposure_risk']}")
                if tension_intent.get("interruption_vector"):
                    st.markdown(f"**Interruption vector:** {tension_intent['interruption_vector']}")
                if tension_intent.get("power_axis"):
                    st.markdown(f"**Power axis:** {tension_intent['power_axis']}")
                if tension_intent.get("planned_delta"):
                    st.markdown(f"**Planned delta:** {tension_intent['planned_delta']}")
                if tension_intent.get("tension_beats"):
                    st.markdown("**Tension beats:**")
                    for _b in tension_intent["tension_beats"]:
                        st.markdown(f"- {_b}")
                if dev_mode:
                    st.json(tension_intent)
            else:
                st.caption("No tension planner output yet. Run Draft Scene with Tension Protocol enabled.")
            if tension_lint:
                st.caption("Lint Results")
                _passed = tension_lint.get("passed", False)
                st.markdown(f"**Passed:** {'Yes' if _passed else 'No'}")
                st.markdown(f"**Delta achieved:** {'Yes' if tension_lint.get('delta_achieved') else 'No'}")
                st.markdown(f"**Dialogue vector OK:** {'Yes' if tension_lint.get('dialogue_vector_ok') else 'No'}")
                if tension_lint.get("generic_detail_violations"):
                    st.markdown("**Generic filler violations:**")
                    for _v in tension_lint["generic_detail_violations"]:
                        st.markdown(f"- {_v}")
                if tension_lint.get("notes"):
                    st.markdown("**Notes:**")
                    for _n in tension_lint["notes"]:
                        st.markdown(f"- {_n}")

        st.subheader("Context", help="Story facts currently in play for consistency. Read-only — edit via Scene Setup fields above.")
        context_data = narrative_value("context_cards", {}) or _normalize_setup(narrative_value("scene_setup", {}))
        if isinstance(context_data, dict) and all(k in context_data for k in ["location_current", "time_of_day", "who_present", "scene_goal"]):
            _render_context_card("Location", str(context_data.get("location_current", "—")))
            _render_context_card("Time", str(context_data.get("time_of_day", "—")))
            _render_context_card("Present", ", ".join(context_data.get("who_present", [])) or "—")
            _render_context_card("Goal", str(context_data.get("scene_goal", "—")))
            _render_context_card("Tone", str(context_data.get("tone", "—")))
            _render_context_card("Constraints", str(context_data.get("constraints", "—")))
            for extra_key, extra_val in context_data.items():
                if extra_key in {"location_current", "time_of_day", "who_present", "scene_goal", "tone", "constraints"}:
                    continue
                _render_context_card(str(extra_key), str(extra_val))
        else:
            for label, value in context_data.items() if isinstance(context_data, dict) else []:
                _render_context_card(str(label), str(value))

    # ── Action bar ────────────────────────────────────────────────────────────
    a1, a2, a3, a4, a5 = st.columns(5)

    if a1.button(
        "Draft Scene",
        use_container_width=True,
        type="primary",
        key="write_action_gold",
        help="Generate a full draft using the current Scene Setup. All required fields (Location, Present, Goal) must be filled in.",
    ):
        scene_path = current_scene_path()
        if not scene_path:
            st.error("No scene selected. Select a scene from the list and click Load Scene first.")
        else:
            # ── Hard setup validation ──────────────────────────────────────
            current_setup = _normalize_setup(narrative_value("scene_setup", {}))
            validation_errors = _validate_setup_for_draft(current_setup)
            if validation_errors:
                for err in validation_errors:
                    st.error(f"Setup required: {err}")
                st.toast("Draft aborted — fix setup first.", icon="🚫")
            else:
                # ── Build prompt contract ──────────────────────────────────
                _build_prompt_contract(
                    action="Draft (Gold)",
                    scene_id=scene_path.stem,
                    scene_path=scene_path,
                    setup=current_setup,
                    setup_source="runtime_override",
                    draft_source="pipeline output",
                )

                mode = str(narrative_value("qs_mode", "STANDARD") or "STANDARD")
                _tension_on = bool(narrative_value("tension_protocol_enabled", True))
                _tension_llm = bool(narrative_value("tension_llm_lint_enabled", False))
                result = run_action(
                    "Draft (Gold)",
                    lambda: produce_gold(
                        scene_path,
                        workspace_root(),
                        mode=mode,
                        setup_override=current_setup,
                        use_tension_protocol=_tension_on,
                        use_llm_lint=_tension_llm,
                    ),
                    persist_result="draft_gold",
                )
                drafted_text = _result_text(result)
                if isinstance(result, dict):
                    set_narrative_value("qs_last_plan", result.get("plan", {}))
                    set_narrative_value("qs_last_judge", result.get("judge", {}))
                    set_narrative_value("qs_last_rewrite", result.get("rewrite", {}))
                    set_narrative_value("qs_last_bundle", result.get("bundle", {}))
                    bundle = result.get("bundle", {}) if isinstance(result.get("bundle", {}), dict) else {}
                    set_narrative_value("voice_bank_hits", bundle.get("voice_hits", []))
                    set_narrative_value("canon_hits", bundle.get("canon_hits", []))
                    set_narrative_value("required_misread", bundle.get("required_misread"))
                    set_narrative_value("tension_last_intent", bundle.get("scene_intent", {}))
                    set_narrative_value("tension_last_lint", bundle.get("tension_lint", {}))
                    # Update contract with setup_source from pipeline result
                    contract = narrative_value("last_prompt_contract", {})
                    if isinstance(contract, dict):
                        contract["sources"]["setup_source"] = bundle.get("setup_source", "runtime_override")
                        set_narrative_value("last_prompt_contract", contract)
                if drafted_text:
                    _save_draft(scene_path, drafted_text)
                    if _classify_loaded_content(drafted_text) == "prose":
                        add_version("Gold Draft", drafted_text)
                        _queue_draft_text_update(drafted_text)
                elif result is not None:
                    st.error("Draft Scene returned no text. Check Diagnostics for details.")

    if a2.button(
        "Apply Consequences",
        use_container_width=True,
        key="write_action_revise",
        help="Revise the draft to reflect continuity and consequence updates.",
    ):
        text = narrative_value("draft_text", "")
        result = run_action("Apply consequences", lambda: revise_draft(text, workspace_root()), persist_result="revise")
        revised_text = _result_text(result)
        if revised_text:
            scene_path = current_scene_path()
            if scene_path:
                _save_draft(scene_path, revised_text)
            if _classify_loaded_content(revised_text) == "prose":
                add_version("Revision", revised_text)
                _queue_draft_text_update(revised_text)

    if a3.button("Save Snapshot", use_container_width=True, key="write_action_commit_ledger", help="Save the current draft text as a named version snapshot."):
        add_version("Manual Snapshot", narrative_value("draft_text", ""))
        _auto_save_session_state()
        st.toast("Snapshot saved", icon="✅")

    if a4.button("Lint Draft", use_container_width=True, key="write_action_lint", help="Check the draft for style violations and clichés."):
        text = narrative_value("draft_text", "")
        banned = load_banned_phrases(workspace_root() / "banned_phrases.yaml")
        violations = run_action("Lint draft", lambda: lint_style(text, banned), persist_result="lint")
        if violations is not None:
            st.session_state["last_result"]["lint"] = [v.model_dump() for v in violations]
            st.info(f"Lint found {len(violations)} issue(s)")

    if a5.button("Run Simulation", use_container_width=True, key="write_action_sim", help="Run the consequence simulation pipeline on the selected scene."):
        scene_path = current_scene_path()
        if scene_path:
            cfg = SimulatorConfig()
            result = run_action(
                "Run simulation",
                lambda: simulate_scene(scene_path, workspace_root(), simulator_config=cfg, texture_policy=build_texture_policy()),
                persist_result="simulate",
            )
            if result:
                st.success("Simulation completed")

    q1, q2, q3 = st.columns(3)
    if q1.button("Draft Scene Brief", use_container_width=True, key="write_action_summary", help="Generate a compressed summary/montage from the current draft text as beat notes."):
        beats = narrative_value("draft_text", "")
        result = run_action("Generate summary", lambda: draft_summary(beats, workspace_root()), persist_result="summary")
        summary_text = _result_text(result)
        if summary_text and _classify_loaded_content(summary_text) == "prose":
            add_version("Summary/Montage", summary_text)
            # Sanitize before appending to prevent YAML/comment blobs in editor
            clean_summary = sanitize_prose(summary_text)
            _queue_draft_text_update(f"{narrative_value('draft_text', '')}\n\n---\n{clean_summary}")
    if q2.button("Save Draft", use_container_width=True, key="write_action_commit_scene", help="Save the current prose from the editor to the scene file."):
        scene_path = current_scene_path()
        if scene_path:
            _save_draft(scene_path, narrative_value("draft_text", ""))
    if q3.button(
        "Save Setup",
        use_container_width=True,
        key="write_save_setup",
        help="Save the current Location/Time/Present/Goal fields to a per-scene setup file. This persists independently of the prose draft.",
    ):
        scene_path = current_scene_path()
        if scene_path:
            save_scene_setup(scene_path, _normalize_setup(narrative_value("scene_setup", {})))
            _auto_save_session_state()
            st.toast("Setup saved", icon="✅")
