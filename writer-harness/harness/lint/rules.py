import yaml
from pathlib import Path
from typing import List
from harness.models import StyleRules, BannedPhrases

# Files that are loaded through their own dedicated loaders
_DEDICATED_YAMLS = {"state.yaml", "style_rules.yaml", "banned_phrases.yaml"}


def load_world_bible(
    workspace_root: Path,
    max_total_chars: int = 8000,
    max_chars_per_file: int = 1200,
) -> str:
    """Load world-building YAMLs with size caps to avoid oversized prompts."""
    blocks: List[str] = []
    used = 0
    for path in sorted(workspace_root.glob("*.yaml")):
        if path.name in _DEDICATED_YAMLS:
            continue
        with open(path, "r", encoding="utf-8") as f:
            content = f.read().strip()
        if content:
            if len(content) > max_chars_per_file:
                content = content[:max_chars_per_file].rstrip() + "\n... [truncated]"
            label = path.stem.replace("_", " ").title()
            block = f"### {label}\n```yaml\n{content}\n```"
            if used + len(block) > max_total_chars:
                remaining = max_total_chars - used
                if remaining > 200:
                    blocks.append(block[:remaining].rstrip() + "\n... [truncated]")
                break
            blocks.append(block)
            used += len(block)
    return "\n\n".join(blocks)


def load_style_rules(path: Path) -> StyleRules:
    """Load style rules from YAML file."""
    if not path.exists():
        return StyleRules()

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    return StyleRules(
        hard_rules=data.get("hard_rules", {}),
        soft_preferences=data.get("soft_preferences", {}),
        output_targets=data.get("output_targets", None),
    )


def load_banned_phrases(path: Path) -> BannedPhrases:
    """Load banned phrases from YAML file."""
    if not path.exists():
        return BannedPhrases(banned_regex=[], warn_regex=[])

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    return BannedPhrases(
        banned_regex=data.get("banned_regex", []),
        warn_regex=data.get("warn_regex", []),
    )
