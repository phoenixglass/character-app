"""Phase rule definitions and lightweight scene-rule validation."""

from __future__ import annotations

from typing import Dict, List
from pydantic import BaseModel, Field


class PhaseRules(BaseModel):
    """Binding constraints for scenes in a specific phase."""

    required_beats: List[str] = Field(default_factory=list)
    prohibited_moves: List[str] = Field(default_factory=list)
    tone_constraints: List[str] = Field(default_factory=list)
    environment_constraints: List[str] = Field(default_factory=list)
    relationship_constraints: List[str] = Field(default_factory=list)


_PHASE_RULES: Dict[str, PhaseRules] = {
    "containment": PhaseRules(),
    "intimacy": PhaseRules(
        required_beats=[
            "acknowledge altered proximity norms",
            "at least one micro-consequence of intimacy",
        ],
        prohibited_moves=[
            "return to purely formal tone without friction",
            "clean emotional closure",
        ],
        relationship_constraints=[
            "physical proximity is now a known option; refusal/acceptance must be explicit in behavior",
        ],
    ),
    "betrayal": PhaseRules(
        required_beats=[
            "trust fracture manifests in behavior",
            "a protective or punitive adjustment occurs",
        ],
        prohibited_moves=["easy reconciliation"],
        environment_constraints=[
            "security posture increases or operational caution increases",
        ],
    ),
    "crackdown": PhaseRules(
        required_beats=[
            "procedural tightening is visible",
            "movement/access becomes more restricted",
        ],
        prohibited_moves=["casual private access without explanation"],
    ),
    "collusion": PhaseRules(
        required_beats=["shared rule-bending creates mutual exposure"],
    ),
    "negotiation": PhaseRules(),
}


def get_phase_rules(phase: str) -> PhaseRules:
    """Return phase rules, defaulting to neutral constraints."""
    return _PHASE_RULES.get(phase, PhaseRules())
