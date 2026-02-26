"""Anti-Cheese / Anti-Generic Blacklist Filter.

Scans scene text for blacklisted phrases and returns a structured report.
Outputs drive the Targeted Rewrite Engine.
"""

from __future__ import annotations

BLACKLIST_TERMS: dict[str, list[str]] = {

    # Romantic / Cinematic Clichés — Immediate Delete
    "romantic_cliches": [
        "warm glow",
        "soft glow",
        "dim glow",
        "flickering light",
        "dancing shadows",
        "their eyes locked",
        "silent agreement",
        "unspoken understanding",
        "a promise and a warning",
        "electric touch",
        "claiming her mouth",
        "mapping her curves",
        "heat pooled low in her stomach",
        "breath hitching",
        "heart pounding",
        "pulse racing",
        "relentless",
        "hungry kiss",
        "tangled together",
        "lost in the moment",
        "world falling away",
        "nothing else existed",
        "time stood still",
        "a wave crashed over her",
        "aching need",
        "aching hunger",
        "aching something",
        "desperate kiss",
        "urgent kiss",
        "possessive grip",
        "dominant presence",
        "raw intensity",
    ],

    # MFA Workshop Disease
    "mfa_cliches": [
        "the absurdity of it all",
        "she filed it away",
        "another move in the game",
        "this was their game",
        "the tension was palpable",
        "a study in contrasts",
        "a study in power",
        "it said everything",
        "it said nothing",
        "the silence spoke volumes",
        "heavy silence",
        "charged silence",
        "thick silence",
        "pregnant silence",
        "loaded silence",
    ],

    # Netflix Thriller Dialogue Filler
    "thriller_dialogue": [
        "are you sure?",
        "trust me.",
        "you don't understand.",
        "you have no idea.",
        "you have no choice.",
        "this changes everything.",
        "we're running out of time.",
        "you're not safe.",
        "it's complicated.",
        "you wouldn't get it.",
        "you're different.",
    ],

    # Fake Psychological Insight
    "fake_psychology": [
        "she realized",
        "she understood",
        "in that moment she knew",
        "something shifted inside her",
        "something broke inside him",
        "something changed between them",
        "he saw her differently now",
        "she saw him clearly now",
    ],

    # Generic Interior Monologue Padding
    "interior_padding": [
        "the room settled",
        "the night pressed in",
        "the air felt heavy",
        "the atmosphere shifted",
        "the world narrowed",
        "the world expanded",
        "everything felt unreal",
        "it didn't feel real",
    ],

    # Lazy Sensory Writing
    "lazy_sensory": [
        "antiseptic smell",
        "stale coffee smell",
        "squeaky cart",
        "buzzing fluorescent light",
        "flickering bulb",
        "dust motes dancing",
        "draft through the window",
    ],

    # Power-Dynamics Fanfiction
    "power_fanfic": [
        "command and connection",
        "dominance and submission",
        "predator and prey",
        "a dangerous man",
        "a powerful man",
        "the most powerful man in the world",
        "alpha energy",
    ],

    # Over-Explanation of Attraction
    "attraction_overexplanation": [
        "she wanted him",
        "she couldn't deny it",
        "she was drawn to him",
        "she was addicted to him",
        "he was intoxicating",
        "he was magnetic",
    ],

    # Overused AI Metaphors
    "lazy_metaphors": [
        "like a wave",
        "like a storm",
        "like gravity",
        "like fire",
        "like electricity",
        "like ice",
        "like a magnet",
    ],

    # Him — Voice Integrity Ban
    "him_voice_ban": [
        "i need you.",
        "i can't stop thinking about you.",
        "you drive me crazy.",
        "you're mine.",
        "i want you.",
    ],

    # Micro-Bans (Flag for Tightening, not auto-delete)
    "micro_bans": [
        "very",
        "suddenly",
        "just",
        "really",
        "completely",
        "totally",
        "literally",
        "somehow",
    ],
}

# Categories where a match should block output (others are soft flags)
_BLOCK_CATEGORIES: frozenset[str] = frozenset({
    "romantic_cliches",
    "mfa_cliches",
    "thriller_dialogue",
    "fake_psychology",
    "interior_padding",
    "lazy_sensory",
    "power_fanfic",
    "attraction_overexplanation",
    "lazy_metaphors",
    "him_voice_ban",
})

# Map category to suggestion type for the rewrite engine
_CATEGORY_TO_SUGGESTION: dict[str, str] = {
    "romantic_cliches": "de-romanticize",
    "mfa_cliches": "de-explain",
    "thriller_dialogue": "harden-dialogue",
    "fake_psychology": "delete",
    "interior_padding": "delete",
    "lazy_sensory": "swap-detail",
    "power_fanfic": "replace",
    "attraction_overexplanation": "delete",
    "lazy_metaphors": "replace",
    "him_voice_ban": "replace",
    "micro_bans": "tighten",
}


def apply_blacklist_filter(scene_text: str) -> dict:
    """Scan scene text for blacklisted phrases.

    Returns a dict with:
      - ``blocked`` (bool): True if any block-severity hits found.
      - ``flags`` (list[dict]): One entry per hit with category, term, severity.

    Enforcement Rule:
      If blocked == True:
        → DO NOT OUTPUT SCENE
        → Trigger targeted rewrite
        → Replace or delete flagged spans
        → Re-run filter before finalizing
    """
    flagged: list[dict] = []
    lower_text = scene_text.lower()

    for category, terms in BLACKLIST_TERMS.items():
        for term in terms:
            if term in lower_text:
                severity = "block" if category in _BLOCK_CATEGORIES else "tighten"
                suggestion_type = _CATEGORY_TO_SUGGESTION.get(category, "replace")
                flagged.append({
                    "category": category,
                    "term": term,
                    "severity": severity,
                    "suggestion_type": suggestion_type,
                })

    return {
        "blocked": any(f["severity"] == "block" for f in flagged),
        "flags": flagged,
    }


def get_suggestion_type(category: str) -> str:
    """Return the default rewrite suggestion type for a blacklist category."""
    return _CATEGORY_TO_SUGGESTION.get(category, "replace")
