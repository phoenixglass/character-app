"""Compile scene-level behavioral beats from active counterfactual intrusions."""

from __future__ import annotations

from .models import BehaviorConstraints, CounterfactualRecord, TrajectoryState


def _beat_for_cf(cf: CounterfactualRecord) -> tuple[list[str], list[str], list[str]]:
    required: list[str] = []
    forbidden: list[str] = []
    tone: list[str] = []

    if cf.residue_type == "paranoia":
        required.append(
            "Include one verification behavior before a consequential move (double-check, procedural question, or preemptive control step)."
        )
        tone.append("Interpret ambiguous signals as potentially threatening before relaxing.")
    elif cf.residue_type in ("regret", "longing", "shame"):
        required.append(
            "Include a micro-hesitation at a repeated choice, followed by a compensating deflection (humor, refusal, or silence)."
        )
        forbidden.append("Do not use explicit regret narration; show residue through behavior.")
    elif cf.residue_type == "relief":
        required.append("Show brief ease that fades unless reinforced by concrete confirmation.")
    else:
        required.append("Show an overcorrection behavior tied to a prior choice.")

    return required, forbidden, tone


def compile_counterfactual_beats(
    state: TrajectoryState,
    selected_cfs: list[CounterfactualRecord],
) -> BehaviorConstraints:
    """Translate selected intrusions into behavior constraints."""
    del state
    if not selected_cfs:
        return BehaviorConstraints()

    required: list[str] = []
    forbidden: list[str] = []
    tone: list[str] = []
    ids = []

    for cf in selected_cfs:
        r, f, t = _beat_for_cf(cf)
        required.extend(r)
        forbidden.extend(f)
        tone.extend(t)
        ids.append(cf.cf_id)

    return BehaviorConstraints(
        required_beats=required,
        forbidden_beats=forbidden,
        tone_modifiers=tone,
        raw_rationale=f"Counterfactual intrusions active: {', '.join(ids)}",
    )
