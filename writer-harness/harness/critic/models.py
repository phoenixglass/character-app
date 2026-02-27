"""Data models for the Critic Suite and Writing Simulator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional


@dataclass
class SentenceFlag:
    """A flagged span of text with a reason and suggested fix type."""
    span: str
    reason: str
    suggestion_type: str  # "delete" | "tighten" | "replace" | "de-romanticize" | ...
    category: str = ""    # blacklist category name
    severity: str = "block"  # "block" | "tighten"


@dataclass
class GenreLeakage:
    """Scores for unwanted genre contamination (0=clean, 1=fully contaminated)."""
    romance: float = 0.0
    thriller: float = 0.0
    mfa_workshop: float = 0.0


@dataclass
class CriticReport:
    """Structured evaluation report produced by the Critic Suite.

    Soft scores are 0..1 where higher is always better (except exposition_leak,
    where lower is better).

    Hard gates fail on: irreversibility violation, phase/regime violation,
    texture/entropy violation, required beats missing.
    """

    # --- Soft scores ---
    voice_score: float = 1.0
    anti_cheese_score: float = 1.0
    character_plausibility: float = 1.0
    environmental_plausibility: float = 1.0
    subtext_density: float = 1.0
    exposition_leak: float = 0.0     # lower is better; high = too much explaining
    constraint_compliance: float = 1.0

    # --- Genre leakage ---
    genre_leakage: GenreLeakage = field(default_factory=GenreLeakage)

    # --- Hard gate results ---
    irreversibility: Literal["pass", "fail"] = "pass"
    required_beats_found: list[str] = field(default_factory=list)
    missing_required_beats: list[str] = field(default_factory=list)
    prohibited_moves_found: list[str] = field(default_factory=list)

    # --- Flagged sentences ---
    sentences_to_fix: list[SentenceFlag] = field(default_factory=list)

    # --- Raw blacklist output ---
    blacklist_flags: list[dict] = field(default_factory=list)

    # --- Overall verdict ---
    passed: bool = True
    fail_reasons: list[str] = field(default_factory=list)

    # --- Iteration metadata ---
    iteration: int = 0


@dataclass
class RewriteOp:
    """One surgical rewrite operation."""
    type: str  # "delete" | "tighten" | "replace" | "de-romanticize" | "de-explain" | "harden-dialogue" | "swap-detail"
    target_span: str
    instruction: str
    constraints: list[str] = field(default_factory=list)


@dataclass
class RewritePlan:
    """Collection of targeted rewrite operations for one iteration."""
    operations: list[RewriteOp] = field(default_factory=list)
    stability_target: float = 0.85  # fraction of text to keep stable (0.5=aggressive, 0.9=conservative)


@dataclass
class SimulatorConfig:
    """Configuration for Writing Simulator Mode."""
    enabled: bool = False
    max_iterations: int = 3
    stability: float = 0.85          # 0.5=aggressive, 0.9=conservative
    show_critic_report: bool = True


@dataclass
class IterationRecord:
    """Record of a single simulator iteration."""
    version: int               # 0=v0, 1=v1, …
    text: str
    critic_report: CriticReport
    rewrite_plan: Optional[RewritePlan] = None


@dataclass
class SimulatorResult:
    """Full output of the Writing Simulator."""
    final_text: str
    versions: list[IterationRecord] = field(default_factory=list)
    passed_on_iteration: int = 0    # which iteration first passed (-1 = never passed, used max)
    total_iterations: int = 1
