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


def _write_if_changed(path: Path, content: str | bytes) -> bool:
    if isinstance(content, bytes):
        if path.exists() and path.read_bytes() == content:
            return False
        path.write_bytes(content)
        return True

    if path.exists() and path.read_text(encoding="utf-8", errors="replace") == content:
        return False
    path.write_text(content, encoding="utf-8")
    return True


def render(default_section: str = "Lore") -> None:
    selected_section = segmented("WORLD library", ["Lore", "Characters", "Locations"], "world_section")
    section = selected_section or default_section
    entries = _list_entries(section)

    left, right = st.columns([1.2, 2.2])

    with left:
        search = st.text_input("Search entries", key="world_search", help="Type part of a filename to filter the entry list below")
        filtered = [p for p in entries if search.lower() in p.name.lower()]
        names = [p.name for p in filtered]
        selected = st.selectbox("Entries", names, key="world_selected", help="Choose a lore file to open in the editor on the right") if names else ""

        uploader = st.file_uploader(
            "Import entry",
            type=["yaml", "yml", "md", "txt"],
            key="world_import_uploader",
            help="Upload a YAML, Markdown, or text file to add it to this library section",
        )
        if uploader is not None:
            st.caption(f"Selected: {uploader.name}")
            if st.button("Apply Import", use_container_width=True, key="world_apply_import", help="Save the uploaded file into this library section so it appears in the entry list"):
                target = _library_root(section) / uploader.name
                try:
                    updated = _write_if_changed(target, uploader.getvalue())
                    st.toast(f"Imported {uploader.name}", icon="✅")
                    st.success(f"Import {'updated' if updated else 'already up-to-date'}: {uploader.name}")
                    st.session_state["world_selected"] = uploader.name
                    st.rerun()
                except Exception as exc:  # noqa: BLE001
                    st.toast(f"Import failed: {uploader.name}", icon="❌")
                    st.error(f"Import failed for {uploader.name}: {exc}")

        if selected:
            selected_path = _library_root(section) / selected
            content = selected_path.read_text(encoding="utf-8", errors="replace")
            st.download_button("Export YAML", content, file_name=f"{selected_path.stem}.yaml", use_container_width=True, key="world_export_yaml", help="Download the selected entry as a .yaml file to your computer")
            st.download_button("Export MD", content, file_name=f"{selected_path.stem}.md", use_container_width=True, key="world_export_md", help="Download the selected entry as a .md Markdown file to your computer")

    with right:
        st.subheader(f"{section} Editor")
        if selected:
            selected_path = _library_root(section) / selected
            body = st.text_area("Entry content", value=selected_path.read_text(encoding="utf-8", errors="replace"), height=520, help="Edit the content of the selected entry here. Click Save when you're done to write changes to disk.")
            c1, c2, c3 = st.columns(3)
            if c1.button("Save", use_container_width=True, type="primary", key="world_save", help="Write your edits to the entry file on disk"):
                _write_if_changed(selected_path, body)
                st.toast("Entry saved", icon="✅")
            if c2.button("Cancel", use_container_width=True, key="world_cancel", help="Discard any unsaved edits and reload the entry from disk"):
                st.rerun()
            if section == "Locations" and c3.button("Apply Controlled Captivity profile", use_container_width=True, key="world_apply_profile", help="Append the Controlled Captivity texture profile block to this location entry. Sets security posture and protocol strictness for AI generation."):
                _write_if_changed(selected_path, f"{body}\n\n{CONTROLLED_CAPTIVITY_PROFILE}\n")
                st.toast("Controlled Captivity profile appended", icon="✅")
        else:
            st.info("Select or import an entry to edit.")
