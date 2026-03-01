"""Scene Tension Protocol — ensures every generated scene has tension, subtext, and a measurable delta."""

from harness.tension.planner import plan_scene
from harness.tension.linter import heuristic_lint, llm_lint
from harness.tension.prompts import build_tension_writer_block, build_tension_rewrite_prompt

__all__ = [
    "plan_scene",
    "heuristic_lint",
    "llm_lint",
    "build_tension_writer_block",
    "build_tension_rewrite_prompt",
]
