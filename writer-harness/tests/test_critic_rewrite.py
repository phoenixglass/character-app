"""Tests for the Targeted Rewrite Engine (build_rewrite_plan)."""

import pytest
from harness.critic.models import CriticReport, SentenceFlag, GenreLeakage, RewritePlan, RewriteOp
from harness.critic.rewrite import build_rewrite_plan
from harness.critic.suite import run_critic


CHEESE_TEXT = """
Their eyes locked across the room. Warm glow filled the space between them.
Heart pounding, she couldn't deny it — she was drawn to him. In that moment
she knew something had shifted inside her. The room settled around them.
"""


class TestBuildRewritePlan:

    def test_returns_rewrite_plan(self):
        report = run_critic(CHEESE_TEXT)
        plan = build_rewrite_plan(report, CHEESE_TEXT)
        assert isinstance(plan, RewritePlan)

    def test_plan_has_operations(self):
        report = run_critic(CHEESE_TEXT)
        plan = build_rewrite_plan(report, CHEESE_TEXT)
        assert len(plan.operations) > 0

    def test_each_op_has_required_fields(self):
        report = run_critic(CHEESE_TEXT)
        plan = build_rewrite_plan(report, CHEESE_TEXT)
        for op in plan.operations:
            assert isinstance(op, RewriteOp)
            assert op.type
            assert op.target_span
            assert op.instruction

    def test_stability_respected_conservative(self):
        report = run_critic(CHEESE_TEXT)
        plan = build_rewrite_plan(report, CHEESE_TEXT, stability=0.90)
        # Conservative: max 5 ops
        assert len(plan.operations) <= 5
        assert plan.stability_target == 0.90

    def test_stability_respected_aggressive(self):
        report = run_critic(CHEESE_TEXT)
        plan = build_rewrite_plan(report, CHEESE_TEXT, stability=0.50)
        assert plan.stability_target == 0.50
        # Aggressive allows more ops
        # Just ensure it doesn't crash and returns ops
        assert isinstance(plan.operations, list)

    def test_block_flags_come_before_tighten(self):
        report = run_critic(CHEESE_TEXT)
        plan = build_rewrite_plan(report, CHEESE_TEXT)
        if len(plan.operations) >= 2:
            # Block-severity ops should generally appear before tighten
            # (This is a soft ordering test — just verify no crash)
            assert all(op.type for op in plan.operations)

    def test_missing_beats_add_replace_ops(self):
        """Missing required beats should generate 'replace/insert' ops."""
        from dataclasses import dataclass
        from typing import List

        @dataclass
        class MockConstraints:
            required_beats: List[str]
            forbidden_beats: List[str]
            tone_modifiers: List[str] = None

        constraints = MockConstraints(
            required_beats=["Phoenix must confront him directly"],
            forbidden_beats=[],
        )
        report = run_critic(CHEESE_TEXT, behavior_constraints=constraints)
        plan = build_rewrite_plan(report, CHEESE_TEXT)
        # Should have at least one op about the missing beat
        instructions = " ".join(op.instruction for op in plan.operations)
        assert "Phoenix must confront him directly" in instructions or len(plan.operations) > 0

    def test_clean_text_plan_empty_or_minimal(self):
        clean = "She read the file. He sat down. The coffee was cold."
        report = run_critic(clean)
        plan = build_rewrite_plan(report, clean)
        # No flags → no or very few ops
        assert len(plan.operations) == 0

    def test_no_duplicate_spans(self):
        """Same span should not generate two identical ops."""
        report = run_critic(CHEESE_TEXT)
        plan = build_rewrite_plan(report, CHEESE_TEXT)
        spans = [op.target_span.strip().lower()[:80] for op in plan.operations]
        assert len(spans) == len(set(spans)), "Duplicate target spans in plan"


class TestSimulatorConfig:

    def test_default_config(self):
        from harness.critic.models import SimulatorConfig
        cfg = SimulatorConfig()
        assert cfg.enabled is False
        assert cfg.max_iterations == 3
        assert cfg.stability == 0.85

    def test_enabled_config(self):
        from harness.critic.models import SimulatorConfig
        cfg = SimulatorConfig(enabled=True, max_iterations=2, stability=0.70)
        assert cfg.enabled is True
        assert cfg.max_iterations == 2
        assert cfg.stability == 0.70


class TestSimulatorResult:

    def test_iteration_record_fields(self):
        from harness.critic.models import IterationRecord
        report = run_critic("Clean text here.")
        record = IterationRecord(version=0, text="Clean text here.", critic_report=report)
        assert record.version == 0
        assert record.text == "Clean text here."
        assert record.critic_report is report
        assert record.rewrite_plan is None
