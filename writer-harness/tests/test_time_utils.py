import pytest
from harness.time_utils import advance_tod, increment_day, TOD_OPTIONS


class TestAdvanceTod:
    def test_advances_by_one(self):
        assert advance_tod("early morning", 1) == "morning"

    def test_advances_by_two(self):
        assert advance_tod("early afternoon", 2) == "late afternoon"

    def test_wraps_around(self):
        assert advance_tod("pre-dawn", 1) == "early morning"

    def test_wraps_around_multi(self):
        assert advance_tod("late night", 2) == "early morning"

    def test_unknown_returns_first(self):
        assert advance_tod("bogus", 1) == TOD_OPTIONS[0]

    def test_zero_steps(self):
        assert advance_tod("midday", 0) == "midday"


class TestIncrementDay:
    def test_day_zero(self):
        assert increment_day("Day 0") == "Day 1"

    def test_day_five(self):
        assert increment_day("Day 5") == "Day 6"

    def test_case_insensitive(self):
        assert increment_day("day 3") == "Day 4"

    def test_with_whitespace(self):
        assert increment_day("  Day 10  ") == "Day 11"

    def test_non_day_format_passthrough(self):
        assert increment_day("Tuesday") == "Tuesday"

    def test_empty_string(self):
        assert increment_day("") == ""
