"""Artifact bus — central store and lane routing for all pipeline results.

Lanes
-----
prose       : narrative text suitable for rendering as markdown
setup       : YAML string with scene-setup keys
context     : HTML comment block or structured context data
data        : structured results (lint violations, sim outputs, etc.)
diagnostics : tracebacks, debug output — shown only in Developer Mode

Artifact schema
---------------
{
  "id": "<8-char uuid fragment>",
  "kind": "draft" | "revision" | "simulation" | "summary" |
          "texture_preview" | "export" | "lint" | "trajectory" | "other",
  "title": str,
  "created_at": ISO-8601 timestamp,
  "scene_id": str | None,
  "page": "WRITE" | "WORLD" | "STATE" | "TOOLS" | "EXPORT",
  "lanes": {
    "prose": str | None,
    "setup": str | None,
    "context": str | None,
    "data": dict | list | None,
    "diagnostics": str | None,
  },
  "files": [{"label": str, "path": str, "mime": str}, ...]
}
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

import streamlit as st
import yaml

# ---------------------------------------------------------------------------
# Payload classification constants
# ---------------------------------------------------------------------------

PAYLOAD_PROSE = "PROSE"
PAYLOAD_SETUP_YAML = "SETUP_YAML"
PAYLOAD_CONTEXT_BLOCK = "CONTEXT_BLOCK"
PAYLOAD_DIAGNOSTIC = "DIAGNOSTIC"
PAYLOAD_MIXED = "MIXED"

_SETUP_HINT_KEYS = {
    "date_or_day_count",
    "location_current",
    "time_of_day",
    "who_present",
    "scene_goal",
    "tone",
    "constraints",
}

_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_YAML_LINE_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*\s*:")
_TRACEBACK_RE = re.compile(r"Traceback \(most recent call last\):")


# ---------------------------------------------------------------------------
# Payload classification
# ---------------------------------------------------------------------------

def classify_payload(text: str) -> str:
    """Classify a text payload into one of five lane types.

    Returns one of PAYLOAD_PROSE | PAYLOAD_SETUP_YAML | PAYLOAD_CONTEXT_BLOCK |
    PAYLOAD_DIAGNOSTIC | PAYLOAD_MIXED.
    """
    stripped = text.strip() if text else ""
    if not stripped:
        return PAYLOAD_PROSE

    # Traceback → diagnostic
    if _TRACEBACK_RE.search(stripped):
        return PAYLOAD_DIAGNOSTIC

    # Pure HTML comment with CURRENT STATE header → context block
    if stripped.startswith("<!--") and "CURRENT STATE" in stripped.upper():
        return PAYLOAD_CONTEXT_BLOCK

    # Pure YAML dict with setup hint keys
    try:
        parsed = yaml.safe_load(stripped)
        if isinstance(parsed, dict) and set(parsed).intersection(_SETUP_HINT_KEYS):
            return PAYLOAD_SETUP_YAML
    except yaml.YAMLError:
        pass

    # Mixed: prose text that also contains embedded HTML comments
    if _HTML_COMMENT_RE.search(stripped):
        return PAYLOAD_MIXED

    # Mixed: enough YAML-looking lines alongside prose sentences
    yaml_line_count = sum(
        1 for line in stripped.splitlines()
        if _YAML_LINE_RE.match(line.strip())
    )
    prose_sentence_count = sum(
        1 for line in stripped.splitlines()
        if re.search(r"[A-Za-z]{4,}.*[.!?,]", line)
    )
    if yaml_line_count >= 3 and prose_sentence_count >= 1:
        return PAYLOAD_MIXED

    return PAYLOAD_PROSE


def split_mixed_payload(text: str) -> dict[str, str | None]:
    """Split a mixed payload into lanes.

    Returns a dict with keys: prose, setup, context, diagnostics.
    Values are str or None.
    """
    lanes: dict[str, str | None] = {
        "prose": None,
        "setup": None,
        "context": None,
        "diagnostics": None,
    }

    if not text:
        return lanes

    working = text

    # Extract HTML comment blocks
    comments = _HTML_COMMENT_RE.findall(working)
    if comments:
        current_state_comments = [c for c in comments if "CURRENT STATE" in c.upper()]
        if current_state_comments:
            lanes["context"] = "\n".join(current_state_comments)
        working = _HTML_COMMENT_RE.sub("", working)

    # Separate YAML-looking lines from prose lines
    lines = working.splitlines()
    yaml_lines: list[str] = []
    prose_lines: list[str] = []
    in_yaml = False

    for line in lines:
        stripped_line = line.strip()
        if _YAML_LINE_RE.match(stripped_line):
            in_yaml = True
            yaml_lines.append(line)
        elif in_yaml and (not stripped_line or stripped_line.startswith(" ")):
            yaml_lines.append(line)
        else:
            in_yaml = False
            prose_lines.append(line)

    if yaml_lines:
        yaml_text = "\n".join(yaml_lines).strip()
        try:
            parsed = yaml.safe_load(yaml_text)
            if isinstance(parsed, dict) and set(parsed).intersection(_SETUP_HINT_KEYS):
                lanes["setup"] = yaml_text
            else:
                # Not a setup block — treat as prose
                prose_lines.extend(yaml_lines)
        except yaml.YAMLError:
            prose_lines.extend(yaml_lines)

    prose_text = "\n".join(prose_lines).strip()
    if prose_text:
        lanes["prose"] = prose_text

    return lanes


def sanitize_prose(text: str) -> str:
    """Remove HTML comment blocks, embedded YAML, and debug output from prose."""
    if not text:
        return text

    # Remove HTML comments
    cleaned = _HTML_COMMENT_RE.sub("", text)

    # Remove sequences of YAML-looking lines
    result_lines: list[str] = []
    in_yaml = False
    for line in cleaned.splitlines():
        stripped_line = line.strip()
        if _YAML_LINE_RE.match(stripped_line):
            in_yaml = True
            continue  # skip YAML line
        elif in_yaml and (not stripped_line or stripped_line.startswith(" ")):
            continue  # skip continuation of YAML block
        else:
            in_yaml = False
            result_lines.append(line)

    return "\n".join(result_lines).strip()


# ---------------------------------------------------------------------------
# Serialization helper
# ---------------------------------------------------------------------------

def _make_serializable(obj: Any) -> Any:
    """Recursively convert Pydantic models and other objects to plain dicts/lists."""
    if isinstance(obj, list):
        return [_make_serializable(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _make_serializable(v) for k, v in obj.items()}
    if hasattr(obj, "model_dump"):
        return _make_serializable(obj.model_dump())
    if hasattr(obj, "__dict__") and not isinstance(obj, type):
        return _make_serializable(vars(obj))
    return obj


# ---------------------------------------------------------------------------
# Lane normalizer
# ---------------------------------------------------------------------------

def normalize_result_to_lanes(result: Any, label: str = "") -> dict[str, Any]:
    """Convert any pipeline result into the artifact lanes schema."""
    lanes: dict[str, Any] = {
        "prose": None,
        "setup": None,
        "context": None,
        "data": None,
        "diagnostics": None,
    }

    if result is None:
        return lanes

    # String result: classify and route
    if isinstance(result, str):
        kind = classify_payload(result)
        if kind == PAYLOAD_MIXED:
            split = split_mixed_payload(result)
            lanes["prose"] = split.get("prose")
            lanes["setup"] = split.get("setup")
            lanes["context"] = split.get("context")
        elif kind == PAYLOAD_SETUP_YAML:
            lanes["setup"] = result
        elif kind == PAYLOAD_CONTEXT_BLOCK:
            lanes["context"] = result
        elif kind == PAYLOAD_DIAGNOSTIC:
            lanes["diagnostics"] = result
        else:
            lanes["prose"] = result
        return lanes

    # Dict result: extract prose from well-known keys, rest goes to data
    if isinstance(result, dict):
        prose_text = (
            result.get("text")
            or result.get("draft_text")
            or result.get("revised_text")
            or result.get("summary_text")
            or result.get("prose")
            or ""
        )
        if prose_text and isinstance(prose_text, str):
            lanes["prose"] = prose_text

        # Everything else goes to data lane (excluding prose source keys)
        prose_keys = {"text", "draft_text", "revised_text", "summary_text", "prose"}
        remaining = {k: v for k, v in result.items() if k not in prose_keys}
        if remaining:
            lanes["data"] = _make_serializable(remaining)
        return lanes

    # List result (e.g. lint violations): goes to data lane
    if isinstance(result, list):
        lanes["data"] = _make_serializable(result)
        return lanes

    # Fallback: stringify
    lanes["prose"] = str(result)
    return lanes


# ---------------------------------------------------------------------------
# Artifact store helpers
# ---------------------------------------------------------------------------

def _ensure_artifact_store() -> None:
    """Initialize artifact store keys in session_state if missing."""
    st.session_state.setdefault("artifacts", {})
    st.session_state.setdefault("artifact_index", [])


def add_artifact(
    kind: str,
    title: str,
    scene_id: str | None,
    page: str,
    lanes: dict[str, Any],
    files: list[dict] | None = None,
) -> str:
    """Add an artifact to the central store. Returns the artifact_id."""
    _ensure_artifact_store()

    artifact_id = str(uuid.uuid4())[:8]
    artifact: dict[str, Any] = {
        "id": artifact_id,
        "kind": kind,
        "title": title,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scene_id": scene_id or None,
        "page": page,
        "lanes": {
            "prose": lanes.get("prose"),
            "setup": lanes.get("setup"),
            "context": lanes.get("context"),
            "data": lanes.get("data"),
            "diagnostics": lanes.get("diagnostics"),
        },
        "files": files or [],
    }

    st.session_state["artifacts"][artifact_id] = artifact

    index_entry = {
        "id": artifact_id,
        "kind": kind,
        "title": title,
        "scene_id": scene_id or None,
        "page": page,
        "created_at": artifact["created_at"],
    }
    st.session_state["artifact_index"].insert(0, index_entry)

    return artifact_id


def get_artifacts(
    kind: str | None = None,
    scene_id: str | None = None,
) -> list[dict]:
    """Return artifacts from the store, newest first, optionally filtered."""
    _ensure_artifact_store()
    index = st.session_state.get("artifact_index", [])
    store = st.session_state.get("artifacts", {})

    results: list[dict] = []
    for entry in index:
        if kind and entry.get("kind") != kind:
            continue
        if scene_id and entry.get("scene_id") != scene_id:
            continue
        artifact = store.get(entry["id"])
        if artifact:
            results.append(artifact)
    return results
