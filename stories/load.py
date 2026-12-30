"""Write the story text of the loaded matches into the story_chunks table (D-008).

The old text of a match is deleted and the new text saved in one transaction,
so running this again changes nothing and a crash leaves the old text in place.

Usage:
    python -m stories.load                   every match
    python -m stories.load 1181768 335982    only these matches

Run it again after ingest.load: a match that is loaded again loses its text.
"""

import sys

from ingest.db import connect, forget_saved_answers
from ingest.settings import PROJECT_ROOT
from stories.read_match import read_matches
from stories.write_text import write_chunks

TABLE_FILE = PROJECT_ROOT / "db" / "stories.sql"
BALL_DATA = "ball data"
COLUMNS = ["chunk_id", "source", "match_id", "season", "stage", "innings_no", "phase",
           "franchises", "player_ids", "title", "text", "other_names"]


def make_chunk_id(chunk):
    """For example 1181768-summary or 1181768-2-death."""
    if chunk.innings_no is None:
        return f"{chunk.match_id}-summary"
    return f"{chunk.match_id}-{chunk.innings_no}-{chunk.phase.replace(' ', '-')}"


def read_other_names(connection):
    """Every other name we know: {player id: [names]} and {franchise name: [names]}."""
    players, franchises = {}, {}
    for player_id, alias in connection.execute(
            "SELECT entity_id, alias FROM aliases WHERE entity_type = 'player' ORDER BY alias"):
        players.setdefault(player_id, []).append(alias)
    for name, alias in connection.execute(
            "SELECT f.name, a.alias FROM aliases a JOIN franchises f ON f.franchise_id::text = a.entity_id"
            " WHERE a.entity_type = 'franchise' ORDER BY a.alias"):
        franchises.setdefault(name, []).append(alias)
    return players, franchises


def make_row(chunk, match, player_names, franchise_names):
    """One table row: the text with its labels, in the order of COLUMNS."""
    franchises = [match["franchise1"], match["franchise2"]]
    other_names = []
    for franchise in franchises:
        other_names += [franchise] + franchise_names.get(franchise, [])
    for player_id in chunk.player_ids:
        other_names += player_names.get(player_id, [])
    return [make_chunk_id(chunk), BALL_DATA, chunk.match_id, match["season"], match["stage"],
            chunk.innings_no, chunk.phase, franchises, chunk.player_ids, chunk.title, chunk.text,
            ", ".join(other_names)]


def save_rows(connection, match_ids, rows):
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM story_chunks WHERE source = %s AND match_id = ANY(%s)", (BALL_DATA, match_ids))
        # COPY sends all rows in one go, which matters for a hosted database.
        with cursor.copy(f"COPY story_chunks ({', '.join(COLUMNS)}) FROM STDIN") as copy:
            for row in rows:
                copy.write_row(row)


def find_match_ids(connection, wanted):
    """{season: [match ids]} for the wanted matches, or for all when none are named."""
    seasons = {}
    for season, match_id in connection.execute("SELECT season_year, match_id FROM matches ORDER BY 1, 2"):
        if not wanted or match_id in wanted:
            seasons.setdefault(season, []).append(match_id)
    return seasons


def load_stories(connection, wanted=()):
    """Write and save the text. Returns the number of matches and of chunks."""
    connection.execute(TABLE_FILE.read_text(encoding="utf-8"))
    seasons = find_match_ids(connection, set(wanted))
    match_ids = [match_id for ids in seasons.values() for match_id in ids]
    missing = set(wanted) - set(match_ids)
    if missing:
        raise SystemExit(f"Not in the database: {', '.join(map(str, sorted(missing)))}")

    player_names, franchise_names = read_other_names(connection)
    rows = []
    # One season at a time keeps the ball rows in memory small.
    for season_ids in seasons.values():
        for match, innings_list in read_matches(connection, season_ids):
            for chunk in write_chunks(match, innings_list):
                rows.append(make_row(chunk, match, player_names, franchise_names))
    save_rows(connection, match_ids, rows)
    forget_saved_answers(connection)
    return len(match_ids), len(rows)


def main():
    if not all(argument.isdigit() for argument in sys.argv[1:]):
        raise SystemExit("Give match ids only, for example: python -m stories.load 1181768")
    with connect() as connection:
        matches, chunks = load_stories(connection, [int(argument) for argument in sys.argv[1:]])
        host = connection.info.host
    print(f"Saved {chunks} pieces of text for {matches} matches on {host}.")


if __name__ == "__main__":
    main()
