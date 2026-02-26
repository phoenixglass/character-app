"""Tests for the Anti-Cheese Blacklist Filter."""

import pytest
from harness.critic.blacklist import (
    apply_blacklist_filter,
    BLACKLIST_TERMS,
    get_suggestion_type,
)


class TestApplyBlacklistFilter:

    def test_clean_text_not_blocked(self):
        text = "She checked the door. The handle was cold. He set the folder on the desk."
        result = apply_blacklist_filter(text)
        assert result["blocked"] is False
        assert result["flags"] == []

    def test_romantic_cliche_blocked(self):
        text = "Their eyes locked across the room as warm glow filled the space."
        result = apply_blacklist_filter(text)
        assert result["blocked"] is True
        categories = {f["category"] for f in result["flags"]}
        assert "romantic_cliches" in categories

    def test_mfa_cliche_blocked(self):
        text = "The absurdity of it all hit her as the tension was palpable in the silence."
        result = apply_blacklist_filter(text)
        assert result["blocked"] is True
        terms_found = {f["term"] for f in result["flags"]}
        assert "the absurdity of it all" in terms_found

    def test_fake_psychology_blocked(self):
        text = "In that moment she knew. Something shifted inside her."
        result = apply_blacklist_filter(text)
        assert result["blocked"] is True

    def test_micro_ban_is_tighten_not_block(self):
        # "very" and "suddenly" are micro-bans — severity=tighten, not block
        text = "It was very quiet. Suddenly she heard a sound."
        result = apply_blacklist_filter(text)
        # micro_bans alone should NOT block
        block_flags = [f for f in result["flags"] if f["severity"] == "block"]
        assert result["blocked"] is False or len(block_flags) == 0
        tighten_flags = [f for f in result["flags"] if f["severity"] == "tighten"]
        assert len(tighten_flags) > 0

    def test_him_voice_ban_blocked(self):
        text = '"I need you." He stepped closer.'
        result = apply_blacklist_filter(text)
        assert result["blocked"] is True
        terms = {f["term"] for f in result["flags"]}
        assert "i need you." in terms

    def test_thriller_dialogue_blocked(self):
        # Use "are you sure?" — exact phrase from blacklist
        text = '"Are you sure?" He looked at her.'
        result = apply_blacklist_filter(text)
        assert result["blocked"] is True

    def test_case_insensitive(self):
        text = "WARM GLOW filled the room."
        result = apply_blacklist_filter(text)
        assert result["blocked"] is True

    def test_multiple_flags_aggregated(self):
        text = (
            "Their eyes locked. Heart pounding, she realized everything. "
            "The room settled around them. She was drawn to him."
        )
        result = apply_blacklist_filter(text)
        assert result["blocked"] is True
        assert len(result["flags"]) >= 3

    def test_suggestion_type_returned(self):
        text = "Their eyes locked."
        result = apply_blacklist_filter(text)
        blocked = [f for f in result["flags"] if f["term"] == "their eyes locked"]
        assert blocked
        assert blocked[0]["suggestion_type"] == "de-romanticize"


class TestGetSuggestionType:

    def test_known_category(self):
        assert get_suggestion_type("romantic_cliches") == "de-romanticize"
        assert get_suggestion_type("mfa_cliches") == "de-explain"
        assert get_suggestion_type("micro_bans") == "tighten"
        assert get_suggestion_type("lazy_sensory") == "swap-detail"

    def test_unknown_category_returns_replace(self):
        assert get_suggestion_type("nonexistent_category") == "replace"


class TestBlacklistTerms:

    def test_all_categories_present(self):
        expected = {
            "romantic_cliches",
            "mfa_cliches",
            "thriller_dialogue",
            "fake_psychology",
            "interior_padding",
            "lazy_sensory",
            "power_fanfic",
            "attraction_overexplanation",
            "lazy_metaphors",
            "him_voice_ban",
            "micro_bans",
        }
        assert expected.issubset(set(BLACKLIST_TERMS.keys()))

    def test_each_category_non_empty(self):
        for category, terms in BLACKLIST_TERMS.items():
            assert len(terms) > 0, f"Category '{category}' has no terms"
