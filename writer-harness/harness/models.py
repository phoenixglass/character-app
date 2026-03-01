from typing import Optional, List, Dict, Any, Union
from pydantic import BaseModel, Field
from datetime import datetime
from dataclasses import dataclass, field as dc_field


class ControlField(BaseModel):
    """Global atmosphere controls when a high-control figure is present."""

    enabled: bool = True
    mode: str = "full"
    exception_if_memory: bool = True
    high_control_characters: List[str] = Field(default_factory=lambda: ["Putin"])
    motel_token_ban: List[str] = Field(default_factory=lambda: [
        "flicker", "flickering", "crooked", "yellowish", "dingy", "shabby", "worn",
        "coiled cord", "telephone cord", "paper cup", "waiting area", "stale",
        "remnant", "uninviting", "grimy", "peeling",
    ])
    generic_office_ban: List[str] = Field(default_factory=lambda: [
        "desk", "keyboard", "ballpoint pen", "cubicle", "printer", "office phone",
    ])
    world_signature_cues: List[str] = Field(default_factory=lambda: [
        "cleared sightlines", "absence of clutter", "quiet that feels managed",
        "precision maintenance", "soft-close doors", "indirect surveillance cues",
        "staff logistics implied (fresh towels aligned, no stray objects)",
        "time pressure without visible chaos", "behavioral restraint in others",
    ])


class ContinuityLedger(BaseModel):
    """The persistent story state."""
    location_current: str
    location_previous: Optional[str] = None
    time_of_day: str
    date_or_day_count: str
    elapsed_time_since_last_scene: str
    who_present: List[str] = Field(default_factory=list)
    transport_last_leg: Optional[Dict[str, Any]] = None
    relationship_elapsed_time: Optional[str] = None
    relationship_last_contact: Optional[str] = None
    relationship_status_note: Optional[str] = None
    physical_constraints: Optional[Dict[str, Any]] = None
    persistent_objects: List[str] = Field(default_factory=list)
    devices_and_objects_in_scene: List[str] = Field(default_factory=list)
    scene_goal: str = ""
    strategic_goal: str = ""
    scene_objective: str = ""
    tone_profile: str = ""
    memory_flag: bool = False
    scene_mode: str = "new_scene"
    power_dynamics: str = "ambiguous"
    proximity_level: int = 0
    fatigue_strain: int = 0
    last_scene_id: str = ""
    last_scene_generated_at: str = ""
    last_known_locations: Optional[Dict[str, str]] = None
    unresolved_objects: List[str] = Field(default_factory=list)
    open_threads: List[str] = Field(default_factory=list)
    planned_delta: str = ""
    control_field: ControlField = Field(default_factory=ControlField)


class StyleRules(BaseModel):
    """Collection of writing rules with categorical structure."""
    hard_rules: Dict[str, Union[List[str], str]] = Field(default_factory=dict)
    soft_preferences: Dict[str, Union[List[str], str]] = Field(default_factory=dict)
    output_targets: Optional[Dict[str, Any]] = None


class BannedPhrases(BaseModel):
    """Regex patterns to flag as violations."""
    banned_regex: List[str] = Field(default_factory=list)
    warn_regex: List[str] = Field(default_factory=list)


class LintViolation(BaseModel):
    """A single lint violation."""
    category: str
    severity: str
    message: str
    line_number: Optional[int] = None
    context: str = ""


# ---------------------------------------------------------------------------
# Imagination Layer — Scene Texture data structures
# ---------------------------------------------------------------------------

@dataclass
class SceneTexture:
    """Physical/sensory texture generated for a scene."""
    ambient_sounds: List[str] = dc_field(default_factory=list)    # 1–3
    minor_objects: List[str] = dc_field(default_factory=list)     # 2–5
    lighting_quirk: str = ""                                       # 0–1
    smell_or_air: str = ""                                         # 0–1
    micro_event: str = ""                                          # 0–1
    irrelevant_detail: str = ""                                    # exactly 1
    forbidden_words_hits: List[str] = dc_field(default_factory=list)  # debug
    provenance: Dict[str, Any] = dc_field(default_factory=dict)


# ---------------------------------------------------------------------------
# Scene Tension Protocol — data structures
# ---------------------------------------------------------------------------

@dataclass
class LocationEcology:
    """Ecology rules for a scene location."""
    allowed_sensory_cues: List[str] = dc_field(default_factory=list)
    banned_generic_items: List[str] = dc_field(default_factory=lambda: [
        "desk", "pen", "keyboard", "office phone", "paper cup", "waiting room",
    ])
    must_include_physics: List[str] = dc_field(default_factory=list)


@dataclass
class SceneIntent:
    """Structured planner output for a scene."""
    wants_5min: Dict[str, str] = dc_field(default_factory=dict)
    obstacles: Dict[str, str] = dc_field(default_factory=dict)
    exposure_risk: str = ""
    interruption_vector: str = ""
    power_axis: str = ""
    planned_delta: str = ""
    location_ecology: LocationEcology = dc_field(default_factory=LocationEcology)
    tension_beats: List[str] = dc_field(default_factory=list)
    dialogue_subtext_rules: List[str] = dc_field(default_factory=lambda: [
        "Dialogue probes/conceals/tests; no neutral small talk",
        "Emotion shown via tactical behavior",
    ])


@dataclass
class SceneQualityChecks:
    """Post-generation quality signals for the tension protocol."""
    delta_achieved: bool = False
    generic_detail_violations: List[str] = dc_field(default_factory=list)
    dialogue_vector_ok: bool = False
    passed: bool = False
    notes: List[str] = dc_field(default_factory=list)


@dataclass
class TexturePolicy:
    """Controls how the Imagination Layer generates and enforces scene texture."""
    texture_strength: int = 2        # 0=off, 1=low, 2=med, 3=high
    surprise_budget: int = 2         # max non-obvious items per scene
    irrelevance_quota: int = 1       # min irrelevant details required
    repetition_window: int = 10      # scenes to look back for anti-repetition
    banned_patterns: List[str] = dc_field(default_factory=lambda: [
        r"air was heavy",
        r"living thing",
        r"weight of",
        r"hung in the air",
        r"silence fell",
        r"tension",
        r"ominous",
        r"portentous",
        r"foreboding",
        r"pregnant pause",
        r"electricity",
        r"charged",
        r"palpable",
        r"\bsqueak\w*\b",
        r"\bbroken\b",
        r"\bbent\b",
        r"\bdust\w*\b",
    ])
    banned_symbols: List[str] = dc_field(default_factory=lambda: [
        r"axis shift",
        r"fate",
        r"inevitab",
        r"destiny",
        r"symbolic",
        r"metaphor",
        r"represent",
        r"stood for",
        r"as if the",
    ])
