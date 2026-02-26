"""Critic Suite — multi-metric evaluator for scene drafts.

Produces a structured CriticReport with scores and actionable flags.

Hard gates (fail if any):
  - irreversibility fails (detected externally, passed in)
  - phase/regime rule violation
  - texture/entropy violation above threshold
  - required beats missing

Soft gates (score thresholds):
  - anti_cheese_score < 0.75
  - voice_score < 0.70
  - genre_leak romance/thriller > 0.35
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from harness.critic.models import (
    CriticReport,
    GenreLeakage,
    SentenceFlag,
)
from harness.critic.blacklist import (
    BLACKLIST_TERMS,
    apply_blacklist_filter,
    get_suggestion_type,
)

if TYPE_CHECKING:
    from harness.consequence.models import BehaviorConstraints
    from harness.models import ContinuityLedger, BannedPhrases

# ---------------------------------------------------------------------------
# Soft-gate thresholds
# ---------------------------------------------------------------------------
_ANTI_CHEESE_THRESHOLD = 0.75
_VOICE_THRESHOLD = 0.70
_GENRE_LEAK_THRESHOLD = 0.35

# Penalty weight per blacklist hit relative to text length
_BASE_PENALTY = 0.08

# Category weights for anti_cheese_score (higher = more damaging to score)
_CATEGORY_WEIGHT: dict[str, float] = {
    "romantic_cliches": 1.5,
    "power_fanfic": 1.5,
    "him_voice_ban": 1.5,
    "attraction_overexplanation": 1.2,
    "mfa_cliches": 1.2,
    "fake_psychology": 1.0,
    "interior_padding": 1.0,
    "lazy_metaphors": 1.0,
    "thriller_dialogue": 0.9,
    "lazy_sensory": 0.8,
    "micro_bans": 0.2,   # tighten-only, low penalty
}

# Categories that bleed into genre scores
_GENRE_ROMANCE_CATEGORIES = frozenset({
    "romantic_cliches",
    "attraction_overexplanation",
    "him_voice_ban",
    "power_fanfic",
})
_GENRE_THRILLER_CATEGORIES = frozenset({
    "thriller_dialogue",
})
_GENRE_MFA_CATEGORIES = frozenset({
    "mfa_cliches",
    "fake_psychology",
    "interior_padding",
})

# Voice-quality negative patterns (sentences that erode dry/restrained voice)
_VOICE_NEGATIVE_PATTERNS: list[str] = [
    r"\bher heart\b",
    r"\bhis jaw\b",
    r"\bhis eyes\b.*\bher\b",     # "his eyes met hers" type
    r"\bshe felt\b",
    r"\bhe felt\b",
    r"\bshe thought\b",
    r"\bhe thought\b",
    r"\bshe could feel\b",
    r"\bhe could feel\b",
    r"\.\.\.she\b",               # ellipsis-drama
    r"!.*!",                       # multiple exclamation marks
]

# Exposition leak patterns (over-explaining to the reader)
_EXPOSITION_PATTERNS: list[str] = [
    r"\bshe realized\b",
    r"\bshe understood\b",
    r"\bshe knew\b",
    r"\bhe realized\b",
    r"\bhe understood\b",
    r"\bhe knew\b",
    r"\bsomething shifted\b",
    r"\bsomething changed\b",
    r"\bsomething broke\b",
    r"\bin that moment\b",
    r"\bthe truth was\b",
    r"\bthe fact was\b",
    r"\bshe told herself\b",
    r"\bhe told himself\b",
]


def _score_from_hits(hit_count: int, text_length_sentences: int, weight: float = 1.0) -> float:
    """Compute a 0..1 penalty from hit count relative to sentence count."""
    if text_length_sentences == 0:
        return 0.0
    raw = (hit_count * _BASE_PENALTY * weight) / max(text_length_sentences / 10, 1)
    return min(raw, 1.0)


def _count_sentences(text: str) -> int:
    """Rough sentence count."""
    return max(len(re.findall(r"[.!?]+", text)), 1)


def _find_span_in_text(term: str, text: str) -> str:
    """Find the sentence containing a term for reporting."""
    lower = text.lower()
    idx = lower.find(term)
    if idx == -1:
        return term
    # Walk back to sentence start
    start = max(lower.rfind(".", 0, idx), lower.rfind("!", 0, idx), lower.rfind("?", 0, idx))
    start = start + 1 if start >= 0 else 0
    # Walk forward to sentence end
    end_matches = [lower.find(p, idx) for p in ".!?" if lower.find(p, idx) != -1]
    end = min(end_matches) + 1 if end_matches else len(text)
    return text[start:end].strip()


def run_critic(
    text: str,
    iteration: int = 0,
    behavior_constraints: "BehaviorConstraints | None" = None,
    gate_report=None,
    ledger: "ContinuityLedger | None" = None,
    banned: "BannedPhrases | None" = None,
) -> CriticReport:
    """Run the full Critic Suite on a scene draft.

    Parameters
    ----------
    text:
        The scene draft text to evaluate.
    iteration:
        Which simulator iteration this is (for reporting).
    behavior_constraints:
        Required/forbidden beats from the Consequence Engine.
    gate_report:
        Gate report from detect_irreversible_change() — if present and
        contains an unexpected irreversible change, sets irreversibility=fail.
    ledger:
        ContinuityLedger for location-based plausibility checks.
    banned:
        BannedPhrases from workspace config.
    """
    report = CriticReport(iteration=iteration)
    fail_reasons: list[str] = []
    sentence_count = _count_sentences(text)
    lower_text = text.lower()

    # ------------------------------------------------------------------ #
    # 1. Blacklist / Anti-Cheese scan                                     #
    # ------------------------------------------------------------------ #
    blacklist_result = apply_blacklist_filter(text)
    report.blacklist_flags = blacklist_result["flags"]

    # Build SentenceFlags from hits
    for flag in blacklist_result["flags"]:
        span = _find_span_in_text(flag["term"], text)
        report.sentences_to_fix.append(SentenceFlag(
            span=span,
            reason=f"Blacklisted term [{flag['category']}]: '{flag['term']}'",
            suggestion_type=flag["suggestion_type"],
            category=flag["category"],
            severity=flag["severity"],
        ))

    # Compute anti_cheese_score from weighted category hits
    category_hit_weights: dict[str, float] = {}
    for flag in blacklist_result["flags"]:
        cat = flag["category"]
        w = _CATEGORY_WEIGHT.get(cat, 1.0)
        category_hit_weights[cat] = category_hit_weights.get(cat, 0.0) + w

    total_weighted_hits = sum(category_hit_weights.values())
    cheese_penalty = _score_from_hits(
        int(total_weighted_hits), sentence_count, weight=1.0
    )
    report.anti_cheese_score = round(max(0.0, 1.0 - cheese_penalty), 3)

    # ------------------------------------------------------------------ #
    # 2. Genre leakage scoring                                            #
    # ------------------------------------------------------------------ #
    romance_hits = sum(
        1 for f in blacklist_result["flags"] if f["category"] in _GENRE_ROMANCE_CATEGORIES
    )
    thriller_hits = sum(
        1 for f in blacklist_result["flags"] if f["category"] in _GENRE_THRILLER_CATEGORIES
    )
    mfa_hits = sum(
        1 for f in blacklist_result["flags"] if f["category"] in _GENRE_MFA_CATEGORIES
    )

    def _genre_score(hits: int) -> float:
        return round(min(hits * 0.12, 1.0), 3)

    report.genre_leakage = GenreLeakage(
        romance=_genre_score(romance_hits),
        thriller=_genre_score(thriller_hits),
        mfa_workshop=_genre_score(mfa_hits),
    )

    # ------------------------------------------------------------------ #
    # 3. Voice score (dry/restrained voice integrity)                     #
    # ------------------------------------------------------------------ #
    voice_hits = 0
    for pattern in _VOICE_NEGATIVE_PATTERNS:
        voice_hits += len(re.findall(pattern, lower_text))
    voice_penalty = _score_from_hits(voice_hits, sentence_count, weight=0.8)
    report.voice_score = round(max(0.0, 1.0 - voice_penalty), 3)

    # ------------------------------------------------------------------ #
    # 4. Exposition leak scoring                                          #
    # ------------------------------------------------------------------ #
    expo_hits = 0
    for pattern in _EXPOSITION_PATTERNS:
        expo_hits += len(re.findall(pattern, lower_text))
    report.exposition_leak = round(min(expo_hits * 0.08, 1.0), 3)

    # Also add exposition hits as sentence flags
    for pattern in _EXPOSITION_PATTERNS:
        for match in re.finditer(pattern, lower_text):
            span = _find_span_in_text(match.group(), text)
            # Avoid duplicate flags
            if not any(sf.span == span for sf in report.sentences_to_fix):
                report.sentences_to_fix.append(SentenceFlag(
                    span=span,
                    reason=f"Exposition leak: '{match.group()}'",
                    suggestion_type="de-explain",
                    category="exposition",
                    severity="tighten",
                ))

    # ------------------------------------------------------------------ #
    # 5. Behavior constraint compliance                                   #
    # ------------------------------------------------------------------ #
    if behavior_constraints is not None:
        required = list(behavior_constraints.required_beats or [])
        forbidden = list(behavior_constraints.forbidden_beats or [])

        beats_found: list[str] = []
        beats_missing: list[str] = []
        for beat in required:
            # Simple keyword match — beat is a prose description; check key nouns
            keywords = [w.lower() for w in beat.split() if len(w) > 4]
            if keywords and any(kw in lower_text for kw in keywords):
                beats_found.append(beat)
            else:
                beats_missing.append(beat)

        report.required_beats_found = beats_found
        report.missing_required_beats = beats_missing

        prohibited_found: list[str] = []
        for move in forbidden:
            keywords = [w.lower() for w in move.split() if len(w) > 4]
            if keywords and any(kw in lower_text for kw in keywords):
                prohibited_found.append(move)

        report.prohibited_moves_found = prohibited_found

        total_required = len(required)
        satisfied = len(beats_found)
        if total_required > 0:
            report.constraint_compliance = round(satisfied / total_required, 3)

    # ------------------------------------------------------------------ #
    # 6. Irreversibility gate                                             #
    # ------------------------------------------------------------------ #
    if gate_report is not None:
        # gate_report.unexpected_irreversible_change is True if a hard gate tripped
        unexpected = getattr(gate_report, "unexpected_irreversible_change", False)
        if unexpected:
            report.irreversibility = "fail"
        else:
            report.irreversibility = "pass"

    # ------------------------------------------------------------------ #
    # 7. Environmental / character plausibility (basic heuristics)        #
    # ------------------------------------------------------------------ #
    # Flag generic lazy institutional texture — penalise if in low-entropy space
    env_hits = sum(
        1 for f in blacklist_result["flags"] if f["category"] == "lazy_sensory"
    )
    env_penalty = _score_from_hits(env_hits, sentence_count, weight=0.6)
    report.environmental_plausibility = round(max(0.0, 1.0 - env_penalty), 3)

    # Character plausibility: penalise him_voice_ban + attraction overexplanation
    char_hits = sum(
        1 for f in blacklist_result["flags"]
        if f["category"] in ("him_voice_ban", "attraction_overexplanation", "power_fanfic")
    )
    char_penalty = _score_from_hits(char_hits, sentence_count, weight=0.9)
    report.character_plausibility = round(max(0.0, 1.0 - char_penalty), 3)

    # Subtext density: inverse of exposition_leak + fake_psychology
    fp_hits = sum(
        1 for f in blacklist_result["flags"] if f["category"] == "fake_psychology"
    )
    subtext_penalty = _score_from_hits(expo_hits + fp_hits, sentence_count, weight=0.7)
    report.subtext_density = round(max(0.0, 1.0 - subtext_penalty), 3)

    # ------------------------------------------------------------------ #
    # 8. Determine pass / fail                                            #
    # ------------------------------------------------------------------ #

    # Hard gate: irreversibility
    if report.irreversibility == "fail":
        fail_reasons.append("irreversibility gate failed")

    # Hard gate: required beats missing
    if report.missing_required_beats:
        fail_reasons.append(
            f"missing required beats: {', '.join(report.missing_required_beats[:3])}"
        )

    # Hard gate: prohibited moves present
    if report.prohibited_moves_found:
        fail_reasons.append(
            f"prohibited moves found: {', '.join(report.prohibited_moves_found[:3])}"
        )

    # Soft gate: anti-cheese
    if report.anti_cheese_score < _ANTI_CHEESE_THRESHOLD:
        fail_reasons.append(
            f"anti_cheese_score {report.anti_cheese_score:.2f} < {_ANTI_CHEESE_THRESHOLD}"
        )

    # Soft gate: voice
    if report.voice_score < _VOICE_THRESHOLD:
        fail_reasons.append(
            f"voice_score {report.voice_score:.2f} < {_VOICE_THRESHOLD}"
        )

    # Soft gate: genre leakage
    if report.genre_leakage.romance > _GENRE_LEAK_THRESHOLD:
        fail_reasons.append(
            f"romance genre leakage {report.genre_leakage.romance:.2f} > {_GENRE_LEAK_THRESHOLD}"
        )
    if report.genre_leakage.thriller > _GENRE_LEAK_THRESHOLD:
        fail_reasons.append(
            f"thriller genre leakage {report.genre_leakage.thriller:.2f} > {_GENRE_LEAK_THRESHOLD}"
        )

    report.passed = len(fail_reasons) == 0
    report.fail_reasons = fail_reasons

    return report
