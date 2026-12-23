"""Tests for the loader, against the real database.

Every test runs inside one transaction that is rolled back at the end, so
nothing it writes is kept. Inside it, load_file's own transaction becomes a
savepoint, which rolls back in the same way.
"""

import json

import pytest

from ingest.db import connect
from ingest.load import load_file
from ingest.parse_match import MatchDataError
from tests.test_parse_match import make_match

MATCH_ID = 999999001
OLDER_MATCH_ID = 999999002

PEOPLE = {
    person_id: {"name": name, "unique_name": name, "key_cricinfo": ""}
    for person_id, name in [("p1", "A Bat"), ("p2", "A Two"), ("p3", "B Bowl"), ("p4", "B Field")]
}
VENUES = {"v1": {"name": "Register Ground"}}


@pytest.fixture
def connection():
    connection = connect()
    try:
        connection.execute("INSERT INTO franchises (name) VALUES ('Test Franchise')")
        connection.execute(
            "INSERT INTO teams (name, franchise_id) SELECT team, franchise_id"
            " FROM franchises, unnest(ARRAY['Team A', 'Team B']) AS team WHERE name = 'Test Franchise'"
        )
        yield connection
    finally:
        connection.rollback()
        connection.close()


def load(connection, folder, match_json, match_id=MATCH_ID, people=PEOPLE):
    path = folder / f"{match_id}.json"
    path.write_text(json.dumps(match_json), encoding="utf-8")
    return load_file(connection, path, people, VENUES)


def count(connection, table, match_id=MATCH_ID):
    return connection.execute(
        f"SELECT count(*) FROM {table} WHERE match_id = %s", (match_id,)
    ).fetchone()[0]


def venue_name(connection):
    return connection.execute("SELECT name FROM venues WHERE venue_id = 'v1'").fetchone()[0]


def test_new_match_fills_every_table(connection, tmp_path):
    status, _ = load(connection, tmp_path, make_match())
    assert status == "loaded"
    expected = {"source_files": 1, "matches": 1, "match_players": 4, "innings": 1,
                "deliveries": 13, "wickets": 1, "wicket_fielders": 1}
    for table, rows in expected.items():
        assert count(connection, table) == rows, table


def test_postgres_computes_the_generated_columns(connection, tmp_path):
    load(connection, tmp_path, make_match())
    # Row 1 is a four, row 2 a no-ball, row 3 a six on the free hit, row 4 a dot ball.
    rows = connection.execute(
        "SELECT is_legal_ball, is_four, is_six, is_dot_ball, is_free_hit, runs_charged_to_bowler"
        " FROM deliveries WHERE match_id = %s AND row_seq <= 4 ORDER BY row_seq", (MATCH_ID,)
    ).fetchall()
    assert rows == [
        (True, True, False, False, False, 4),
        (False, False, False, False, False, 1),
        (True, False, True, False, True, 6),
        (True, False, False, True, False, 0),
    ]


def test_unchanged_file_is_skipped(connection, tmp_path):
    load(connection, tmp_path, make_match())
    status, _ = load(connection, tmp_path, make_match())
    assert status == "skipped"
    assert count(connection, "deliveries") == 13


def test_changed_file_replaces_all_old_rows(connection, tmp_path):
    load(connection, tmp_path, make_match())
    corrected = make_match()
    del corrected["innings"][0]["overs"][1]  # 6 of the 13 balls
    status, _ = load(connection, tmp_path, corrected)
    assert status == "loaded"
    assert count(connection, "deliveries") == 7


def test_bad_correction_keeps_the_old_version(connection, tmp_path):
    load(connection, tmp_path, make_match())
    broken = make_match()
    broken["innings"][0]["overs"][0]["deliveries"][0]["runs"]["total"] = 99
    with pytest.raises(MatchDataError, match="runs.total"):
        load(connection, tmp_path, broken)
    assert count(connection, "deliveries") == 13


def test_failure_after_the_delete_is_rolled_back(connection, tmp_path):
    """The unknown player is found after the old rows are deleted, so they must come back."""
    load(connection, tmp_path, make_match())
    changed = make_match()
    changed["info"]["city"] = "Other Town"
    people_without_p4 = {key: value for key, value in PEOPLE.items() if key != "p4"}
    with pytest.raises(MatchDataError, match="p4"):
        load(connection, tmp_path, changed, people=people_without_p4)
    assert count(connection, "matches") == 1
    assert count(connection, "deliveries") == 13


def test_missing_key_blocks_the_match(connection, tmp_path):
    broken = make_match()
    del broken["info"]["teams"]
    with pytest.raises(MatchDataError, match="teams"):
        load(connection, tmp_path, broken)
    assert count(connection, "source_files") == 0


def test_venue_shows_its_most_recent_name_in_any_load_order(connection, tmp_path):
    older = make_match()
    older["info"]["dates"] = ["2010-04-01"]
    older["info"]["venue"] = "Old Ground"
    older["info"]["registry"]["venues"] = {"Old Ground": "v1"}

    load(connection, tmp_path, make_match())
    load(connection, tmp_path, older, match_id=OLDER_MATCH_ID)
    assert venue_name(connection) == "Big Ground"

    aliases = connection.execute(
        "SELECT alias FROM aliases WHERE entity_type = 'venue' AND entity_id = 'v1' ORDER BY alias"
    ).fetchall()
    assert aliases == [("Big Ground",), ("Old Ground",), ("Register Ground",)]


def test_umpires_are_not_saved_as_players(connection, tmp_path):
    load(connection, tmp_path, make_match())
    found = connection.execute("SELECT count(*) FROM players WHERE player_id = 'u1'").fetchone()[0]
    assert found == 0
