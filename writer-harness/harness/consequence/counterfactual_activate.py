"""Activation and pressure updates for stored counterfactuals."""

from __future__ import annotations

from .models import CounterfactualRecord, TrajectoryState


_DEF_DECAY = 0.03
_DEF_GROW = 0.05


def _cue_hit(cf: CounterfactualRecord, text: str) -> bool:
    lowered = text.lower()
    return any(cue.lower() in lowered for cue in cf.trigger_cues)


def update_counterfactual_pressure(
    state: TrajectoryState,
    scene_context: dict | None = None,
) -> TrajectoryState:
    """Update intensity/status and aggregate paranoia/regret indexes."""
    context = scene_context or {}
    cue_text = " ".join(
        str(context.get(k, ""))
        for k in ("room_id", "location_current", "text", "seed_text")
    )
    risk_up = bool(context.get("surveillance_rise") or context.get("stakes_up"))

    for cf in state.counterfactuals:
        if cf.status == "resolved":
            continue

        hit = _cue_hit(cf, cue_text)
        similar_choice = bool(context.get("similar_decision"))

        if hit or similar_choice:
            cf.status = "active"
            cf.residue_intensity = min(1.0, cf.residue_intensity + 0.12)
            if context.get("scene_id"):
                cf.last_activated_scene_id = str(context["scene_id"])
        else:
            drift = _DEF_GROW if cf.decay_or_growth == "grow" else -_DEF_DECAY
            cf.residue_intensity = max(0.0, min(1.0, cf.residue_intensity + drift))
            if cf.residue_intensity < 0.40:
                cf.status = "dormant"

        if risk_up and cf.residue_type == "paranoia":
            cf.residue_intensity = min(1.0, cf.residue_intensity + 0.08)

    # aggregate indexes
    phx_paranoia = [cf.residue_intensity for cf in state.counterfactuals if cf.owner == "phoenix" and cf.residue_type == "paranoia" and cf.status != "resolved"]
    him_paranoia = [cf.residue_intensity for cf in state.counterfactuals if cf.owner == "him" and cf.residue_type == "paranoia" and cf.status != "resolved"]
    phx_regret = [cf.residue_intensity for cf in state.counterfactuals if cf.owner == "phoenix" and cf.residue_type in ("regret", "longing", "shame") and cf.status != "resolved"]
    him_regret = [cf.residue_intensity for cf in state.counterfactuals if cf.owner == "him" and cf.residue_type in ("regret", "longing", "shame") and cf.status != "resolved"]

    state.paranoia_index_phoenix = max(phx_paranoia, default=0.0)
    state.paranoia_index_him = max(him_paranoia, default=0.0)
    state.regret_index_phoenix = max(phx_regret, default=0.0)
    state.regret_index_him = max(him_regret, default=0.0)

    return state


def select_counterfactual_intrusions(
    state: TrajectoryState,
    scene_context: dict | None,
    policy=None,
) -> list[CounterfactualRecord]:
    """Pick hot counterfactual intrusions for scene constraints."""
    del scene_context
    active = [
        cf for cf in state.counterfactuals
        if cf.status == "active" and cf.residue_intensity >= state.cfe_policy.min_intensity_to_intrude
    ]
    active.sort(key=lambda c: c.residue_intensity, reverse=True)
    max_n = (policy.max_active_intrusions_per_scene if policy else state.cfe_policy.max_active_intrusions_per_scene)
    return active[:max_n]
