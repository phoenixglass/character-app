"""consequence_extract — extract OutcomeSignals from scene text.

Uses heuristic keyword/regex matching. No embeddings required.
Can be upgraded to semantic extraction later without changing the interface.
"""

from __future__ import annotations

import re
from typing import Optional

from .models import OutcomeSignals


# ---------------------------------------------------------------------------
# Keyword sets
# ---------------------------------------------------------------------------

_DEFIANCE_PATTERNS = [
    r"\b(refused?|refusal|no[,.]?\s|shook\s+her\s+head|wouldn'?t|didn'?t|won'?t)\b",
    r"\b(pushed\s+back|resisted?|deni(ed|es)|objected?|challenged?)\b",
    r"\b(smirked?|rolled\s+(her|his)\s+eyes?|sighed?\s+at)\b",
    r"\b(cut\s+him\s+off|interrupted?|didn'?t\s+answer|ignored?)\b",
]

_COMPLIANCE_PATTERNS = [
    r"\b(obeyed?|complied?|agreed?|nodded?|said\s+yes|да)\b",
    r"\b(did\s+as|followed?\s+(the\s+)?order|did\s+what)\b",
    r"\b(stepped\s+forward|sat\s+down|handed?\s+(it|over|him|her))\b",
]

_HUMILIATION_PATTERNS = [
    r"\b(humiliated?|degraded?|shamed?|stripped?\s+of|exposed?)\b",
    r"\b(laughed?\s+at|mocked?|dismissed?|ignored?)\b",
    r"\b(forced?\s+to\s+kneel|on\s+(her|his)\s+knees|prostrate)\b",
    r"\b(embarrassed?|made\s+(a\s+)?fool|public(ly)?\s+)\b",
]

_TRUST_POSITIVE_PATTERNS = [
    r"\b(trusted?|confided?|told\s+(him|her)\s+the\s+truth|honest(ly)?)\b",
    r"\b(thank(ed?|s)|grateful|appreciated?|smiled?\s+at)\b",
    r"\b(joke\s+shared|laughed?\s+together|softened?)\b",
]

_TRUST_NEGATIVE_PATTERNS = [
    r"\b(lied?|deceived?|withheld?|hid\s+(it|the|from)|betrayed?)\b",
    r"\b(didn'?t\s+believe|suspicious(ly)?|doubted?|not\s+trust)\b",
    r"\b(threat(ened?)?|warned?\s+(her|him)|tested?)\b",
]

_PHYSICAL_CONTACT_PATTERNS = [
    r"\b(touched?|grabbed?|gripped?|held?|caught?|took\s+(her|his)\s+(hand|arm|wrist))\b",
    r"\b(pushed?|shoved?|pulled?|pressed?\s+against|leaned?\s+toward)\b",
    r"\b(kissed?|embraced?|hugged?|stroked?|caressed?)\b",
    r"\b(proximity|inches\s+apart|close\s+enough|could\s+smell)\b",
]

_PROTOCOL_BENT_PATTERNS = [
    r"\b(broke\s+protocol|bent\s+(the\s+)?rules?|exception|off\s+the\s+record)\b",
    r"\b(wasn'?t\s+supposed\s+to|shouldn'?t\s+have|unauthorized)\b",
    r"\b(stayed?\s+(past|longer|beyond)|extra\s+time|didn'?t\s+leave)\b",
    r"\b(personal\s+disclosure|told\s+her\s+(about|his)|revealed)\b",
]

_JOKE_PATTERNS = [
    r"\b(laughed?|joked?|smirked?|amused?|wry|dry\s+humor|quipped?)\b",
    r"\b(funny|ironic(ally)?|sardonic|sarcastic)\b",
]

_VULNERABILITY_PHOENIX = [
    r"\b(she\s+(cried?|wept?|trembled?|shook|admitted?|confessed?))\b",
    r"\b(her\s+(voice\s+broke?|hands?\s+shook?|breath\s+caught?))\b",
    r"\b(vulnerable|exposed?|afraid|scared?|uncertain)\b",
]

_VULNERABILITY_HIM = [
    r"\b(he\s+(admitted?|confessed?|hesitated?|paused?|softened?))\b",
    r"\b(his\s+(voice\s+dropped?|jaw\s+tightened?|hand\s+stilled?))\b",
    r"\b(showed?\s+(weakness|doubt|uncertainty|hesitation))\b",
]

_SECRECY_WITHHELD = [
    r"\b(didn'?t\s+say|withheld?|held?\s+back|kept?\s+silent|stayed?\s+quiet)\b",
    r"\b(didn'?t\s+tell|didn'?t\s+answer|changed?\s+the\s+subject)\b",
]

_SECRECY_LIED = [
    r"\b(lied?|deceived?|false|fabricated?|invented?|made\s+up)\b",
]

_SECRECY_TRUTH = [
    r"\b(told\s+the\s+truth|honest(ly)?|admitted?|confessed?|confided?)\b",
]

_RISK_INCREASED = [
    r"\b(escalated?|more\s+dangerous?|risk(ier|ed?)|threatened?|exposed?)\b",
    r"\b(stakes\s+(raised?|higher|went\s+up)|closer\s+to\s+discovery)\b",
]

_RISK_DECREASED = [
    r"\b(defused?|safer|de-escalated?|risk\s+(reduced?|lessened?|dropped?))\b",
    r"\b(resolved?|contained?|managed?|controlled?)\b",
]

_BOUNDARY_PHYSICAL_PROXIMITY = [
    r"\b(too\s+close|inches?\s+apart|could\s+feel\s+his\s+breath|proximity)\b",
    r"\b(blocked?\s+(the\s+)?exit|cornered?|no\s+space)\b",
]

_BOUNDARY_PROTOCOL_BENT = [
    r"\b(stayed?\s+(past|beyond|longer\s+than)|extra\s+hour|extended?\s+session)\b",
    r"\b(off\s+(the\s+)?record|not\s+(official|standard|authorized))\b",
]

_BOUNDARY_JOKE_SHARED = [
    r"\b(laughed?\s+together|shared?\s+a\s+(joke|laugh|moment))\b",
    r"\b(first\s+time\s+(she|he)\s+laughed?)\b",
]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _match_any(text: str, patterns: list[str]) -> bool:
    text_lower = text.lower()
    return any(re.search(p, text_lower) for p in patterns)


def _count_matches(text: str, patterns: list[str]) -> int:
    text_lower = text.lower()
    return sum(1 for p in patterns if re.search(p, text_lower))


# ---------------------------------------------------------------------------
# Main extraction function
# ---------------------------------------------------------------------------

def extract_outcomes(
    scene_text: str,
    scene_label: str = "unknown",
) -> OutcomeSignals:
    """Extract structured OutcomeSignals from raw scene prose.

    Uses regex heuristics. Deterministic and fast. Upgrade to semantic
    extraction later by replacing this function; the interface is stable.

    Args:
        scene_text: The full scene prose to analyze.
        scene_label: Name/number of the scene for logging.

    Returns:
        OutcomeSignals with populated flags and scalars.
    """
    text = scene_text or ""

    # ── Refusal / Defiance ───────────────────────────────────────────────
    refusal = _match_any(text, _DEFIANCE_PATTERNS)

    # ── Compliance ───────────────────────────────────────────────────────
    compliance = _match_any(text, _COMPLIANCE_PATTERNS)

    # ── Humiliation ──────────────────────────────────────────────────────
    humiliation = _match_any(text, _HUMILIATION_PATTERNS)

    # ── Protocol bent (by him) ───────────────────────────────────────────
    protocol_bent = _match_any(text, _PROTOCOL_BENT_PATTERNS)

    # ── Physical contact / proximity ─────────────────────────────────────
    physical = _match_any(text, _PHYSICAL_CONTACT_PATTERNS)

    # ── Joke / humor shared ──────────────────────────────────────────────
    joke = _match_any(text, _JOKE_PATTERNS)

    # ── Trust event (net) ────────────────────────────────────────────────
    trust_pos = _count_matches(text, _TRUST_POSITIVE_PATTERNS)
    trust_neg = _count_matches(text, _TRUST_NEGATIVE_PATTERNS)
    trust_event = float(trust_pos - trust_neg) * 0.05
    trust_event = max(-0.3, min(0.3, trust_event))

    # ── Vulnerability ────────────────────────────────────────────────────
    phx_vuln = _match_any(text, _VULNERABILITY_PHOENIX)
    him_vuln = _match_any(text, _VULNERABILITY_HIM)
    if phx_vuln and him_vuln:
        vulnerability = "both"
    elif phx_vuln:
        vulnerability = "phoenix"
    elif him_vuln:
        vulnerability = "him"
    else:
        vulnerability = "none"

    # ── Secrecy event ────────────────────────────────────────────────────
    secrecy: Optional[str] = None
    if _match_any(text, _SECRECY_LIED):
        secrecy = "lied"
    elif _match_any(text, _SECRECY_TRUTH):
        secrecy = "truth_shared"
    elif _match_any(text, _SECRECY_WITHHELD):
        secrecy = "withheld_info"

    # ── Risk event ───────────────────────────────────────────────────────
    risk: Optional[str] = None
    if _match_any(text, _RISK_INCREASED):
        risk = "increased"
    elif _match_any(text, _RISK_DECREASED):
        risk = "decreased"

    # ── Boundary crossings ───────────────────────────────────────────────
    boundaries: list[str] = []
    if _match_any(text, _BOUNDARY_PHYSICAL_PROXIMITY) or physical:
        boundaries.append("physical_proximity")
    if _match_any(text, _BOUNDARY_PROTOCOL_BENT) or protocol_bent:
        boundaries.append("protocol_bent")
    if _match_any(text, _BOUNDARY_JOKE_SHARED) or joke:
        boundaries.append("joke_shared")

    # ── Power shift ──────────────────────────────────────────────────────
    # Positive = him gaining control, negative = phoenix gaining leverage
    power_shift = 0.0
    if compliance:
        power_shift += 0.10
    if refusal:
        power_shift -= 0.08
    if humiliation:
        power_shift += 0.12
    if protocol_bent:
        power_shift -= 0.05  # him bending rules = slight power cede
    power_shift = max(-0.5, min(0.5, power_shift))

    return OutcomeSignals(
        boundary_crossed=boundaries,
        power_shift=round(power_shift, 3),
        vulnerability_shown=vulnerability,
        refusal_or_defiance=refusal,
        compliance_event=compliance,
        humiliation_event=humiliation,
        protocol_bent_by_him=protocol_bent,
        trust_event=round(trust_event, 3),
        secrecy_event=secrecy,
        risk_event=risk,
        joke_or_humor=joke,
        physical_contact=physical,
    )
