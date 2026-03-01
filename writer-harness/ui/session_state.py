from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

import streamlit as st
from streamlit.errors import StreamlitAPIException


UI_DEFAULTS: dict[str, Any] = {
    "page": "Draft",
    "page_selector": "Draft",
    "scene_search": "",
    "scene_selector": "",
    "new_scene_name": "",
    "rename_scene": "",
    "confirm_delete": False,
    "world_section": "Lore",
    "world_search": "",
    "world_selected": "",
    "simulator_enabled": True,
    "texture_enabled": True,
    "texture_strength": 2,
    "texture_surprise": 2,
    "authenticated": False,
    "developer_mode": False,
    "auto_save_drafts": True,
}

NARRATIVE_DEFAULTS: dict[str, Any] = {
    "selected_scene": "",
    "draft_text": "",
    "draft_text_prose": "",   # canonical prose-only editor binding
    "pending_draft_text": None,
    "lane_notice": "",         # UI banner: load result, missing prose, etc.
    "last_prompt_contract": {},  # diagnostics: exact inputs sent to pipeline
    "versions": [],
    "last_result": {},
    "last_pipeline_call": None,
    "last_error": "",
    "last_traceback": "",
    "scene_setup": {},
    "scene_setup_yaml": "",
    "context_cards": {},
    "loaded_context_note": "",
    "loaded_scene_kind": "prose",
    "qs_enabled": True,
    "qs_mode": "STANDARD",
    "qs_last_plan": {},
    "qs_last_judge": {},
    "qs_last_rewrite": {},
    "qs_last_bundle": {},
    "voice_bank_enabled": True,
    "voice_bank_hits": [],
    "canon_hits": [],
    "required_misread": None,
    "tension_protocol_enabled": True,
    "tension_llm_lint_enabled": False,
    "tension_last_intent": {},
    "tension_last_lint": {},
}


LEGACY_KEY_TO_BUCKET = {
    "page": ("ui_state", "page"),
    "selected_scene": ("narrative_state", "selected_scene"),
    "draft_text": ("narrative_state", "draft_text"),
    "draft_text_prose": ("narrative_state", "draft_text_prose"),
    "pending_draft_text": ("narrative_state", "pending_draft_text"),
    "lane_notice": ("narrative_state", "lane_notice"),
    "last_prompt_contract": ("narrative_state", "last_prompt_contract"),
    "versions": ("narrative_state", "versions"),
    "last_result": ("narrative_state", "last_result"),
    "last_pipeline_call": ("narrative_state", "last_pipeline_call"),
    "last_error": ("narrative_state", "last_error"),
    "last_traceback": ("narrative_state", "last_traceback"),
    "scene_setup": ("narrative_state", "scene_setup"),
    "scene_setup_yaml": ("narrative_state", "scene_setup_yaml"),
    "context_cards": ("narrative_state", "context_cards"),
    "loaded_context_note": ("narrative_state", "loaded_context_note"),
    "loaded_scene_kind": ("narrative_state", "loaded_scene_kind"),
    "qs_enabled": ("narrative_state", "qs_enabled"),
    "qs_mode": ("narrative_state", "qs_mode"),
    "qs_last_plan": ("narrative_state", "qs_last_plan"),
    "qs_last_judge": ("narrative_state", "qs_last_judge"),
    "qs_last_rewrite": ("narrative_state", "qs_last_rewrite"),
    "qs_last_bundle": ("narrative_state", "qs_last_bundle"),
    "voice_bank_enabled": ("narrative_state", "voice_bank_enabled"),
    "voice_bank_hits": ("narrative_state", "voice_bank_hits"),
    "canon_hits": ("narrative_state", "canon_hits"),
    "required_misread": ("narrative_state", "required_misread"),
    "tension_protocol_enabled": ("narrative_state", "tension_protocol_enabled"),
    "tension_llm_lint_enabled": ("narrative_state", "tension_llm_lint_enabled"),
    "tension_last_intent": ("narrative_state", "tension_last_intent"),
    "tension_last_lint": ("narrative_state", "tension_last_lint"),
    "texture_enabled": ("ui_state", "texture_enabled"),
    "texture_strength": ("ui_state", "texture_strength"),
    "texture_surprise": ("ui_state", "texture_surprise"),
    "simulator_enabled": ("ui_state", "simulator_enabled"),
    "authenticated": ("ui_state", "authenticated"),
    "developer_mode": ("ui_state", "developer_mode"),
}


def _default_workspace() -> str:
    default_workspace = Path(__file__).resolve().parents[1] / "workspace"
    fallback_workspace = Path("workspace").resolve()
    return str(default_workspace if default_workspace.exists() else fallback_workspace)


def init_session_state() -> None:
    st.session_state.setdefault("workspace_root", _default_workspace())

    # Artifact bus — top-level keys, not nested in narrative_state to avoid
    # sync confusion.  _ensure_artifact_store() in ui.artifacts calls these
    # same setdefaults, so they are safe to call multiple times.
    st.session_state.setdefault("artifacts", {})
    st.session_state.setdefault("artifact_index", [])

    ui_state = st.session_state.setdefault("ui_state", deepcopy(UI_DEFAULTS))
    narrative_state = st.session_state.setdefault("narrative_state", deepcopy(NARRATIVE_DEFAULTS))

    for key, value in UI_DEFAULTS.items():
        ui_state.setdefault(key, deepcopy(value))
    for key, value in NARRATIVE_DEFAULTS.items():
        narrative_state.setdefault(key, deepcopy(value))

    # Backfill nested state from legacy scalar keys if present.
    for key, (bucket_name, bucket_key) in LEGACY_KEY_TO_BUCKET.items():
        if key in st.session_state:
            st.session_state[bucket_name][bucket_key] = st.session_state[key]

    sync_legacy_aliases()


def sync_legacy_aliases() -> None:
    ui_state = st.session_state.get("ui_state", {})
    narrative_state = st.session_state.get("narrative_state", {})

    for key, (bucket_name, bucket_key) in LEGACY_KEY_TO_BUCKET.items():
        source = ui_state if bucket_name == "ui_state" else narrative_state
        try:
            st.session_state[key] = source.get(bucket_key)
        except StreamlitAPIException:
            # Some legacy aliases (for example, `draft_text`) are now bound to widgets.
            # Once Streamlit has instantiated the widget in this run, reassigning that key
            # raises and can crash the app. Keep the nested bucket as source of truth and
            # skip stale top-level alias updates for locked widget keys.
            continue


def ui_value(key: str, default: Any = None) -> Any:
    return st.session_state.get("ui_state", {}).get(key, default)


def narrative_value(key: str, default: Any = None) -> Any:
    return st.session_state.get("narrative_state", {}).get(key, default)


def set_ui_value(key: str, value: Any) -> None:
    st.session_state["ui_state"][key] = value
    sync_legacy_aliases()


def set_narrative_value(key: str, value: Any) -> None:
    st.session_state["narrative_state"][key] = value
    sync_legacy_aliases()


def session_state_snapshot() -> dict[str, Any]:
    return {
        "workspace_root": st.session_state.get("workspace_root"),
        "ui_state": deepcopy(st.session_state.get("ui_state", {})),
        "narrative_state": deepcopy(st.session_state.get("narrative_state", {})),
    }
