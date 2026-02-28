"""Output / Export page.

Reads from the central artifact store (st.session_state["artifact_index"]).
Falls back to listing disk files in workspace/outputs/ for any files written
directly by pipeline actions.

Rendering rules
---------------
Writer Mode  : prose → markdown, data → table/JSON viewer, setup → hidden
               (shown only as cards), diagnostics → hidden.
Developer Mode: adds Raw expanders for setup YAML and diagnostics text.
"""
from __future__ import annotations

from pathlib import Path

import streamlit as st

from ui.artifacts import get_artifacts, _ensure_artifact_store
from ui.layout import outputs_dir
from ui.session_state import ui_value


# Kind display labels
_KIND_LABELS: dict[str, str] = {
    "draft": "Draft",
    "revision": "Revision",
    "simulation": "Simulation",
    "summary": "Summary",
    "texture_preview": "Atmosphere Preview",
    "export": "Export",
    "lint": "Lint",
    "trajectory": "Trajectory",
    "other": "Other",
}

_SEVERITY_ICON = {"error": "🔴", "warning": "🟡", "info": "🔵"}


def _render_lint_data(data: list | dict) -> None:
    """Render lint violations as a readable list."""
    violations = data if isinstance(data, list) else []
    if not violations:
        st.success("No violations found")
        return
    errors = [v for v in violations if isinstance(v, dict) and v.get("severity") == "error"]
    warnings = [v for v in violations if isinstance(v, dict) and v.get("severity") == "warning"]
    st.caption(f"{len(violations)} issue(s): {len(errors)} error(s), {len(warnings)} warning(s)")
    for v in violations:
        if not isinstance(v, dict):
            st.caption(f"• {v}")
            continue
        sev = v.get("severity", "info")
        icon = _SEVERITY_ICON.get(sev, "•")
        line_num = v.get("line_number", "")
        line_ref = f" (line {line_num})" if line_num else ""
        msg = v.get("message", str(v))
        ctx = v.get("context", "")
        st.caption(f"{icon} {msg}{line_ref}")
        if ctx:
            st.code(ctx, language=None)


def _render_data_lane(data: list | dict | None, kind: str) -> None:
    """Render the data lane appropriate to artifact kind."""
    if data is None:
        return
    st.markdown("**Results**")
    if kind == "lint":
        _render_lint_data(data)
    elif isinstance(data, list):
        if all(isinstance(i, dict) for i in data) and data:
            try:
                st.dataframe(data, use_container_width=True)
            except Exception:  # noqa: BLE001
                st.json(data)
        else:
            st.json(data)
    elif isinstance(data, dict):
        # Render each top-level key as a collapsible section
        for k, v in data.items():
            if v is None or v == {} or v == []:
                continue
            with st.expander(str(k).replace("_", " ").title(), expanded=False):
                if isinstance(v, (dict, list)):
                    st.json(v)
                else:
                    st.write(v)
    else:
        st.write(data)


def _render_artifact(artifact: dict, dev_mode: bool) -> None:
    """Render a single artifact's lanes."""
    lanes = artifact.get("lanes", {})
    kind = artifact.get("kind", "other")

    prose = lanes.get("prose")
    setup = lanes.get("setup")
    context = lanes.get("context")
    data = lanes.get("data")
    diagnostics = lanes.get("diagnostics")

    has_content = any([prose, setup, context, data, diagnostics])
    if not has_content:
        st.info("This artifact has no renderable content.")
        return

    # Prose lane — primary content
    if prose:
        st.markdown(prose)
        st.divider()

    # Data lane — structured results
    if data is not None:
        _render_data_lane(data, kind)

    # Setup lane
    if setup:
        if dev_mode:
            with st.expander("Setup YAML (raw)", expanded=False):
                st.code(setup, language="yaml")
        else:
            with st.expander("Scene Setup", expanded=False):
                st.code(setup, language="yaml")

    # Context lane
    if context:
        if dev_mode:
            with st.expander("Context block (raw)", expanded=False):
                st.code(context)

    # Diagnostics — Developer Mode only
    if diagnostics and dev_mode:
        with st.expander("Diagnostics (raw)", expanded=False):
            st.code(diagnostics, language="python")

    # Files
    files = artifact.get("files", [])
    if files:
        st.markdown("**Files**")
        for f in files:
            path = Path(str(f.get("path", "")))
            label = f.get("label", path.name)
            mime = f.get("mime", "application/octet-stream")
            if path.exists():
                st.download_button(
                    label=label,
                    data=path.read_bytes(),
                    file_name=path.name,
                    mime=mime,
                    key=f"export_dl_{artifact['id']}_{path.name}",
                )
            elif dev_mode:
                st.caption(f"⚠️ File path missing on disk: `{path}`")


def _show_disk_files() -> None:
    """Secondary panel: files written directly to workspace/outputs/."""
    out = outputs_dir()
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(
        [p for p in out.glob("*") if p.is_file()],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not files:
        return
    st.divider()
    st.markdown("#### Output files on disk")
    names = [p.name for p in files]
    selected = st.selectbox("File", names, key="export_selected_file")
    if selected:
        path = out / selected
        content = path.read_text(encoding="utf-8", errors="replace")
        st.code(content[:5000])
        st.download_button(
            "Download",
            data=content,
            file_name=path.name,
            use_container_width=True,
            key="export_download",
        )


def render() -> None:
    st.subheader("Output")

    _ensure_artifact_store()
    dev_mode = ui_value("developer_mode", False)

    artifact_index: list[dict] = st.session_state.get("artifact_index", [])

    # ── No artifacts yet ───────────────────────────────────────────────────
    if not artifact_index:
        st.info(
            "Nothing generated yet. "
            "Run **Draft Scene**, **Apply Consequences**, **Lint Draft**, or **Run Simulation** "
            "on the WRITE page to populate this view."
        )
        _show_disk_files()
        return

    # ── Filters ───────────────────────────────────────────────────────────
    all_kinds = sorted({e.get("kind", "other") for e in artifact_index})
    all_scenes = sorted({e["scene_id"] for e in artifact_index if e.get("scene_id")})

    filter_col1, filter_col2 = st.columns(2)
    with filter_col1:
        kind_options = ["All"] + [_KIND_LABELS.get(k, k.title()) for k in all_kinds]
        kind_choice = st.selectbox("Kind", kind_options, key="export_kind_filter")
        kind_filter = None if kind_choice == "All" else all_kinds[kind_options.index(kind_choice) - 1]

    with filter_col2:
        scene_options = ["All scenes"] + all_scenes
        scene_choice = st.selectbox("Scene", scene_options, key="export_scene_filter")
        scene_filter = None if scene_choice == "All scenes" else scene_choice

    # ── Filtered artifact list ─────────────────────────────────────────────
    filtered = get_artifacts(kind=kind_filter, scene_id=scene_filter)

    if not filtered:
        st.info("No artifacts match the current filter.")
        _show_disk_files()
        return

    # ── Artifact selector ─────────────────────────────────────────────────
    def _entry_label(a: dict) -> str:
        kind_label = _KIND_LABELS.get(a.get("kind", "other"), a.get("kind", ""))
        title = a.get("title", "")
        ts = a.get("created_at", "")[:16].replace("T", " ")
        scene = a.get("scene_id", "")
        scene_suffix = f" · {scene}" if scene else ""
        return f"{kind_label} — {title}{scene_suffix} ({ts})"

    labels = [_entry_label(a) for a in filtered]
    selected_idx = st.selectbox(
        "Artifact",
        range(len(labels)),
        format_func=lambda i: labels[i],
        key="export_artifact_selector",
    )

    artifact = filtered[selected_idx]

    # ── Artifact header ───────────────────────────────────────────────────
    col_a, col_b = st.columns([3, 1])
    with col_a:
        kind_label = _KIND_LABELS.get(artifact.get("kind", "other"), artifact.get("kind", ""))
        scene_id = artifact.get("scene_id", "")
        ts = artifact.get("created_at", "")[:16].replace("T", " ")
        st.markdown(f"**{kind_label}** · {artifact.get('title', '')} · {ts}")
        if scene_id:
            st.caption(f"Scene: {scene_id}")
    with col_b:
        if dev_mode:
            st.caption(f"ID: `{artifact.get('id', '')}`")

    st.divider()

    # ── Render lanes ──────────────────────────────────────────────────────
    _render_artifact(artifact, dev_mode)

    # ── Disk files (always available at bottom) ────────────────────────────
    _show_disk_files()
