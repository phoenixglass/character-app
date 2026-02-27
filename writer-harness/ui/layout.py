from __future__ import annotations

import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

import streamlit as st
import yaml

from harness.models import TexturePolicy
from ui.session_state import init_session_state, set_narrative_value, sync_legacy_aliases


def workspace_root() -> Path:
    return Path(st.session_state["workspace_root"])


def ensure_session_state() -> None:
    init_session_state()


def scene_dir() -> Path:
    return workspace_root() / "scenes"


def outputs_dir() -> Path:
    return workspace_root() / "outputs"


def list_scenes() -> list[Path]:
    return sorted([p for p in scene_dir().glob("*") if p.suffix.lower() in {".md", ".txt"}], key=lambda p: p.name.lower())


def load_scene_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def save_scene_text(path: Path, text: str) -> None:
    if path.exists() and path.read_text(encoding="utf-8", errors="replace") == text:
        return
    path.write_text(text, encoding="utf-8")


def scene_setup_path(scene_path: Path) -> Path:
    return scene_path.with_name(f"{scene_path.stem}.setup.yaml")


def load_scene_setup(scene_path: Path) -> dict:
    setup_path = scene_setup_path(scene_path)
    payload = read_yaml(setup_path, {})
    return payload if isinstance(payload, dict) else {}


def save_scene_setup(scene_path: Path, setup: dict) -> None:
    write_yaml(scene_setup_path(scene_path), setup)


def scene_title(path: Path) -> str:
    return path.stem.replace("_", " ")


def slugify(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in value.strip())
    return "_".join(filter(None, cleaned.split("_"))) or "untitled_scene"


def create_scene(name: str) -> Path:
    file_path = scene_dir() / f"{slugify(name)}.md"
    if not file_path.exists():
        file_path.write_text("", encoding="utf-8")
    return file_path


def current_scene_path() -> Path | None:
    name = st.session_state.get("selected_scene")
    if not name:
        return None
    path = scene_dir() / name
    return path if path.exists() else None


def build_texture_policy() -> TexturePolicy:
    return TexturePolicy(
        texture_strength=int(st.session_state.get("texture_strength", 2)),
        surprise_budget=int(st.session_state.get("texture_surprise", 2)),
    )


def run_action(label: str, fn: Callable[[], dict | str | None], *, persist_result: str = ""):
    set_narrative_value("last_pipeline_call", label)
    try:
        with st.spinner(label):
            result = fn()
        st.toast(f"{label} complete", icon="✅")
        if persist_result:
            st.session_state["last_result"][persist_result] = result
        set_narrative_value("last_error", "")
        set_narrative_value("last_traceback", "")
        sync_legacy_aliases()
        return result
    except Exception as exc:  # noqa: BLE001
        set_narrative_value("last_error", str(exc))
        set_narrative_value("last_traceback", traceback.format_exc())
        st.toast(f"{label} failed", icon="❌")
        st.error(f"{label} failed: {exc}")
        return None


def add_version(label: str, text: str) -> None:
    st.session_state["versions"].append(
        {
            "label": label,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "text": text,
        }
    )


def read_yaml(path: Path, default):
    if not path.exists():
        return default
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            parsed = yaml.safe_load(handle)
    except yaml.YAMLError:
        return default
    return parsed if parsed is not None else default


def write_yaml(path: Path, data) -> None:
    with path.open("w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle, allow_unicode=True, sort_keys=False)


def segmented(title: str, values: Iterable[str], key: str):
    st.caption(title)
    return st.segmented_control(
        label=title,
        options=list(values),
        key=key,
        label_visibility="collapsed",
    )
