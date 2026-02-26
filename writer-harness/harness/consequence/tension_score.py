"""Score PTE friction scenarios from trajectory state."""

from __future__ import annotations

import random
from typing import List

from .models import FrictionScenario, PTEPolicy, TrajectoryState
from .tension_catalog import build_catalog, scenario_from_template


def _seed_from_state(state: TrajectoryState) -> int:
    base = f"{state.storyline_id}:{len(state.last_scene_outcomes)}"
    return sum(ord(c) for c in base) % (2**32)


def score_scenarios(
    state: TrajectoryState,
    policy: PTEPolicy | None = None,
    history: list | None = None,
) -> List[FrictionScenario]:
    policy = policy or PTEPolicy()
    history = history if history is not None else state.pte_history

    rng = random.Random(_seed_from_state(state))
    recents = [h.scenario_type for h in history[-policy.repetition_window:]]

    scored: list[FrictionScenario] = []
    for template in build_catalog():
        scenario = scenario_from_template(template, state, policy)

        if scenario.type in recents:
            scenario.urgency = max(0.0, scenario.urgency - 0.18)
            scenario.trigger_conditions.append("repetition penalty applied")

        jitter = (rng.random() - 0.5) * policy.randomness
        scenario.urgency = max(0.0, min(1.0, scenario.urgency + jitter))
        scored.append(scenario)

    scored.sort(key=lambda s: (s.urgency, s.confidence), reverse=True)
    return scored
