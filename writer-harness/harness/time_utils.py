"""Helpers for advancing story-time between scenes."""

import re

TOD_OPTIONS = [
    "early morning", "morning", "late morning", "midday",
    "early afternoon", "afternoon", "late afternoon",
    "evening", "late evening", "night", "late night", "pre-dawn",
]


def advance_tod(current: str, steps: int = 1) -> str:
    """Move time-of-day forward by *steps* slots, wrapping around."""
    if current not in TOD_OPTIONS:
        return TOD_OPTIONS[0]
    idx = TOD_OPTIONS.index(current)
    return TOD_OPTIONS[(idx + steps) % len(TOD_OPTIONS)]


def increment_day(day_str: str) -> str:
    """Bump 'Day N' to 'Day N+1'.  Pass through anything else unchanged."""
    m = re.match(r"(?i)day\s+(\d+)", day_str.strip())
    if m:
        return f"Day {int(m.group(1)) + 1}"
    return day_str
