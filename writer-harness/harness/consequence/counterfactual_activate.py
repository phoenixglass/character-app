"""counterfactual_activate — activate intrusive counterfactual perception bias."""

from __future__ import annotations

from typing import Iterable, Optional

from pydantic import BaseModel

from .models import (
    ActivePerceptionBias,
    CounterfactualRecord,
    PerceptionBias,
    RequiredMisread,
    SceneContract,
    TrajectoryState,
)


class CFEPolicy(BaseModel):
    """Policy knobs for selecting intrusive counterfactuals."""

    min_intensity_to_intrude: float = 0.45
    min_intensity_to_require_misread: float = 0.65


_ALLOWED_CUES = [
    "tone",
    "pause",
    "glance",
    "procedural detail",
    "object placement",
]


_CONSTRAINTS: dict[PerceptionBias, str] = {
    "threat_overread": (
        "Owner must interpret an ambiguous neutral cue as a threat and respond "
        "with a small defensive adjustment (shorter answers, sharper humor, "
        "physical distance, compliance spike)."
    ),
    "threat_underread": (
        "Owner must miss or downplay a warning cue and proceed as if conditions "
        "are safer than they are (small risk-taking, disclosure, or casualness)."
    ),
    "attachment_minimize": (
        "Owner must interpret closeness as less meaningful than it is (deflect, "
        "intellectualize, or treat it as transactional), causing a small "
        "interpersonal friction."
    ),
    "control_overcompensate": (
        "Owner must respond to ambiguity by tightening control (issuing a rule, "
        "reasserting protocol, controlling space), creating small immediate friction."
    ),
}


def _derive_bias(cf: CounterfactualRecord) -> Optional[PerceptionBias]:
    """Derive bias from stored value first, else residue+decision mapping."""
    if cf.perception_bias:
        return cf.perception_bias

    residue = (cf.residue_type or "").strip().lower()
    decision = (cf.decision_type or "").strip().lower()

    if residue == "paranoia":
        if "control" in decision or "rule" in decision or "tighten" in decision:
            return "control_overcompensate"
        return "threat_overread"
    if residue == "regret":
        return "attachment_minimize"
    if residue == "relief":
        return "threat_underread"
    if residue == "shame":
        if any(k in decision for k in ("distance", "minimize", "detach")):
            return "attachment_minimize"
        return "control_overcompensate"
    return None


def _select_intrusion(
    owner: str,
    counterfactuals: Iterable[CounterfactualRecord],
    policy: CFEPolicy,
) -> ActivePerceptionBias:
    """Select strongest intrusive counterfactual for one owner."""
    candidates = [
        cf for cf in counterfactuals
        if cf.owner == owner and cf.residue_intensity >= policy.min_intensity_to_intrude
    ]
    if not candidates:
        return ActivePerceptionBias()

    top = max(candidates, key=lambda c: c.residue_intensity)
    bias = _derive_bias(top)
    if not bias:
        return ActivePerceptionBias()

    return ActivePerceptionBias(
        bias=bias,
        intensity=top.residue_intensity,
        source_cf_id=top.cf_id,
    )


def build_required_misread(state: TrajectoryState, policy: CFEPolicy) -> Optional[RequiredMisread]:
    """Require exactly one misread in next scene when active intensity is strong."""
    phoenix = state.perception_bias_active.phoenix
    him = state.perception_bias_active.him

    candidates = []
    if phoenix.bias and phoenix.intensity >= policy.min_intensity_to_require_misread:
        candidates.append(("phoenix", phoenix))
    if him.bias and him.intensity >= policy.min_intensity_to_require_misread:
        candidates.append(("him", him))

    if not candidates:
        return None

    owner, slot = max(candidates, key=lambda item: item[1].intensity)
    return RequiredMisread(
        owner=owner,
        bias=slot.bias,
        intensity=slot.intensity,
        constraint=_CONSTRAINTS[slot.bias],
        allowed_cues=list(_ALLOWED_CUES),
        forbid_plot_breaking=True,
    )


def activate_counterfactual_intrusions(
    trajectory_state: TrajectoryState,
    policy: CFEPolicy | None = None,
) -> tuple[TrajectoryState, SceneContract]:
    """Update active perception bias slots + derive next scene required misread."""
    policy = policy or CFEPolicy()
    state = trajectory_state

    state.perception_bias_active.phoenix = _select_intrusion(
        "phoenix", state.counterfactuals, policy
    )
    state.perception_bias_active.him = _select_intrusion(
        "him", state.counterfactuals, policy
    )

    state.required_misread_next_scene = build_required_misread(state, policy)
    return state, SceneContract(required_misread=state.required_misread_next_scene)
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
