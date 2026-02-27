from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel


class VoiceHit(BaseModel):
    id: str
    title: str
    tags: list[str]
    excerpt: str


class RequiredMisread(BaseModel):
    actor: Literal["phoenix", "him"]
    bias: Literal[
        "threat_overread",
        "threat_underread",
        "attachment_minimize",
        "control_overcompensate",
    ]
    instruction: str
    scope: Literal["line", "beat", "paragraph"]
    intensity: float = 0.5
    source_cf_id: Optional[str] = None


class PlanSchema(BaseModel):
    beats: list[str]
    unsaid_track: dict
    aborted_actions: list[str]
    point_of_no_return: Optional[str] = None
    irreversibility: Optional[str] = None


class JudgeReport(BaseModel):
    scores: dict
    composite: float
    violations: list[dict]
    rewrite_targets: list[dict]
    plan_adherence: dict
    required_misread_respected: bool = True
