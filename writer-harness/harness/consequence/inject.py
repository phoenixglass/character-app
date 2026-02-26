"""consequence_inject — compile BehaviorConstraints from TrajectoryState.

These constraints are injected into the prompt as REQUIRED beats for the
next scene. They are what makes the engine actually change future behavior.
"""

from __future__ import annotations

from .models import TrajectoryState, BehaviorConstraints
from .phase_rules import get_phase_rules
from .tension_inject import inject_into_scene_contract
from .counterfactual_activate import update_counterfactual_pressure, select_counterfactual_intrusions
from .counterfactual_inject import compile_counterfactual_beats


# ---------------------------------------------------------------------------
# Thresholds for triggering constraints
# ---------------------------------------------------------------------------

# Phoenix
_PHX_DEFIANCE_HIGH = 0.4       # defiance_vs_compliance > this
_PHX_DEFIANCE_LOW = -0.4       # < this → strong compliance pattern
_PHX_FATIGUE_HIGH = 0.55
_PHX_HUMILIATION_HIGH = 0.45
_PHX_CURIOSITY_HIGH = 0.55
_PHX_ATTRACTION_HIGH = 0.50
_PHX_TRUST_HIGH = 0.35
_PHX_TRUST_LOW = -0.35
_PHX_LEVERAGE_HIGH = 0.65

# Him
_HIM_CAUTION_HIGH = 0.60
_HIM_ATTACHMENT_HIGH = 0.45
_HIM_CURIOSITY_HIGH = 0.45     # curiosity_vs_suspicion > this (positive)
_HIM_SUSPICION_HIGH = -0.30    # curiosity_vs_suspicion < this (suspicious)
_HIM_PROTOCOL_BREAK_HIGH = 0.55
_HIM_CONTROL_LOW = 0.35


def compile_behavior_constraints(
    trajectory_state: TrajectoryState,
    scene_context: dict | None = None,
) -> BehaviorConstraints:
    """Derive required and forbidden behavioral beats from TrajectoryState.

    The returned BehaviorConstraints are injected into the next scene's
    prompt as binding instructions the LLM must satisfy.

    Returns an empty BehaviorConstraints if the engine is neutral.
    """
    phx = trajectory_state.phoenix
    him = trajectory_state.him
    boundaries = set(trajectory_state.boundaries_crossed)
    threads = trajectory_state.unresolved_threads

    required: list[str] = []
    forbidden: list[str] = []
    tone: list[str] = []
    rationale_parts: list[str] = []

    # ── Phase rules (point-of-no-return constraints) ─────────────────────
    phase_name = trajectory_state.phase.current_phase
    phase_rules = get_phase_rules(phase_name)
    if phase_rules.required_beats:
        required.extend([f"[Phase:{phase_name}] {beat}" for beat in phase_rules.required_beats])
    if phase_rules.prohibited_moves:
        forbidden.extend([f"[Phase:{phase_name}] {move}" for move in phase_rules.prohibited_moves])
    if phase_rules.tone_constraints:
        tone.extend([f"[Phase:{phase_name}] {c}" for c in phase_rules.tone_constraints])
    if phase_rules.environment_constraints:
        required.extend([f"[Phase:{phase_name}] {c}" for c in phase_rules.environment_constraints])
    if phase_rules.relationship_constraints:
        required.extend([f"[Phase:{phase_name}] {c}" for c in phase_rules.relationship_constraints])
    if any([
        phase_rules.required_beats,
        phase_rules.prohibited_moves,
        phase_rules.tone_constraints,
        phase_rules.environment_constraints,
        phase_rules.relationship_constraints,
    ]):
        rationale_parts.append(f"current_phase={phase_name}")
    # Counterfactual activation runs before deriving base constraints.
    update_counterfactual_pressure(trajectory_state, scene_context or {})

    # ── Phoenix: defiance high ───────────────────────────────────────────
    if phx.defiance_vs_compliance > _PHX_DEFIANCE_HIGH:
        required.append(
            "Phoenix must perform at least one defiant micro-act: "
            "a withheld answer, a delayed response, a small noncompliance, "
            "or a deflection — shown through behavior, not stated."
        )
        rationale_parts.append(
            f"phoenix.defiance_vs_compliance={phx.defiance_vs_compliance:.2f} (high)"
        )

    # ── Phoenix: compliance pattern ──────────────────────────────────────
    if phx.defiance_vs_compliance < _PHX_DEFIANCE_LOW:
        required.append(
            "Phoenix's compliance pattern must be visible: she executes "
            "instructions without visible friction, but her interiority may "
            "register the cost in a single POV sentence."
        )
        rationale_parts.append(
            f"phoenix.defiance_vs_compliance={phx.defiance_vs_compliance:.2f} (low: compliance pattern)"
        )

    # ── Phoenix: fatigue high ────────────────────────────────────────────
    if phx.fatigue > _PHX_FATIGUE_HIGH:
        required.append(
            "Phoenix shows fatigue through slowed physical responses, "
            "shorter dialogue contributions, or sensory irritation "
            "(light too bright, sounds too loud). Show; do not state 'she was tired.'"
        )
        tone.append("Phoenix's pace is slower; her tolerance lower.")
        rationale_parts.append(f"phoenix.fatigue={phx.fatigue:.2f} (high)")

    # ── Phoenix: humiliation residue ─────────────────────────────────────
    if phx.humiliation_residue > _PHX_HUMILIATION_HIGH:
        # She either avoids him or deploys sharp humor as defense
        required.append(
            "Phoenix's humiliation residue must manifest as EITHER "
            "(a) deliberate avoidance behavior — she angles her body away, "
            "keeps physical distance, or redirects eye contact; "
            "OR (b) sharp/cutting humor deployed as a defensive weapon. "
            "Choose one and execute it through concrete behavior."
        )
        rationale_parts.append(
            f"phoenix.humiliation_residue={phx.humiliation_residue:.2f} (high)"
        )

    # ── Phoenix: curiosity escalation ────────────────────────────────────
    if phx.curiosity_escalation > _PHX_CURIOSITY_HIGH:
        required.append(
            "Phoenix's curiosity about him must surface: a question she "
            "couldn't stop herself from asking, or a moment where she "
            "watches him too carefully, or a thought she notices and "
            "immediately dismisses. Keep it brief — one beat."
        )
        rationale_parts.append(
            f"phoenix.curiosity_escalation={phx.curiosity_escalation:.2f} (high)"
        )

    # ── Phoenix: attraction confusion ────────────────────────────────────
    if phx.attraction_confusion > _PHX_ATTRACTION_HIGH:
        required.append(
            "Phoenix's attraction/confusion must appear as a physical "
            "registration she notices and tries not to: she is aware of his "
            "position relative to hers, or catches herself looking. "
            "This must be rendered without authorial comment — POV only."
        )
        forbidden.append(
            "Do not let Phoenix act on attraction openly or acknowledge it "
            "in dialogue. Subtext only."
        )
        rationale_parts.append(
            f"phoenix.attraction_confusion={phx.attraction_confusion:.2f} (high)"
        )

    # ── Phoenix: trust high (positive) ──────────────────────────────────
    if phx.trust_delta > _PHX_TRUST_HIGH:
        required.append(
            "Phoenix's accumulated trust must register: she grants him "
            "a small disclosure, a direct answer where she'd normally "
            "deflect, or a moment of letting him see something real."
        )
        rationale_parts.append(f"phoenix.trust_delta={phx.trust_delta:.2f} (positive)")

    # ── Phoenix: trust negative ──────────────────────────────────────────
    if phx.trust_delta < _PHX_TRUST_LOW:
        required.append(
            "Phoenix's distrust must show: she withholds something, "
            "gives a non-answer, or double-checks information before "
            "accepting it. Make the suspicion concrete."
        )
        rationale_parts.append(
            f"phoenix.trust_delta={phx.trust_delta:.2f} (negative: distrust)"
        )

    # ── Phoenix: high leverage ───────────────────────────────────────────
    if phx.perceived_leverage > _PHX_LEVERAGE_HIGH:
        required.append(
            "Phoenix acts as though she holds leverage — she initiates "
            "rather than waiting, or sets a condition, or declines an offer. "
            "Her confidence should be legible in her body language."
        )
        rationale_parts.append(
            f"phoenix.perceived_leverage={phx.perceived_leverage:.2f} (high)"
        )

    # ── Him: high operational caution ────────────────────────────────────
    if him.operational_caution > _HIM_CAUTION_HIGH:
        required.append(
            "He must enforce at least one protocol behavior: he keeps "
            "physical distance, avoids a personal disclosure he'd normally "
            "make, or cuts the session shorter than comfortable. "
            "No explanation — show through action."
        )
        forbidden.append(
            "He must not make personal disclosures or break additional "
            "protocol rules this scene."
        )
        rationale_parts.append(
            f"him.operational_caution={him.operational_caution:.2f} (high)"
        )

    # ── Him: attachment risk high ─────────────────────────────────────────
    if him.attachment_risk > _HIM_ATTACHMENT_HIGH:
        required.append(
            "His attachment risk must register as a behavioral tell: "
            "he notices her absence from a space when she leaves it, or "
            "holds a beat too long before responding, or checks a detail "
            "he doesn't need to check. One small tell — no more."
        )
        rationale_parts.append(
            f"him.attachment_risk={him.attachment_risk:.2f} (high)"
        )

    # ── Him: suspicious ──────────────────────────────────────────────────
    if him.curiosity_vs_suspicion < _HIM_SUSPICION_HIGH:
        required.append(
            "His suspicion must be active: he probes with a question that "
            "has no innocent answer, references a surveillance detail "
            "(something he knows that she didn't tell him), or creates "
            "a small test for her response. Keep it cold and procedural."
        )
        tone.append("His tone is procedural and watchful — less warmth.")
        rationale_parts.append(
            f"him.curiosity_vs_suspicion={him.curiosity_vs_suspicion:.2f} (suspicious)"
        )

    # ── Him: curious ─────────────────────────────────────────────────────
    if him.curiosity_vs_suspicion > _HIM_CURIOSITY_HIGH:
        required.append(
            "His curiosity must manifest: he asks something that goes "
            "slightly beyond operational necessity, or stays a beat longer "
            "than required, or directs attention at her rather than at the task."
        )
        rationale_parts.append(
            f"him.curiosity_vs_suspicion={him.curiosity_vs_suspicion:.2f} (curious)"
        )

    # ── Him: low control confidence ──────────────────────────────────────
    if him.control_confidence < _HIM_CONTROL_LOW:
        required.append(
            "His reduced control confidence must show: he double-checks "
            "something, confirms an instruction he'd normally assume was "
            "followed, or takes a moment before answering. "
            "Physical register only — no interior monologue."
        )
        rationale_parts.append(
            f"him.control_confidence={him.control_confidence:.2f} (low)"
        )

    # ── Him: willing to break protocol ───────────────────────────────────
    if him.willingness_break_protocol > _HIM_PROTOCOL_BREAK_HIGH:
        required.append(
            "His accumulated willingness to bend rules must create "
            "at least one moment of visible internal conflict — he moves "
            "toward bending a rule and then catches himself, or goes ahead "
            "and does it without comment. Do not explain the conflict."
        )
        rationale_parts.append(
            f"him.willingness_break_protocol={him.willingness_break_protocol:.2f} (high)"
        )

    # ── Boundary residue ─────────────────────────────────────────────────
    if "physical_proximity" in boundaries and phx.attraction_confusion > 0.3:
        required.append(
            "The prior physical proximity must leave a residue: "
            "one of them manages distance more deliberately than before — "
            "a chair pulled back, a step taken to increase space. "
            "Behavioral, not verbal."
        )

    # ── Required misread (from active perception bias) ───────────────────
    if trajectory_state.required_misread_next_scene is not None:
        rm = trajectory_state.required_misread_next_scene
        required.append(
            "Exactly one small, in-the-moment misread is mandatory in this scene: "
            f"owner={rm.owner}, bias={rm.bias}, intensity={rm.intensity:.2f}. "
            f"Constraint: {rm.constraint} "
            f"Allowed cues: {', '.join(rm.allowed_cues)}. "
            "Do not add plot-breaking events."
        )
        rationale_parts.append(
            f"required_misread_next_scene={rm.owner}:{rm.bias}@{rm.intensity:.2f}"
        )

    # ── Unresolved threads ───────────────────────────────────────────────
    if threads:
        thread_list = "; ".join(f'"{t}"' for t in threads[:3])
        required.append(
            f"At least one unresolved thread must be touched (not resolved): {thread_list}. "
            "It may surface as a reference, an avoidance, or a question that doesn't get answered."
        )

    rationale = (
        "Trajectory constraints derived from: " + ", ".join(rationale_parts)
        if rationale_parts else ""
    )

    base = BehaviorConstraints(
        required_beats=required,
        forbidden_beats=forbidden,
        tone_modifiers=tone,
        raw_rationale=rationale,
    )

    # PTE-selected scenario is binding for the next scene when present.
    return inject_into_scene_contract(base, trajectory_state.pte_pending)
    selected = select_counterfactual_intrusions(
        trajectory_state,
        scene_context or {},
        trajectory_state.cfe_policy,
    )
    if not selected:
        return base

    cf_constraints = compile_counterfactual_beats(trajectory_state, selected)
    return BehaviorConstraints(
        required_beats=base.required_beats + cf_constraints.required_beats,
        forbidden_beats=base.forbidden_beats + cf_constraints.forbidden_beats,
        tone_modifiers=base.tone_modifiers + cf_constraints.tone_modifiers,
        raw_rationale="; ".join(part for part in [base.raw_rationale, cf_constraints.raw_rationale] if part),
    )
