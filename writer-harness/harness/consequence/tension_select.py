"""Select primary PTE friction scenario(s) to enforce."""

from __future__ import annotations

from typing import List

from .models import FrictionScenario, PTEPolicy


def select_primary_scenario(
    scored: List[FrictionScenario],
    policy: PTEPolicy | None = None,
) -> FrictionScenario | None:
    policy = policy or PTEPolicy()
    if not scored:
        return None

    top = scored[0]
    if top.urgency < policy.min_urgency_to_enforce:
        return None
    return top
