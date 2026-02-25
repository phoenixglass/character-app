"""irreversibility_check — gate that ensures each scene changes the future.

A scene is accepted only if it produces at least one irreversible change:
  - A boundary crossed
  - A debt created
  - A state delta ≥ threshold on at least one key variable
  - A new unresolved thread seeded

If none of these occurred, the gate fails and the caller should regenerate
with the instruction "This scene must change the future."
"""

from __future__ import annotations

from typing import Optional
from dataclasses import dataclass, field

from .models import TrajectoryState, OutcomeSignals


# Minimum absolute delta on a key variable to count as irreversible
_DELTA_THRESHOLD = 0.05

# Key variables compared between before/after states
_KEY_VARIABLES = [
    ("phoenix", "trust_delta"),
    ("phoenix", "defiance_vs_compliance"),
    ("phoenix", "fatigue"),
    ("phoenix", "humiliation_residue"),
    ("phoenix", "attraction_confusion"),
    ("phoenix", "curiosity_escalation"),
    ("phoenix", "perceived_leverage"),
    ("him", "control_confidence"),
    ("him", "attachment_risk"),
    ("him", "operational_caution"),
    ("him", "curiosity_vs_suspicion"),
    ("him", "willingness_break_protocol"),
]


@dataclass
class IrreversibilityReport:
    """Full report from the irreversibility gate."""
    accepted: bool
    reason: str
    triggered_by: list[str] = field(default_factory=list)
    failed_because: str = ""


def detect_irreversible_change(
    scene_text: str,
    state_before: TrajectoryState,
    state_after: TrajectoryState,
    outcome_signals: Optional[OutcomeSignals] = None,
) -> IrreversibilityReport:
    """Check whether a scene produced at least one irreversible change.

    Returns an IrreversibilityReport with:
      - accepted: True if the scene passes the gate
      - triggered_by: which conditions passed
      - failed_because: reason for rejection (if any)
    """
    triggers: list[str] = []

    # ── 1. Boundary crossed ───────────────────────────────────────────────
    new_boundaries = (
        set(state_after.boundaries_crossed) - set(state_before.boundaries_crossed)
    )
    if new_boundaries:
        triggers.append(f"new boundary(ies) crossed: {', '.join(sorted(new_boundaries))}")

    # ── 2. Debt created ───────────────────────────────────────────────────
    prev_debt_count = len(state_before.debts)
    new_debt_count = len(state_after.debts)
    if new_debt_count > prev_debt_count:
        n_new = new_debt_count - prev_debt_count
        triggers.append(f"{n_new} new debt(s) created")

    # ── 3. State delta above threshold ───────────────────────────────────
    for char, attr in _KEY_VARIABLES:
        before_val = float(getattr(getattr(state_before, char), attr))
        after_val = float(getattr(getattr(state_after, char), attr))
        delta = abs(after_val - before_val)
        if delta >= _DELTA_THRESHOLD:
            triggers.append(
                f"{char}.{attr} changed by {delta:+.3f} "
                f"({before_val:.3f} → {after_val:.3f})"
            )

    # ── 4. New unresolved thread ──────────────────────────────────────────
    prev_threads = set(state_before.unresolved_threads)
    new_threads = set(state_after.unresolved_threads) - prev_threads
    if new_threads:
        triggers.append(f"new unresolved thread(s): {', '.join(sorted(new_threads))}")

    # ── 5. Outcome signals quick-check (boundary or significant event) ────
    if outcome_signals:
        if outcome_signals.boundary_crossed:
            triggers.append(
                f"outcome signals: boundaries {outcome_signals.boundary_crossed}"
            )
        if (
            outcome_signals.humiliation_event
            or outcome_signals.refusal_or_defiance
            or abs(outcome_signals.power_shift) >= _DELTA_THRESHOLD
        ):
            triggers.append("outcome signals: significant event (humiliation/defiance/power shift)")

    if triggers:
        return IrreversibilityReport(
            accepted=True,
            reason="Scene accepted: produced irreversible change(s).",
            triggered_by=triggers,
        )
    else:
        return IrreversibilityReport(
            accepted=False,
            reason="Scene rejected: no irreversible change detected.",
            triggered_by=[],
            failed_because=(
                "No boundary was crossed, no debt was created, no key variable "
                f"moved by ≥{_DELTA_THRESHOLD}, and no new thread was seeded. "
                "Regenerate with instruction: 'This scene must change the future.'"
            ),
        )
