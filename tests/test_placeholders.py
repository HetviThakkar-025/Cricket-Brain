"""Tests for filling PLAYER_1 and TEAM_1 in the model's SQL."""

import pytest

from ask.check_sql import SqlRejected
from ask.placeholders import fill_placeholders


def test_player_and_team_are_filled():
    sql = fill_placeholders(
        "SELECT sum(runs) FROM batting_innings WHERE batter_id = 'PLAYER_1' AND bowling_team = 'TEAM_1'",
        {"PLAYER_1": "ba607b88", "TEAM_1": "Mumbai Indians"},
    )
    assert "batter_id = 'ba607b88'" in sql
    assert "bowling_team = 'Mumbai Indians'" in sql


def test_one_and_ten_are_not_mixed_up():
    sql = fill_placeholders(
        "SELECT runs FROM batting_innings WHERE batter_id IN ('PLAYER_1', 'PLAYER_10')",
        {"PLAYER_1": "aaa", "PLAYER_10": "bbb"},
    )
    assert "('aaa', 'bbb')" in sql


def test_team_on_the_left_of_in():
    sql = fill_placeholders("SELECT count(*) FROM matches WHERE 'TEAM_1' IN (team1, team2)", {"TEAM_1": "X"})
    assert "'X' IN (team1, team2)" in sql


def test_quote_in_a_value_is_escaped():
    sql = fill_placeholders("SELECT count(*) FROM matches WHERE winner = 'TEAM_1'", {"TEAM_1": "O'X"})
    assert "'O''X'" in sql


def test_other_text_is_left_alone():
    sql = "SELECT count(*) FROM balls WHERE phase = 'death' AND venue ILIKE '%Eden%'"
    assert "'death'" in fill_placeholders(sql, {})


@pytest.mark.parametrize("condition, values, message", [
    ("batter_id = 'PLAYER_2'", {"PLAYER_1": "a"}, "PLAYER_2 is used"),
    ("is_six", {"PLAYER_1": "a"}, "not used"),
    ("batter = 'PLAYER_1'", {"PLAYER_1": "a"}, "Compare batter_id"),
    ("batter ILIKE '%Kohli%'", {}, "Compare batter_id"),
    ("batter_id = 'ba607b88'", {}, "only with a PLAYER"),
    ("batter_id = 'TEAM_1'", {"TEAM_1": "a"}, "only with a PLAYER"),
    ("batting_team = 'Mumbai Indians'", {}, "only with a TEAM"),
    ("batting_team = 'PLAYER_1'", {"PLAYER_1": "a"}, "only with a TEAM"),
    ("venue = 'TEAM_1'", {"TEAM_1": "a"}, "cannot be compared"),
    ("lower(batting_team) = 'TEAM_1'", {"TEAM_1": "a"}, "directly"),
])
def test_misuse_is_rejected(condition, values, message):
    with pytest.raises(SqlRejected, match=message):
        fill_placeholders(f"SELECT count(*) FROM balls WHERE {condition}", values)
