from __future__ import annotations

from pathlib import Path

import streamlit as st

from ui.layout import segmented, workspace_root


CONTROLLED_CAPTIVITY_PROFILE = {
    "texture_profile": "controlled_captivity",
    "site_type": "putin_controlled_space",
    "security_posture": 0.95,
    "protocol_strictness": 0.95,
    "notes": "Controlled Captivity profile for Putin-controlled spaces.",
}


def _library_root(section: str) -> Path:
    root = workspace_root() / "lore"
    if section == "Lore":
        return root
    return root / section.lower()


def _list_entries(section: str) -> list[Path]:
    base = _library_root(section)
    base.mkdir(parents=True, exist_ok=True)
    return sorted([p for p in base.glob("*") if p.is_file()], key=lambda p: p.name.lower())


def render(default_section: str = "Lore") -> None:
    selected_section = segmented("WORLD library", ["Lore", "Characters", "Locations"], "world_section")
    section = selected_section or default_section
    entries = _list_entries(section)

    left, right = st.columns([1.2, 2.2])

    with left:
        search = st.text_input("Search entries", key="world_search")
        filtered = [p for p in entries if search.lower() in p.name.lower()]
        names = [p.name for p in filtered]
        selected = st.selectbox("Entries", names, key="world_selected") if names else ""

        uploader = st.file_uploader(
            "Import entry",
            type=["yaml", "yml", "md", "txt"],
            key="world_import_uploader",
        )
        if uploader is not None:
            st.caption(f"Selected: {uploader.name}")
            if st.button("Apply Import", use_container_width=True, key="world_apply_import"):
                target = _library_root(section) / uploader.name
                try:
                    target.write_bytes(uploader.getvalue())
                    st.toast(f"Imported {uploader.name}", icon="✅")
                    st.success(f"Import succeeded: {uploader.name}")
                    st.session_state["world_selected"] = uploader.name
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.toast(f"Import failed: {uploader.name}", icon="❌")
                    st.error(f"Import failed for {uploader.name}: {exc}")

        if selected:
            selected_path = _library_root(section) / selected
            content = selected_path.read_text(encoding="utf-8", errors="replace")
            st.download_button("Export YAML", content, file_name=f"{selected_path.stem}.yaml", use_container_width=True)
            st.download_button("Export MD", content, file_name=f"{selected_path.stem}.md", use_container_width=True)

    with right:
        st.subheader(f"{section} Editor")
        if selected:
            selected_path = _library_root(section) / selected
            body = st.text_area("Entry content", value=selected_path.read_text(encoding="utf-8", errors="replace"), height=520)
            c1, c2, c3 = st.columns(3)
            if c1.button("Save", use_container_width=True, type="primary"):
                selected_path.write_text(body, encoding="utf-8")
                st.toast("Entry saved", icon="✅")
            if c2.button("Cancel", use_container_width=True):
                st.rerun()
            if section == "Locations" and c3.button("Apply Controlled Captivity profile", use_container_width=True):
                selected_path.write_text(f"{body}\n\n{CONTROLLED_CAPTIVITY_PROFILE}\n", encoding="utf-8")
                st.toast("Controlled Captivity profile appended", icon="✅")
        else:
            st.info("Select or import an entry to edit.")
