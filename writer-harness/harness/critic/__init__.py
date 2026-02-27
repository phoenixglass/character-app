"""Critic Suite — multi-metric evaluator and targeted rewrite engine."""

from harness.critic.models import (
    CriticReport,
    GenreLeakage,
    IterationRecord,
    RewriteOp,
    RewritePlan,
    SentenceFlag,
    SimulatorConfig,
    SimulatorResult,
)
from harness.critic.blacklist import apply_blacklist_filter, BLACKLIST_TERMS
from harness.critic.suite import run_critic
from harness.critic.rewrite import build_rewrite_plan, apply_rewrites

__all__ = [
    "CriticReport",
    "GenreLeakage",
    "IterationRecord",
    "RewriteOp",
    "RewritePlan",
    "SentenceFlag",
    "SimulatorConfig",
    "SimulatorResult",
    "apply_blacklist_filter",
    "BLACKLIST_TERMS",
    "run_critic",
    "build_rewrite_plan",
    "apply_rewrites",
]
