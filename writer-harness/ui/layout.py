from __future__ import annotations

import traceback
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable

import streamlit as st
import yaml

from harness.models import TexturePolicy


def workspace_root() -> Path:
    return Path(st.session_state["workspace_root"])


def ensure_session_state() -> None:
    default_workspace = Path(__file__).resolve().parents[1] / "workspace"
    fallback_workspace = Path("workspace").resolve()
    st.session_state.setdefault(
        "workspace_root",
        str(default_workspace if default_workspace.exists() else fallback_workspace),
    )
    st.session_state.setdefault("page", "WRITE")
    st.session_state.setdefault("selected_scene", "")
    st.session_state.setdefault("draft_text", "")
    st.session_state.setdefault("versions", [])
    st.session_state.setdefault("last_result", {})
    st.session_state.setdefault("last_error", "")
    st.session_state.setdefault("last_traceback", "")
    st.session_state.setdefault("texture_enabled", True)
    st.session_state.setdefault("texture_strength", 2)
    st.session_state.setdefault("texture_surprise", 2)
    st.session_state.setdefault("simulator_enabled", True)


def scene_dir() -> Path:
    return workspace_root() / "scenes"


def outputs_dir() -> Path:
    return workspace_root() / "outputs"


def list_scenes() -> list[Path]:
    return sorted([p for p in scene_dir().glob("*") if p.suffix.lower() in {".md", ".txt"}], key=lambda p: p.name.lower())


def load_scene_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def save_scene_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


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
    try:
        with st.spinner(label):
            result = fn()
        st.toast(f"{label} complete", icon="✅")
        if persist_result:
            st.session_state["last_result"][persist_result] = result
        st.session_state["last_error"] = ""
        st.session_state["last_traceback"] = ""
        return result
    except Exception as exc:  # noqa: BLE001
        st.session_state["last_error"] = str(exc)
        st.session_state["last_traceback"] = traceback.format_exc()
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
