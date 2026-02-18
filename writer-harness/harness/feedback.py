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


def _corrections_path(workspace_root: Path) -> Path:
    return workspace_root / _CORRECTIONS_FILE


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
