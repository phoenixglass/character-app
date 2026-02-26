"""Data models for the Consequence (Trajectory) Engine."""

from __future__ import annotations

from typing import List, Optional, Dict, Any, Literal
from typing import List, Optional, Literal
from pydantic import BaseModel, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Character psychological state
# ---------------------------------------------------------------------------

class PhoenixState(BaseModel):
    """Phoenix's operational psychological variables."""

    trust_delta: float = 0.0           # [-1..+1] net trust shift toward him
    perceived_leverage: float = 0.5    # [0..1] how much control she thinks she has
    risk_tolerance: float = 0.5        # [0..1]
    defiance_vs_compliance: float = 0.0  # [-1=compliance .. +1=defiance]
    attraction_confusion: float = 0.0  # [0..1]
    fatigue: float = 0.0               # [0..1]
    humiliation_residue: float = 0.0   # [0..1]
    curiosity_escalation: float = 0.0  # [0..1]

    @field_validator(
        "trust_delta", "defiance_vs_compliance", mode="before"
    )
    @classmethod
    def clamp_signed(cls, v: float) -> float:
        return max(-1.0, min(1.0, float(v)))

    @field_validator(
        "perceived_leverage", "risk_tolerance", "attraction_confusion",
        "fatigue", "humiliation_residue", "curiosity_escalation",
        mode="before",
    )
    @classmethod
    def clamp_unit(cls, v: float) -> float:
        return max(0.0, min(1.0, float(v)))


class HimState(BaseModel):
    """His operational psychological variables."""

    control_confidence: float = 0.7    # [0..1]
    unpredictability_tolerance: float = 0.5  # [0..1]
    attachment_risk: float = 0.0       # [0..1]
    operational_caution: float = 0.3   # [0..1]
    curiosity_vs_suspicion: float = 0.2  # [-1=suspicion .. +1=curiosity]
    willingness_break_protocol: float = 0.0  # [0..1]

    @field_validator("curiosity_vs_suspicion", mode="before")
    @classmethod
    def clamp_signed(cls, v: float) -> float:
        return max(-1.0, min(1.0, float(v)))

    @field_validator(
        "control_confidence", "unpredictability_tolerance", "attachment_risk",
        "operational_caution", "willingness_break_protocol",
        mode="before",
    )
    @classmethod
    def clamp_unit(cls, v: float) -> float:
        return max(0.0, min(1.0, float(v)))


# ---------------------------------------------------------------------------
# Outcome tracking
# ---------------------------------------------------------------------------

class OutcomeSummary(BaseModel):
    """Compact record of what a single scene produced."""

    scene_label: str
    boundary_crossed: List[str] = Field(default_factory=list)
    power_shift: float = 0.0           # positive = him gaining, negative = phoenix gaining
    vulnerability_shown: str = "none"  # "phoenix" | "him" | "both" | "none"
    refusal_or_defiance: bool = False
    compliance_event: bool = False
    humiliation_event: bool = False
    trust_delta: float = 0.0
    secrecy_event: Optional[str] = None  # "withheld_info" | "lied" | "truth_shared"
    risk_event: Optional[str] = None     # "increased" | "decreased"
    unresolved_thread: Optional[str] = None
    debt_created: Optional[str] = None


class DebtRecord(BaseModel):
    """A leverage or political-capital debt between characters."""

    creditor: str           # who holds the debt
    debtor: str             # who owes
    description: str        # what was done
    scene_label: str        # where it occurred
    settled: bool = False


# ---------------------------------------------------------------------------
# Signal extraction output
# ---------------------------------------------------------------------------

class OutcomeSignals(BaseModel):
    """Structured output of extract_outcomes(); drives apply_consequences()."""

    boundary_crossed: List[str] = Field(default_factory=list)
    power_shift: float = 0.0
    vulnerability_shown: str = "none"
    refusal_or_defiance: bool = False
    compliance_event: bool = False
    humiliation_event: bool = False
    protocol_bent_by_him: bool = False
    trust_event: float = 0.0           # positive = trust gained, negative = lost
    secrecy_event: Optional[str] = None
    risk_event: Optional[str] = None
    joke_or_humor: bool = False
    physical_contact: bool = False
    unresolved_thread: Optional[str] = None
    debt_description: Optional[str] = None


# ---------------------------------------------------------------------------
# Change log
# ---------------------------------------------------------------------------

class ChangeLogEntry(BaseModel):
    """Records a single state variable update for debugging / display."""

    variable: str
    old_value: float
    new_value: float
    reason: str


# ---------------------------------------------------------------------------
# Behavior constraints injected into next-scene prompt
# ---------------------------------------------------------------------------

class BehaviorConstraints(BaseModel):
    """Required behavioral beats for the next scene, derived from TrajectoryState."""

    required_beats: List[str] = Field(default_factory=list)
    forbidden_beats: List[str] = Field(default_factory=list)
    tone_modifiers: List[str] = Field(default_factory=list)
    manifestation_hints: List[str] = Field(default_factory=list)
    raw_rationale: str = ""

    def is_empty(self) -> bool:
        return (
            not self.required_beats
            and not self.forbidden_beats
            and not self.tone_modifiers
            and not self.manifestation_hints
        )


class PhaseEvent(BaseModel):
    """A transition between macro trajectory phases."""

    scene_id: str
    from_phase: str
    to_phase: str
    phase_shift_type: str
    timestamp: str
    notes: str = ""


class PhaseState(BaseModel):
    """Current high-level narrative phase."""

    current_phase: str = "containment"


class MilestoneRecord(BaseModel):
    """Tracks if an irreversible first has already occurred."""

    occurred: bool = False
    scene_id: Optional[str] = None


class MilestonesRegistry(BaseModel):
    """Registry of first-time events used for phase-shift detection."""

    first_intimacy: MilestoneRecord = Field(default_factory=MilestoneRecord)
    first_betrayal: MilestoneRecord = Field(default_factory=MilestoneRecord)
    first_protocol_breach: MilestoneRecord = Field(default_factory=MilestoneRecord)
    first_truth_exchange: MilestoneRecord = Field(default_factory=MilestoneRecord)
    first_overt_threat: MilestoneRecord = Field(default_factory=MilestoneRecord)
    first_bargain: MilestoneRecord = Field(default_factory=MilestoneRecord)
class CostBalances(BaseModel):
    security_posture: float = 0.5
    protocol_strictness: float = 0.5
    intimacy_risk: float = 0.0
    leverage_balance: float = 0.0
    political_capital_spent: float = 0.0
    # GCS-fed fields (set via apply_gcs_to_trajectory; only ever raised, never lowered)
    surveillance_intensity: float = 0.0
    media_cycle_pressure: float = 0.0
    institutional_gravity: float = 0.0
    resource_scarcity: float = 0.0


class UnsaidItem(BaseModel):
    item: str
    pressure: float = 0.0
    triggers: List[str] = Field(default_factory=list)


class MetaPhase(BaseModel):
    regime: str = "baseline"
    overrides: List[str] = Field(default_factory=list)


class DecisionRecord(BaseModel):
    decision: str
    delayed_cost: Optional[str] = None
    scene_label: str = "unknown"


class FrictionScenario(BaseModel):
    scenario_id: str
    type: str
    actors: List[str] = Field(default_factory=list)
    tension_pair: List[str] = Field(default_factory=list)
    predicted_manifestations: List[str] = Field(default_factory=list)
    trigger_conditions: List[str] = Field(default_factory=list)
    urgency: float = 0.0
    risk: float = 0.0
    confidence: float = 0.0
    expires_in_scenes: int = 2
    required_beats: List[str] = Field(default_factory=list)
    prohibited_moves: List[str] = Field(default_factory=list)
    notes: str = ""


class PTEPolicy(BaseModel):
    max_required_beats: int = 2
    scenario_pick_count: int = 1
    repetition_window: int = 5
    allow_third_party_intrusion: bool = True
    min_urgency_to_enforce: float = 0.55
    randomness: float = 0.15


class PTEHistoryEntry(BaseModel):
    scene_id: str
    scenario_type: str
    chosen_manifestation: Optional[str] = None
    timestamp: Optional[str] = None


# ---------------------------------------------------------------------------
# Counterfactual intrusion + perception bias
# ---------------------------------------------------------------------------

PerceptionBias = Literal[
    "threat_overread",
    "threat_underread",
    "attachment_minimize",
    "control_overcompensate",
]


class CounterfactualRecord(BaseModel):
    """A latent alternative-path memory that can intrude on current scenes."""

    cf_id: str
    owner: Literal["phoenix", "him"]
    residue_type: Optional[str] = None
    decision_type: Optional[str] = None
    residue_intensity: float = 0.0
    perception_bias: Optional[PerceptionBias] = None
    misread_templates: List[str] = Field(default_factory=list)

    @field_validator("residue_intensity", mode="before")
    @classmethod
    def clamp_residue_intensity(cls, v: float) -> float:
        return max(0.0, min(1.0, float(v)))

    @field_validator("misread_templates")
    @classmethod
    def limit_misread_templates(cls, v: List[str]) -> List[str]:
        return list(v or [])[:3]


class ActivePerceptionBias(BaseModel):
    """Currently active bias for a character, sourced from one intrusion."""

    bias: Optional[PerceptionBias] = None
    intensity: float = 0.0
    source_cf_id: Optional[str] = None

    @field_validator("intensity", mode="before")
    @classmethod
    def clamp_intensity(cls, v: float) -> float:
        return max(0.0, min(1.0, float(v)))


class PerceptionBiasActiveState(BaseModel):
    """Active perception-bias slots for both main characters."""

    phoenix: ActivePerceptionBias = Field(default_factory=ActivePerceptionBias)
    him: ActivePerceptionBias = Field(default_factory=ActivePerceptionBias)


class RequiredMisread(BaseModel):
    """One required small misread for the next scene when bias is strong enough."""

    owner: Literal["phoenix", "him"]
    bias: PerceptionBias
    intensity: float
    constraint: str
    allowed_cues: List[str] = Field(default_factory=list)
    forbid_plot_breaking: bool = True

    @field_validator("intensity", mode="before")
    @classmethod
    def clamp_required_intensity(cls, v: float) -> float:
        return max(0.0, min(1.0, float(v)))


class SceneContract(BaseModel):
    """Scene-level mandatory behavioral contract for generation/validation."""

    required_misread: Optional[RequiredMisread] = None


# ---------------------------------------------------------------------------
# Root trajectory state
# ---------------------------------------------------------------------------

_SCHEMA_VERSION = 2


class RegimeEvent(BaseModel):
    """Audit record for a global story regime transition."""

    scene_id: str
    from_regime: str
    to_regime: str
    transition_type: str
    trigger_summary: str
    timestamp: str


class MetaPhase(BaseModel):
    """Story-wide governing logic for generation constraints."""

    regime: str = "containment"
    regime_stability: float = 1.0
    last_transition_scene_id: Optional[str] = None
    transition_type: Optional[str] = None
    rule_overrides: Dict[str, Any] = Field(default_factory=dict)
    regime_history: List[RegimeEvent] = Field(default_factory=list)

    @field_validator("regime_stability", mode="before")
    @classmethod
    def clamp_unit(cls, v: float) -> float:
        return max(0.0, min(1.0, float(v)))
class DecisionRecord(BaseModel):
    """Compact fork candidate from a completed scene."""

    decision_id: str
    scene_id: str
    owner: Literal["phoenix", "him"]
    decision_summary: str
    cost_item_magnitude: float = 0.0
    delayed_cost: bool = False
    crossed_boundary: bool = False
    leverage_balance_swing: float = 0.0
    debt_created: bool = False


class AlternativePath(BaseModel):
    alt_id: str
    alt_action: str
    predicted_immediate_outcome: str
    predicted_long_term_outcome: str
    risk_delta: float = 0.0
    leverage_delta: float = 0.0
    plausibility: float = 0.75
    why_not_chosen: str


class CounterfactualRecord(BaseModel):
    cf_id: str
    owner: Literal["phoenix", "him"]
    created_scene_id: str = "unknown"
    decision_id: str = "unknown"
    decision_summary: str = ""
    alternatives: List[AlternativePath] = Field(default_factory=list)
    imagined_best_case: str = ""
    imagined_worst_case: str = ""
    residue_type: Literal["regret", "paranoia", "relief", "longing", "shame", "anger"] = "regret"
    decision_type: Optional[str] = None
    perception_bias: Optional[PerceptionBias] = None
    misread_templates: List[str] = Field(default_factory=list)
    residue_intensity: float = 0.5
    trigger_cues: List[str] = Field(default_factory=list)
    status: Literal["dormant", "active", "resolved"] = "dormant"
    decay_or_growth: Literal["decay", "grow"] = "grow"
    last_activated_scene_id: Optional[str] = None

    @field_validator("residue_intensity", mode="before")
    @classmethod
    def clamp_residue(cls, v: float) -> float:
        return max(0.0, min(1.0, float(v)))


class CFEPolicy(BaseModel):
    max_active_intrusions_per_scene: int = 1
    repetition_window: int = 5
    min_intensity_to_intrude: float = 0.65
    allow_only_if_scene_has_irreversible_change: bool = False
    resolve_on_surface_probability: float = 0.5


# ---------------------------------------------------------------------------
# Geopolitical Context State (Kremlin Context Module)
# ---------------------------------------------------------------------------

_GCS_UNIT_FIELDS = (
    "war_intensity", "sanctions_pressure", "elite_fragmentation",
    "public_stability", "foreign_intel_attention", "media_control_intensity",
    "internal_security_paranoia", "legal_repression_level", "corruption_friction",
    "logistics_strain", "leadership_health_rumor_level",
    "opsec_strictness", "protocol_pressure", "optics_sensitivity",
    "scheduling_volatility", "leak_risk", "internal_loyalty_test_frequency",
)


class GeopoliticalContextState(BaseModel):
    """Raw operating-climate variables + derived constraint metrics.

    Raw variables are set by initialization or event-driven updates.
    Derived metrics are recomputed from raw variables on every update;
    they are stored for persistence but should never be set directly.

    No exposition is generated here — only numbers that feed:
      CostBalances, HimState.operational_caution, and MustEvent generation.
    """

    # ── Raw variables ─────────────────────────────────────────────────────
    war_active: bool = True
    war_intensity: float = 0.0
    sanctions_pressure: float = 0.0
    elite_fragmentation: float = 0.0
    public_stability: float = 0.0
    foreign_intel_attention: float = 0.0
    media_control_intensity: float = 0.0
    internal_security_paranoia: float = 0.0
    legal_repression_level: float = 0.0
    corruption_friction: float = 0.0
    logistics_strain: float = 0.0
    leadership_health_rumor_level: float = 0.0

    # ── Derived metrics (recomputed by model_validator after every init) ──
    opsec_strictness: float = 0.0
    protocol_pressure: float = 0.0
    optics_sensitivity: float = 0.0
    scheduling_volatility: float = 0.0
    leak_risk: float = 0.0
    internal_loyalty_test_frequency: float = 0.0

    @field_validator(*_GCS_UNIT_FIELDS, mode="before")
    @classmethod
    def clamp_unit(cls, v: object) -> float:
        return max(0.0, min(1.0, float(v)))  # type: ignore[arg-type]

    @model_validator(mode="after")
    def _compute_derived(self) -> "GeopoliticalContextState":
        """Recompute derived metrics from raw variables."""
        wi = self.war_intensity
        sp = self.sanctions_pressure
        ef = self.elite_fragmentation
        ps = self.public_stability
        fi = self.foreign_intel_attention
        mc = self.media_control_intensity
        isp = self.internal_security_paranoia
        lr = self.legal_repression_level
        cf = self.corruption_friction
        ls = self.logistics_strain

        object.__setattr__(
            self, "opsec_strictness",
            round(max(0.0, min(1.0, 0.35 * fi + 0.35 * isp + 0.30 * wi)), 4)
        )
        object.__setattr__(
            self, "protocol_pressure",
            round(max(0.0, min(1.0, 0.50 * isp + 0.30 * mc + 0.20 * wi)), 4)
        )
        object.__setattr__(
            self, "optics_sensitivity",
            round(max(0.0, min(1.0, 0.50 * mc + 0.30 * ps + 0.20 * sp)), 4)
        )
        object.__setattr__(
            self, "scheduling_volatility",
            round(max(0.0, min(1.0, 0.45 * wi + 0.30 * ls + 0.25 * isp)), 4)
        )
        object.__setattr__(
            self, "leak_risk",
            round(max(0.0, min(1.0, 0.45 * ef + 0.35 * cf + 0.20 * fi)), 4)
        )
        object.__setattr__(
            self, "internal_loyalty_test_frequency",
            round(max(0.0, min(1.0, 0.50 * ef + 0.30 * isp + 0.20 * lr)), 4)
        )
        return self


class OffscreenEvent(BaseModel):
    """An event that happens off-page and nudges the geopolitical context."""

    id: str
    type: Literal[
        "battlefield_spike",
        "sanctions_update",
        "elite_arrest",
        "leak",
        "public_unrest",
        "intl_summit",
        "security_incident",
        "propaganda_cycle_shift",
    ]
    severity: float = 0.5
    occurs_at_utc: Optional[str] = None
    # field-name → float delta applied scaled by severity
    effects: Dict[str, float] = Field(default_factory=dict)

    @field_validator("severity", mode="before")
    @classmethod
    def clamp_severity(cls, v: object) -> float:
        return max(0.0, min(1.0, float(v)))  # type: ignore[arg-type]


class MustEvent(BaseModel):
    """A mechanical beat the scene generator must satisfy.

    Produced when a GCS derived metric crosses a threshold.
    Contains a constraint string (not exposition).
    """

    event_type: str       # e.g. "OPSEC_TIGHTENING"
    description: str      # short label for logging
    constraint: str       # binding instruction for scene generation
    triggered_by: str     # which metric/threshold caused this


class TrajectoryState(BaseModel):
    """Persistent psychological state across scenes for one storyline."""

    schema_version: int = _SCHEMA_VERSION
    storyline_id: str = "default"

    phoenix: PhoenixState = Field(default_factory=PhoenixState)
    him: HimState = Field(default_factory=HimState)

    last_scene_outcomes: List[OutcomeSummary] = Field(default_factory=list)
    unresolved_threads: List[str] = Field(default_factory=list)
    debts: List[DebtRecord] = Field(default_factory=list)
    boundaries_crossed: List[str] = Field(default_factory=list)
    phase: PhaseState = Field(default_factory=PhaseState)
    phase_shift: bool = False
    last_phase_shift_scene_id: Optional[str] = None
    phase_shift_type: Optional[str] = None
    phase_shift_details: Optional[Dict[str, Any]] = None
    phase_history: List[PhaseEvent] = Field(default_factory=list)
    milestones: MilestonesRegistry = Field(default_factory=MilestonesRegistry)
    meta_phase: MetaPhase = Field(default_factory=MetaPhase)
    cost_balances: CostBalances = Field(default_factory=CostBalances)
    unsaid_track: List[UnsaidItem] = Field(default_factory=list)
    boundary_history: List[str] = Field(default_factory=list)
    meta_phase: MetaPhase = Field(default_factory=MetaPhase)
    decision_ledger: List[DecisionRecord] = Field(default_factory=list)
    location_context: Dict[str, Any] = Field(default_factory=dict)
    pte_history: List[PTEHistoryEntry] = Field(default_factory=list)
    pte_pending: Optional[FrictionScenario] = None
    counterfactuals: List[CounterfactualRecord] = Field(default_factory=list)
    perception_bias_active: PerceptionBiasActiveState = Field(
        default_factory=PerceptionBiasActiveState
    )
    required_misread_next_scene: Optional[RequiredMisread] = None
    decision_ledger_recent: List[DecisionRecord] = Field(default_factory=list)
    counterfactuals: List[CounterfactualRecord] = Field(default_factory=list)
    paranoia_index_phoenix: float = 0.0
    paranoia_index_him: float = 0.0
    regret_index_phoenix: float = 0.0
    regret_index_him: float = 0.0
    cfe_policy: CFEPolicy = Field(default_factory=CFEPolicy)

    # ── Geopolitical Context Module ───────────────────────────────────────
    geopolitical_context: Optional[GeopoliticalContextState] = None
    must_events_pending: List[MustEvent] = Field(default_factory=list)

    # Rolling window size for last_scene_outcomes
    outcome_window: int = 10
    decision_window: int = 30

    def add_outcome(self, outcome: OutcomeSummary) -> None:
        """Append outcome and trim to rolling window."""
        self.last_scene_outcomes.append(outcome)
        if len(self.last_scene_outcomes) > self.outcome_window:
            self.last_scene_outcomes = self.last_scene_outcomes[-self.outcome_window:]

    def add_boundary(self, boundary: str) -> None:
        if boundary not in self.boundaries_crossed:
            self.boundaries_crossed.append(boundary)

    def add_debt(self, debt: DebtRecord) -> None:
        self.debts.append(debt)

    def add_thread(self, thread: str) -> None:
        if thread not in self.unresolved_threads:
            self.unresolved_threads.append(thread)

    def add_regime_event(self, event: RegimeEvent) -> None:
        self.meta_phase.regime_history.append(event)
    def add_decision(self, decision: DecisionRecord) -> None:
        self.decision_ledger_recent.append(decision)
        if len(self.decision_ledger_recent) > self.decision_window:
            self.decision_ledger_recent = self.decision_ledger_recent[-self.decision_window:]
