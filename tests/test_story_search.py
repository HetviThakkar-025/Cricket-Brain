"""Saving and searching the story text (D-008). Needs `python -m stories.load` first.

Tests that write do so in a transaction that is rolled back.
"""

import psycopg
import pytest

from ingest.db import connect, connect_for_stories
from stories.load import load_stories, make_chunk_id
from stories.search import search_keywords
from stories.write_text import Chunk

FINAL_2019 = 1181768
MALINGA = "SL Malinga"


@pytest.fixture
def connection():
    connection = connect()
    yield connection
    connection.rollback()
    connection.close()


def fetch_value(connection, sql, params=None):
    return connection.execute(sql, params).fetchone()[0]


# --- Saving -------------------------------------------------------------------

def test_chunk_ids():
    assert make_chunk_id(Chunk(7, "match summary", "", "")) == "7-summary"
    assert make_chunk_id(Chunk(7, "phase", "", "", 3, "super over")) == "7-3-super-over"


def test_every_match_has_one_summary(connection):
    matches = fetch_value(connection, "SELECT count(*) FROM matches")
    assert fetch_value(connection, "SELECT count(*) FROM story_chunks WHERE innings_no IS NULL") == matches
    assert fetch_value(connection, "SELECT count(*) FROM story_chunks") == 8589  # for the current data


def test_loading_again_adds_nothing(connection):
    before = fetch_value(connection, "SELECT count(*) FROM story_chunks")
    assert load_stories(connection, [FINAL_2019]) == (1, 7)
    assert fetch_value(connection, "SELECT count(*) FROM story_chunks") == before


def test_loading_again_replaces_old_text(connection):
    connection.execute("UPDATE story_chunks SET text = 'old' WHERE match_id = %s", [FINAL_2019])
    load_stories(connection, [FINAL_2019])
    assert fetch_value(connection, "SELECT count(*) FROM story_chunks WHERE text = 'old'") == 0


def test_unknown_match_stops_the_load(connection):
    with pytest.raises(SystemExit, match="Not in the database: 1"):
        load_stories(connection, [1])


def test_deleting_a_match_deletes_its_text(connection):
    connection.execute("DELETE FROM matches WHERE match_id = %s", [FINAL_2019])
    assert fetch_value(connection, "SELECT count(*) FROM story_chunks WHERE match_id = %s", [FINAL_2019]) == 0


# --- Labels -------------------------------------------------------------------

def test_labels_of_the_final(connection):
    row = connection.execute("SELECT season, stage, innings_no, phase, franchises FROM story_chunks"
                             " WHERE chunk_id = %s", [f"{FINAL_2019}-2-death"]).fetchone()
    assert row == (2019, "Final", 2, "death", ["Mumbai Indians", "Chennai Super Kings"])


def test_players_are_only_those_who_took_part(connection):
    sql = ("SELECT p.player_id = ANY(s.player_ids) FROM story_chunks s, players p"
           " WHERE s.chunk_id = %s AND p.name = %s")
    assert fetch_value(connection, sql, [f"{FINAL_2019}-2-death", MALINGA]) is True
    assert fetch_value(connection, sql, [f"{FINAL_2019}-1-death", MALINGA]) is False  # his own team batted
    assert fetch_value(connection, sql, [f"{FINAL_2019}-summary", MALINGA]) is True


# --- Searching ----------------------------------------------------------------

def found_ids(connection, question, **labels):
    return [chunk["chunk_id"] for chunk in search_keywords(connection, question, **labels)]


@pytest.mark.parametrize("question", ["Malinga last over", "Lasith Malinga in the last over"])
def test_last_over_of_the_final(connection, question):
    assert found_ids(connection, question, season=2019, stage="Final")[0] == f"{FINAL_2019}-2-death"


def test_stage_keeps_the_elimination_final_out(connection):
    found = search_keywords(connection, "Who won the 2016 final?", season=2016, stage="Final")
    assert {chunk["match_id"] for chunk in found} == {981019}


def test_phase_finds_real_super_overs(connection):
    found = found_ids(connection, "super over Rabada", phase="super over")
    assert found and all(chunk_id.endswith("super-over") for chunk_id in found)


def test_current_team_name_finds_the_old_name(connection):
    found = search_keywords(connection, "Gayle sixes", season=2013, team="Royal Challengers Bengaluru")
    assert found and all("Royal Challengers Bangalore" in chunk["title"] for chunk in found)


@pytest.mark.parametrize("question", ["", "the of", "zzzz", "Malinga's & | ! (over"])
def test_strange_questions_do_not_fail(connection, question):
    search_keywords(connection, question)


# --- The login of the public server -------------------------------------------

@pytest.fixture
def stories_reader():
    """Not read-only, so permissions are tested alone."""
    connection = connect_for_stories()
    connection.read_only = False
    yield connection
    connection.rollback()
    connection.close()


def test_stories_reader_can_search(stories_reader):
    assert found_ids(stories_reader, "Malinga last over", season=2019, stage="Final")[0] == f"{FINAL_2019}-2-death"


@pytest.mark.parametrize("sql", [
    "SELECT * FROM players",
    "SELECT raw FROM source_files",
    "SELECT * FROM stats.balls",
    "UPDATE story_chunks SET text = 'x'",
    "DELETE FROM story_chunks",
    "CREATE TABLE public.mine (x int)",
])
def test_stories_reader_is_refused_everything_else(stories_reader, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        stories_reader.execute(sql)
