import yaml
from pathlib import Path
from typing import List
from harness.models import StyleRules, BannedPhrases

# Files that are loaded through their own dedicated loaders
_DEDICATED_YAMLS = {"state.yaml", "style_rules.yaml", "banned_phrases.yaml"}


def load_world_bible(workspace_root: Path) -> str:
    """Load all world-building YAMLs (everything except state/style/banned)."""
    blocks: List[str] = []
    for path in sorted(workspace_root.glob("*.yaml")):
        if path.name in _DEDICATED_YAMLS:
            continue
        with open(path, "r", encoding="utf-8") as f:
            content = f.read().strip()
        if content:
            label = path.stem.replace("_", " ").title()
            blocks.append(f"### {label}\n```yaml\n{content}\n```")
    return "\n\n".join(blocks)


def load_style_rules(path: Path) -> StyleRules:
    """Load style rules from YAML file."""
    if not path.exists():
        return StyleRules()

    with open(path, "r") as f:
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

    with open(path, "r") as f:
        data = yaml.safe_load(f) or {}

    return BannedPhrases(
        banned_regex=data.get("banned_regex", []),
        warn_regex=data.get("warn_regex", []),
    )
