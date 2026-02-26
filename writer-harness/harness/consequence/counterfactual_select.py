"""Select meaningful fork decisions for counterfactual generation."""

from __future__ import annotations

from .models import DecisionRecord


def select_fork_decisions(decision_ledger_recent: list[DecisionRecord]) -> list[DecisionRecord]:
    """Return decisions that qualify as forks (high-cost or boundary/debt shifts)."""
    selected: list[DecisionRecord] = []
    for decision in decision_ledger_recent:
        if (
            decision.cost_item_magnitude >= 0.10
            or decision.delayed_cost
            or decision.crossed_boundary
            or abs(decision.leverage_balance_swing) >= 0.10
            or decision.debt_created
        ):
            selected.append(decision)
    return selected
