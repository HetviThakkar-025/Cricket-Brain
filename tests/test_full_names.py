"""Tests for the full-name lookup and the alias loader. None of them use the internet."""

import pytest

from ingest.db import connect
from ingest.load_full_names import add_player_aliases
from scripts.fetch_full_names import read_names


def wikidata_row(cricinfo_id, wikidata_id, name):
    return {
        "cricinfo_id": {"value": cricinfo_id},
        "person": {"value": f"http://www.wikidata.org/entity/{wikidata_id}"},
        "personLabel": {"value": name},
    }


def test_read_names_maps_cricinfo_id_to_name():
    assert read_names([wikidata_row("1", "Q1", "Full Name")]) == {"1": [("Q1", "Full Name")]}


def test_read_names_ignores_an_entry_without_a_name():
    """The label service returns the id itself when there is no name."""
    assert read_names([wikidata_row("1", "Q1", "Q1")]) == {}


def test_read_names_keeps_both_entries_for_one_player():
    rows = [wikidata_row("1", "Q1", "Name One"), wikidata_row("1", "Q2", "Name Two")]
    assert read_names(rows) == {"1": [("Q1", "Name One"), ("Q2", "Name Two")]}


@pytest.fixture
def cursor():
    """A cursor on the real database whose changes are always undone."""
    connection = connect()
    try:
        yield connection.cursor()
    finally:
        connection.rollback()
        connection.close()


def test_alias_is_added_once_and_only_for_loaded_players(cursor):
    cursor.execute("INSERT INTO players (player_id, name) VALUES ('test-p1', 'T Player')")
    rows = [
        {"player_id": "test-p1", "full_name": "Test Player"},
        {"player_id": "test-not-loaded", "full_name": "Nobody"},
    ]
    assert add_player_aliases(cursor, rows, "full_name") == 1
    assert add_player_aliases(cursor, rows, "full_name") == 0
    cursor.execute("SELECT alias FROM aliases WHERE entity_id LIKE 'test-%'")
    assert cursor.fetchall() == [("Test Player",)]
