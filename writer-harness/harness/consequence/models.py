"""Data models for the Consequence (Trajectory) Engine."""

from __future__ import annotations

from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, field_validator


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
    raw_rationale: str = ""

    def is_empty(self) -> bool:
        return (
            not self.required_beats
            and not self.forbidden_beats
            and not self.tone_modifiers
        )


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
    meta_phase: MetaPhase = Field(default_factory=MetaPhase)

    # Rolling window size for last_scene_outcomes
    outcome_window: int = 10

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
