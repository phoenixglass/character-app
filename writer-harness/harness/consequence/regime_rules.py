"""Regime-specific rule overrides and simple scene validation."""

from __future__ import annotations

from typing import Dict, List, Any


def compile_regime_overrides(regime: str) -> Dict[str, Any]:
    """Compile active rule overrides for the given global regime."""
    registry: Dict[str, Dict[str, Any]] = {
        "containment": {
            "scene_contract_defaults": [
                "private access is rare and justified by protocol",
                "protocol behaviors dominate interpersonal choices",
            ],
            "allowed_behaviors": [
                "formal exchanges",
                "strict chain-of-command actions",
            ],
            "pacing_expectations": ["procedural", "measured"],
            "environmental_assumptions": ["high surveillance", "limited unsupervised movement"],
        },
        "intimacy": {
            "scene_contract_defaults": [
                "private access is plausible but still risky",
                "subtext and contradiction rise in dialogue",
            ],
            "allowed_behaviors": ["moments of personal disclosure", "controlled closeness"],
            "pacing_expectations": ["slower beats", "charged pauses"],
            "environmental_assumptions": ["surveillance conflict pressure", "risk of emotional exposure"],
        },
        "war": {
            "scene_contract_defaults": ["actions over exposition", "command-and-response dominates"],
            "allowed_behaviors": ["preemptive moves", "open counters", "threat displays"],
            "pacing_expectations": ["fast", "dialogue shortens"],
            "environmental_assumptions": ["active contest", "high risk tolerance"],
        },
        "collusion": {
            "scene_contract_defaults": ["secrecy supersedes protocol", "implicit coordination"],
            "allowed_behaviors": ["covert cooperation", "information shielding"],
            "pacing_expectations": ["careful", "compressed"],
            "environmental_assumptions": ["third parties are threats", "plausible deniability required"],
        },
        "exposure": {
            "scene_contract_defaults": ["external visibility risk is immediate", "cover stories are mandatory"],
            "allowed_behaviors": ["containment maneuvers", "evidence minimization"],
            "pacing_expectations": ["urgent", "defensive"],
            "environmental_assumptions": ["constraints tighten globally", "mistakes propagate quickly"],
        },
        "mutual_entrapment": {
            "scene_contract_defaults": ["separation has immediate strategic cost", "each move binds both parties"],
            "allowed_behaviors": ["forced proximity", "guarded interdependence"],
            "pacing_expectations": ["tense equilibrium", "careful escalation"],
            "environmental_assumptions": ["high intimacy risk and caution coexist"],
        },
    }
    return registry.get(regime, registry["containment"])


def validate_scene_against_regime(scene_text: str, regime: str) -> List[str]:
    """Return violations when a scene conflicts with active regime expectations."""
    text = (scene_text or "").lower()
    violations: List[str] = []

    if regime == "war":
        if text.count('"') > 16:
            violations.append("WAR regime violation: dialogue density is too high; actions should dominate.")

    if regime == "containment":
        if any(token in text for token in ["alone together", "private suite", "locked in together"]):
            violations.append("CONTAINMENT regime violation: unsupervised private access appears too casually.")

    if regime == "collusion":
        if "told everyone" in text or "publicly admitted" in text:
            violations.append("COLLUSION regime violation: secrecy breached without consequence.")

    if regime == "exposure":
        if "no one noticed" in text and "cover" not in text:
            violations.append("EXPOSURE regime violation: ignores external awareness risk and cover behavior.")

    return violations
