"""Feedback engine — learns from user edits to improve future drafts.

When a user edits AI-generated text, this module:
1. Computes sentence-level diffs between original and edited versions
2. Extracts correction pairs (what the AI wrote → what the user preferred)
3. Stores corrections in a JSON log
4. Formats recent corrections for injection into future prompts
"""

import json
import re
import difflib
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional


# ---------------------------------------------------------------------------
# Text splitting — paragraph-level for this prose style
# ---------------------------------------------------------------------------


def _split_paragraphs(text: str) -> List[str]:
    """Split text into paragraphs (blank-line delimited).

    This prose style uses 1-3 sentence paragraphs with blank lines between
    every beat, so paragraph-level diffing gives the right granularity for
    meaningful corrections.
    """
    paras = re.split(r"\n\s*\n", text.strip())
    return [p.strip() for p in paras if p.strip()]


# ---------------------------------------------------------------------------
# Diff computation
# ---------------------------------------------------------------------------

def compute_corrections(
    original: str,
    edited: str,
    min_similarity: float = 0.35,
) -> List[dict]:
    """Compare original AI output with user-edited version.

    Returns a list of correction dicts:
        {"type": "replacement"|"deletion"|"insertion",
         "original": str,  # what the AI wrote
         "edited": str}    # what the user wrote instead
    """
    orig_sents = _split_paragraphs(original)
    edit_sents = _split_paragraphs(edited)

    if not orig_sents and not edit_sents:
        return []

    matcher = difflib.SequenceMatcher(None, orig_sents, edit_sents)
    corrections: List[dict] = []

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue

        if tag == "replace":
            # Pair up changed sentences
            orig_chunk = orig_sents[i1:i2]
            edit_chunk = edit_sents[j1:j2]

            # If counts match, pair 1:1
            if len(orig_chunk) == len(edit_chunk):
                for o, e in zip(orig_chunk, edit_chunk):
                    if o.strip() != e.strip():
                        corrections.append({
                            "type": "replacement",
                            "original": o.strip(),
                            "edited": e.strip(),
                        })
            else:
                # Uneven replacement — store as block
                corrections.append({
                    "type": "replacement",
                    "original": " ".join(s.strip() for s in orig_chunk),
                    "edited": " ".join(s.strip() for s in edit_chunk),
                })

        elif tag == "delete":
            for s in orig_sents[i1:i2]:
                corrections.append({
                    "type": "deletion",
                    "original": s.strip(),
                    "edited": "",
                })

        elif tag == "insert":
            for s in edit_sents[j1:j2]:
                corrections.append({
                    "type": "insertion",
                    "original": "",
                    "edited": s.strip(),
                })

    return corrections


# ---------------------------------------------------------------------------
# Storage
# ---------------------------------------------------------------------------

_CORRECTIONS_FILE = ".corrections.json"
_MEMORY_NOTES_FILE = ".memory_notes.json"
_SCENE_EXAMPLES_FILE = ".scene_examples.json"


def _corrections_path(workspace_root: Path) -> Path:
    return workspace_root / _CORRECTIONS_FILE


def _memory_notes_path(workspace_root: Path) -> Path:
    return workspace_root / _MEMORY_NOTES_FILE


def _scene_examples_path(workspace_root: Path) -> Path:
    return workspace_root / _SCENE_EXAMPLES_FILE


def _parse_scene_blocks(raw_text: str) -> List[dict]:
    """Parse `SCENE - TITLE` blocks from a plain-text scene document."""
    pattern = re.compile(
        r"(?im)^\s*SCENE\s*-\s*(?P<title>.+?)\s*$\s*(?P<body>.*?)(?=^\s*SCENE\s*-\s*.+?$|\Z)",
        flags=re.DOTALL,
    )
    scenes: List[dict] = []
    for m in pattern.finditer(raw_text):
        title = m.group("title").strip()
        body = m.group("body").strip()
        if not body:
            continue
        scenes.append({"scene": title, "text": body})
    return scenes


def _mojibake_score(text: str) -> int:
    markers = ("â€™", "â€œ", "â€", "â€”", "Ð", "Ñ", "Â", "\ufffd")
    return sum(text.count(m) for m in markers)


def _repair_mojibake(text: str) -> str:
    """Fix common UTF-8-as-Latin-1 mojibake where possible."""
    if _mojibake_score(text) == 0:
        return text
    try:
        repaired = text.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return text
    return repaired if _mojibake_score(repaired) < _mojibake_score(text) else text


def store_corrections(
    scene_name: str,
    corrections: List[dict],
    workspace_root: Path,
) -> int:
    """Append corrections to the log. Returns number stored."""
    if not corrections:
        return 0

    path = _corrections_path(workspace_root)
    existing: List[dict] = []
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, ValueError):
            existing = []

    entry = {
        "scene": scene_name,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "corrections": corrections,
    }
    existing.append(entry)

    path.write_text(
        json.dumps(existing, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return len(corrections)


def store_memory_note(
    scene_name: str,
    note: str,
    workspace_root: Path,
) -> int:
    """Append a factual memory note to the log. Returns 1 if stored."""
    clean = note.strip()
    if not clean:
        return 0

    path = _memory_notes_path(workspace_root)
    existing: List[dict] = []
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, ValueError):
            existing = []

    entry = {
        "scene": scene_name,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "note": clean,
    }
    existing.append(entry)
    path.write_text(
        json.dumps(existing, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return 1


def import_scene_examples(
    source_path: Path,
    workspace_root: Path,
    max_chars_per_scene: int = 1400,
) -> dict:
    """Import scene examples from a `SCENE - TITLE` text file."""
    if not source_path.exists():
        raise FileNotFoundError(f"Scene source not found: {source_path}")

    raw = _repair_mojibake(source_path.read_text(encoding="utf-8", errors="replace"))
    parsed = _parse_scene_blocks(raw)

    path = _scene_examples_path(workspace_root)
    existing: List[dict] = []
    if path.exists():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, ValueError):
            existing = []

    seen = {
        (
            (e.get("scene") or "").strip().lower(),
            (e.get("excerpt") or "").strip(),
        )
        for e in existing
        if isinstance(e, dict)
    }

    imported = 0
    skipped = 0
    timestamp = datetime.now(timezone.utc).isoformat()
    for item in parsed:
        excerpt = _repair_mojibake(item["text"][:max_chars_per_scene].strip())
        key = (item["scene"].strip().lower(), excerpt)
        if not excerpt or key in seen:
            skipped += 1
            continue
        existing.append(
            {
                "scene": item["scene"],
                "timestamp": timestamp,
                "source": str(source_path),
                "excerpt": excerpt,
            }
        )
        seen.add(key)
        imported += 1

    path.write_text(
        json.dumps(existing, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return {
        "parsed": len(parsed),
        "imported": imported,
        "skipped": skipped,
        "total": len(existing),
    }


def load_recent_corrections(
    workspace_root: Path,
    limit: int = 20,
) -> List[dict]:
    """Load the most recent corrections across all scenes.

    Returns individual correction dicts (flattened from entries),
    most recent first, capped at *limit*.
    """
    path = _corrections_path(workspace_root)
    if not path.exists():
        return []

    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError):
        return []

    # Flatten: most recent entries last in file, so reverse
    all_corrections: List[dict] = []
    for entry in reversed(entries):
        for c in reversed(entry.get("corrections", [])):
            all_corrections.append(c)
            if len(all_corrections) >= limit:
                return all_corrections

    return all_corrections


def load_recent_scene_examples(
    workspace_root: Path,
    limit: int = 6,
) -> List[dict]:
    """Load recent imported scene examples, most recent first."""
    path = _scene_examples_path(workspace_root)
    if not path.exists():
        return []
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError):
        return []
    return list(reversed(entries))[:limit]


def correction_count(workspace_root: Path) -> int:
    """Total number of corrections stored."""
    path = _corrections_path(workspace_root)
    if not path.exists():
        return 0
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
        return sum(len(e.get("corrections", [])) for e in entries)
    except (json.JSONDecodeError, ValueError):
        return 0


def load_recent_memory_notes(
    workspace_root: Path,
    limit: int = 20,
) -> List[dict]:
    """Load recent factual notes, most recent first."""
    path = _memory_notes_path(workspace_root)
    if not path.exists():
        return []
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, ValueError):
        return []
    return list(reversed(entries))[:limit]


def memory_note_count(workspace_root: Path) -> int:
    """Total number of memory notes stored."""
    path = _memory_notes_path(workspace_root)
    if not path.exists():
        return 0
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
        return len(entries)
    except (json.JSONDecodeError, ValueError):
        return 0


def scene_example_count(workspace_root: Path) -> int:
    """Total number of imported scene examples."""
    path = _scene_examples_path(workspace_root)
    if not path.exists():
        return 0
    try:
        entries = json.loads(path.read_text(encoding="utf-8"))
        return len(entries)
    except (json.JSONDecodeError, ValueError):
        return 0


# ---------------------------------------------------------------------------
# Prompt formatting
# ---------------------------------------------------------------------------

def format_corrections_for_prompt(
    corrections: List[dict],
) -> str:
    """Format corrections as a prompt section for the LLM.

    Produces concrete before/after examples that teach the model
    the author's specific preferences.
    """
    if not corrections:
        return ""

    replacements = [c for c in corrections if c["type"] == "replacement"]
    deletions = [c for c in corrections if c["type"] == "deletion"]

    lines: List[str] = []
    lines.append(
        "## STYLE CORRECTIONS (learned from author edits)\n"
        "The author has manually corrected previous drafts. "
        "Apply these patterns to all future output.\n"
    )

    if replacements:
        lines.append("### Replacements — write the CORRECTED version, not the original:\n")
        for c in replacements:
            lines.append(f'INSTEAD OF: "{c["original"]}"')
            lines.append(f'WRITE: "{c["edited"]}"\n')

    if deletions:
        lines.append("### Deletions — the author removed these patterns. Do not write them:\n")
        for c in deletions:
            lines.append(f'REMOVE: "{c["original"]}"')

    return "\n".join(lines)


def format_memory_notes_for_prompt(notes: List[dict]) -> str:
    """Format factual continuity notes for prompt injection."""
    if not notes:
        return ""

    lines: List[str] = []
    lines.append(
        "## FACTUAL MEMORY NOTES (author-provided)\n"
        "Treat these as authoritative continuity constraints. "
        "Do not contradict them.\n"
    )
    for n in notes:
        scene = n.get("scene", "unknown")
        text = n.get("note", "").strip()
        if text:
            lines.append(f"- [{scene}] {text}")
    return "\n".join(lines)


def format_scene_examples_for_prompt(examples: List[dict]) -> str:
    """Format imported scene excerpts as style exemplars."""
    if not examples:
        return ""

    lines: List[str] = []
    lines.append(
        "## AUTHOR SCENE EXEMPLARS (imported)\n"
        "Match the pacing, paragraph rhythm, and dialogue style shown here. "
        "Do not copy lines verbatim.\n"
    )
    for ex in examples:
        scene = ex.get("scene", "unknown")
        excerpt = (ex.get("excerpt") or "").strip()
        if excerpt:
            lines.append(f"### {scene}\n{excerpt}\n")
    return "\n".join(lines)
