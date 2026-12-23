"""Checks on the whole database after a full load (D-007). Read-only.

Run these after `python -m ingest.load` and `python -m ingest.load_full_names`.
They fail if the load is incomplete.
"""

import pytest

from ingest.db import connect

GOLDEN_MATCH = 335982  # the first IPL match, KKR v RCB, 2008

# Known totals for the current data (docs/01-data-exploration.md).
# When new match files are added, these change: update them here.
EXPECTED_COUNTS = [
    ("matches", "SELECT count(*) FROM matches", 1243),
    ("matches with a winner", "SELECT count(*) FROM matches WHERE outcome_winner_id IS NOT NULL", 1218),
    ("matches with an eliminator", "SELECT count(*) FROM matches WHERE outcome_eliminator_id IS NOT NULL", 16),
    ("no-result matches", "SELECT count(*) FROM matches WHERE outcome_result = 'no result'", 9),
    ("venues", "SELECT count(*) FROM venues", 36),
    ("innings", "SELECT count(*) FROM innings", 2514),
    ("super-over innings", "SELECT count(*) FROM innings WHERE is_super_over", 34),
    ("deliveries", "SELECT count(*) FROM deliveries", 295732),
    ("super-over deliveries", "SELECT count(*) FROM deliveries WHERE is_super_over", 175),
    ("free hits", "SELECT count(*) FROM deliveries WHERE is_free_hit", 1168),
    ("non-boundary deliveries", "SELECT count(*) FROM deliveries WHERE non_boundary", 29),
    ("wickets", "SELECT count(*) FROM wickets", 14705),
    ("bowler wickets", "SELECT count(*) FROM wickets WHERE is_bowler_wicket", 13482),
]


@pytest.fixture(scope="module")
def connection():
    """One connection for the whole file, which Postgres itself keeps read-only."""
    connection = connect()
    connection.read_only = True
    yield connection
    connection.close()


def fetch_value(connection, sql, params=None):
    """Run a query that returns a single value."""
    return connection.execute(sql, params).fetchone()[0]


# --- Total counts -------------------------------------------------------------

@pytest.mark.parametrize("name, sql, expected", EXPECTED_COUNTS)
def test_total_count(connection, name, sql, expected):
    assert fetch_value(connection, sql) == expected, name


# --- Golden facts ---------------------------------------------------------------

def test_golden_match_innings_totals(connection):
    rows = connection.execute(
        "SELECT t.name, sum(d.runs_total)"
        " FROM deliveries d"
        " JOIN innings i ON i.match_id = d.match_id AND i.innings_no = d.innings_no"
        " JOIN teams t ON t.team_id = i.batting_team_id"
        " WHERE d.match_id = %s GROUP BY i.innings_no, t.name ORDER BY i.innings_no",
        (GOLDEN_MATCH,),
    ).fetchall()
    assert rows == [("Kolkata Knight Riders", 222), ("Royal Challengers Bangalore", 82)]


def test_golden_match_result(connection):
    row = connection.execute(
        "SELECT t.name, m.win_by_runs FROM matches m"
        " JOIN teams t ON t.team_id = m.outcome_winner_id WHERE m.match_id = %s",
        (GOLDEN_MATCH,),
    ).fetchone()
    assert row == ("Kolkata Knight Riders", 140)


def test_golden_match_run_out_is_not_credited_to_the_bowler(connection):
    """Three wickets fell while Ganguly bowled, but one was a run out."""
    row = connection.execute(
        "SELECT count(*), count(*) FILTER (WHERE w.is_bowler_wicket)"
        " FROM wickets w"
        " JOIN deliveries d ON d.match_id = w.match_id AND d.innings_no = w.innings_no"
        "  AND d.row_seq = w.row_seq"
        " JOIN players p ON p.player_id = d.bowler_id"
        " WHERE w.match_id = %s AND p.name = 'SC Ganguly'",
        (GOLDEN_MATCH,),
    ).fetchone()
    assert row == (3, 2)


@pytest.mark.parametrize("typed_name, cricsheet_name", [
    ("Virat Kohli", "V Kohli"),
    ("Lasith Malinga", "SL Malinga"),
    ("Dinesh Karthik", "KD Karthik"),
    # These three come from the hand-written corrections file.
    ("Digvesh Rathi", "DS Rathi"),
    ("Vipraj Nigam", "V Nigam"),
    ("Anukul Roy", "AS Roy"),
])
def test_full_name_finds_exactly_one_player(connection, typed_name, cricsheet_name):
    rows = connection.execute(
        "SELECT p.name FROM aliases a JOIN players p ON p.player_id = a.entity_id"
        " WHERE a.entity_type = 'player' AND a.alias = %s",
        (typed_name,),
    ).fetchall()
    assert rows == [(cricsheet_name,)]


# --- Consistency ------------------------------------------------------------------

def test_phase_is_empty_only_for_super_overs(connection):
    wrong_rows = fetch_value(
        connection, "SELECT count(*) FROM deliveries WHERE (phase IS NULL) != is_super_over"
    )
    assert wrong_rows == 0


def test_every_squad_list_has_exactly_the_two_match_teams(connection):
    wrong_matches = connection.execute(
        "SELECT m.match_id FROM matches m"
        " LEFT JOIN match_players mp ON mp.match_id = m.match_id"
        " GROUP BY m.match_id"
        " HAVING count(DISTINCT mp.team_id) != 2"
        "  OR bool_or(mp.team_id NOT IN (m.team1_id, m.team2_id))"
    ).fetchall()
    assert wrong_matches == []
