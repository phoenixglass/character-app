from __future__ import annotations

from pathlib import Path

import streamlit as st

from ui.layout import outputs_dir


def render() -> None:
    st.subheader("Export")
    out = outputs_dir()
    out.mkdir(parents=True, exist_ok=True)
    files = sorted([p for p in out.glob("*") if p.is_file()], key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        st.info("No outputs yet.")
        return

    selected = st.selectbox("Output file", [p.name for p in files], key="export_selected_file")
    path = out / selected
    content = path.read_text(encoding="utf-8", errors="replace")
    st.code(content[:5000])
    st.download_button("Download output", data=content, file_name=path.name, use_container_width=True, key="export_download")
