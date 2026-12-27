"""Tests for name lookup (D-016): each rule with plain inputs, then the real names."""

import pytest

from ask.find_names import (
    ASK, FOUND, NOT_FOUND, Player, Team, find_player, find_team, load_players, load_teams,
)
from ingest.db import connect
from ingest.load_full_names import NICKNAMES_FILE
from ingest.seeds import read_csv_rows

PLAYERS = [
    Player("p1", "V Kohli", ["V Kohli", "Virat Kohli"], 282),
    Player("p2", "T Kohli", ["T Kohli", "Taruwar Kohli"], 4),
    Player("p3", "HH Pandya", ["HH Pandya", "Hardik Pandya"], 162),
    Player("p4", "KH Pandya", ["KH Pandya", "Krunal Pandya"], 158),
    Player("p5", "KL Rahul", ["KL Rahul"], 160),
    Player("p6", "R Dravid", ["R Dravid", "Rahul Dravid"], 89),
    Player("p7", "F du Plessis", ["F du Plessis", "Faf du Plessis"], 100),
]
TEAMS = [
    Team("Deccan Chargers", ["Deccan Chargers", "DC"]),
    Team("Delhi Capitals", ["Delhi Capitals", "Delhi Daredevils", "DC", "DD"]),
]


def two_players(first_matches, second_matches):
    return [
        Player("a", "A Shared", ["A Shared"], first_matches),
        Player("b", "B Shared", ["B Shared"], second_matches),
    ]


@pytest.mark.parametrize("typed", ["Virat Kohli", "virat  kohli", "V. Kohli", "V Kohli"])
def test_complete_name(typed):
    result = find_player(typed, PLAYERS)
    assert (result.status, result.match.name) == (FOUND, "V Kohli")
    assert result.was_assumed is False


def test_surname_is_tried_before_first_name():
    result = find_player("Rahul", PLAYERS)
    assert result.match.name == "KL Rahul"
    assert result.was_assumed is False


def test_complete_name_is_tried_before_surname():
    players = PLAYERS + [Player("p8", "Kohli", ["Kohli"], 1)]
    assert find_player("Kohli", players).match.player_id == "p8"


def test_first_name():
    assert find_player("Hardik", PLAYERS).match.name == "HH Pandya"


def test_surname_of_two_words():
    assert find_player("du Plessis", PLAYERS).match.name == "F du Plessis"


def test_clear_leader_is_chosen_and_marked_as_assumed():
    result = find_player("Kohli", PLAYERS)
    assert (result.status, result.match.name) == (FOUND, "V Kohli")
    assert result.was_assumed is True


def test_close_match_asks_with_most_matches_first():
    result = find_player("Pandya", PLAYERS)
    assert result.status == ASK
    assert [player.name for player in result.options] == ["HH Pandya", "KH Pandya"]


@pytest.mark.parametrize("first, second, status", [
    (50, 10, FOUND),  # exactly five times
    (49, 10, ASK),
    (1, 0, FOUND),
    (0, 0, ASK),
])
def test_five_times_rule(first, second, status):
    assert find_player("Shared", two_players(first, second)).status == status


@pytest.mark.parametrize("typed", ["Kohly", "HH", "", "...", "Tendulkar"])
def test_player_not_found(typed):
    assert find_player(typed, PLAYERS).status == NOT_FOUND


@pytest.mark.parametrize("season, expected", [
    (2008, "Deccan Chargers"),
    (2012, "Deccan Chargers"),
    (2019, "Delhi Capitals"),
    (2026, "Delhi Capitals"),
])
def test_dc_is_settled_by_the_season(season, expected):
    assert find_team("dc", TEAMS, season).match.name == expected


@pytest.mark.parametrize("season", [None, 2013, 2018])
def test_dc_asks_when_the_season_does_not_settle_it(season):
    assert find_team("DC", TEAMS, season).status == ASK


def test_old_team_name_finds_the_current_team():
    assert find_team("Delhi Daredevils", TEAMS).match.name == "Delhi Capitals"


def test_team_not_found():
    assert find_team("Surrey", TEAMS).status == NOT_FOUND


# The real names, read from the loaded database.

@pytest.fixture(scope="module")
def loaded_names():
    connection = connect()
    try:
        connection.read_only = True
        return load_players(connection), load_teams(connection)
    finally:
        connection.close()


@pytest.mark.parametrize("typed, expected", [
    ("Kohli", "V Kohli"),
    ("Rahul", "KL Rahul"),
    ("Rohit", "RG Sharma"),
    ("Bumrah", "JJ Bumrah"),
    ("de Villiers", "AB de Villiers"),
])
def test_real_player_found(loaded_names, typed, expected):
    assert find_player(typed, loaded_names[0]).match.name == expected


@pytest.mark.parametrize("typed", ["Pandya", "Ashwin", "Sharma"])
def test_real_player_asks(loaded_names, typed):
    assert find_player(typed, loaded_names[0]).status == ASK


def test_real_players_with_the_same_complete_name(loaded_names):
    result = find_player("Harmeet Singh", loaded_names[0])
    assert result.match.matches == 27
    assert result.was_assumed is True


def test_real_team_names(loaded_names):
    teams = loaded_names[1]
    assert len(teams) == 15
    assert find_team("RCB", teams).match.name == "Royal Challengers Bengaluru"
    assert find_team("DC", teams).status == ASK
    assert find_team("DC", teams, 2010).match.name == "Deccan Chargers"


@pytest.mark.parametrize("row", read_csv_rows(NICKNAMES_FILE), ids=lambda row: row["nickname"])
def test_every_nickname_finds_its_player(loaded_names, row):
    """Also catches a wrong id in the CSV and a nickname that another player shares."""
    result = find_player(row["nickname"], loaded_names[0])
    assert (result.status, result.was_assumed) == (FOUND, False)
    assert result.match.player_id == row["player_id"]
    assert result.match.name == row["cricsheet_name"]


@pytest.mark.parametrize("typed, expected", [
    ("Mumbai", "Mumbai Indians"),
    ("Delhi", "Delhi Capitals"),
    ("Bangalore", "Royal Challengers Bengaluru"),
])
def test_place_with_one_team(loaded_names, typed, expected):
    assert find_team(typed, loaded_names[1]).match.name == expected


@pytest.mark.parametrize("typed, expected", [
    ("Hyderabad", ["Deccan Chargers", "Sunrisers Hyderabad"]),
    ("Gujarat", ["Gujarat Lions", "Gujarat Titans"]),
    ("Pune", ["Pune Warriors India", "Rising Pune Supergiant"]),
])
def test_place_with_two_teams_asks(loaded_names, typed, expected):
    result = find_team(typed, loaded_names[1])
    assert result.status == ASK
    assert [team.name for team in result.options] == expected
