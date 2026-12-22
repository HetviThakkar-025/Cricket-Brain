"""Tests for parse_match and the checks, on a tiny hand-made match."""

import copy

import pytest

from ingest.checks import find_blocking_problems, find_warnings
from ingest.parse_match import MatchDataError, parse_match

KNOWN_TEAMS = {"Team A", "Team B"}


def make_match():
    """A two-over innings: a no-ball then its free hit, and a caught wicket."""
    def ball(label, batter_runs=0, extras=None, wickets=None):
        extras = extras or {}
        delivery = {
            "actual_delivery": label,
            "batter": "A Bat", "bowler": "B Bowl", "non_striker": "A Two",
            "runs": {"batter": batter_runs, "extras": sum(extras.values()),
                     "total": batter_runs + sum(extras.values())},
        }
        if extras:
            delivery["extras"] = extras
        if wickets:
            delivery["wickets"] = wickets
        return delivery

    caught = [{"kind": "caught", "player_out": "A Bat", "fielders": [{"name": "B Field"}]}]
    over_0 = [ball("0.1", 4), ball("0.2", 0, {"noballs": 1}), ball("0.2", 6),
              ball("0.3"), ball("0.4"), ball("0.5"), ball("0.6", 0, None, caught)]
    over_1 = [ball("1.1"), ball("1.2"), ball("1.3"), ball("1.4"), ball("1.5"), ball("1.6")]

    return {
        "meta": {"data_version": "1.3.0", "revision": 1},
        "info": {
            "balls_per_over": 6, "city": "Town", "dates": ["2024-04-01"],
            "gender": "male", "match_type": "T20", "team_type": "club", "overs": 20,
            "season": "2024", "venue": "Big Ground", "teams": ["Team A", "Team B"],
            "toss": {"winner": "Team B", "decision": "field"},
            "outcome": {"winner": "Team A", "by": {"runs": 5}},
            "player_of_match": ["A Bat"],
            "players": {"Team A": ["A Bat", "A Two"], "Team B": ["B Bowl", "B Field"]},
            "registry": {
                "people": {"A Bat": "p1", "A Two": "p2", "B Bowl": "p3", "B Field": "p4", "Umpire X": "u1"},
                "venues": {"Big Ground": "v1"},
            },
        },
        "innings": [{
            "team": "Team A",
            "overs": [{"over": 0, "deliveries": over_0}, {"over": 1, "deliveries": over_1}],
            "powerplays": [{"from": 0.1, "to": 5.6, "type": "mandatory"}],
        }],
    }


def test_row_counts():
    parsed = parse_match(1, make_match())
    assert len(parsed["innings"]) == 1
    assert len(parsed["deliveries"]) == 13
    assert len(parsed["wickets"]) == 1
    assert len(parsed["wicket_fielders"]) == 1
    assert len(parsed["match_players"]) == 4


def test_row_seq_counts_through_the_innings():
    parsed = parse_match(1, make_match())
    assert [row["row_seq"] for row in parsed["deliveries"]] == list(range(1, 14))


def test_names_become_registry_ids():
    parsed = parse_match(1, make_match())
    assert parsed["deliveries"][0]["batter_id"] == "p1"
    assert parsed["match"]["venue_id"] == "v1"
    assert parsed["match"]["player_of_match_id"] == "p1"


def test_umpires_are_not_added_as_players():
    parsed = parse_match(1, make_match())
    assert parsed["player_ids"] == {"p1", "p2", "p3", "p4"}


def test_free_hit_follows_the_no_ball():
    parsed = parse_match(1, make_match())
    flags = [row["is_free_hit"] for row in parsed["deliveries"]]
    assert flags[2] is True
    assert sum(flags) == 1


def test_missing_optional_keys_become_none():
    parsed = parse_match(1, make_match())
    first = parsed["deliveries"][0]
    assert first["extras_wides"] is None
    assert first["non_boundary"] is None
    assert parsed["innings"][0]["target_runs"] is None


def test_bowling_team_is_the_other_team():
    parsed = parse_match(1, make_match())
    assert parsed["innings"][0]["bowling_team_name"] == "Team B"


def test_unknown_person_blocks_the_match():
    match = make_match()
    match["innings"][0]["overs"][0]["deliveries"][0]["batter"] = "Nobody"
    with pytest.raises(MatchDataError):
        parse_match(1, match)


def test_missing_required_key_blocks_the_match():
    match = make_match()
    del match["info"]["dates"]
    with pytest.raises(MatchDataError):
        parse_match(1, match)


def test_clean_match_has_no_problems_or_warnings():
    parsed = parse_match(1, make_match())
    assert find_blocking_problems(parsed, KNOWN_TEAMS) == []
    assert find_warnings(parsed) == []


def test_bad_run_total_is_blocking():
    match = make_match()
    match["innings"][0]["overs"][0]["deliveries"][0]["runs"]["total"] = 99
    parsed = parse_match(1, match)
    assert find_blocking_problems(parsed, KNOWN_TEAMS) == ["innings 1 row 1: runs.total is not batter + extras"]


def test_unknown_team_is_blocking():
    parsed = parse_match(1, make_match())
    assert find_blocking_problems(parsed, {"Team A"}) == [
        "Unknown team name (add it to db/seed/teams.csv): Team B"
    ]


def test_short_over_in_middle_of_innings_is_a_warning():
    match = copy.deepcopy(make_match())
    del match["innings"][0]["overs"][0]["deliveries"][3]   # over index 0 now has 5 legal balls
    parsed = parse_match(1, match)
    assert find_warnings(parsed) == ["innings 1 over index 0: 5 legal balls"]


def test_short_last_over_is_not_a_warning():
    match = make_match()
    del match["innings"][0]["overs"][1]["deliveries"][5]   # innings ended early
    parsed = parse_match(1, match)
    assert find_warnings(parsed) == []
