"""Add full player names (D-007 part 4) and nicknames (D-016) to the alias table.

Reads three seed files, so 'Virat Kohli' leads to V Kohli:
- player_full_names.csv, written by scripts/fetch_full_names.py
- player_name_corrections.csv, written by hand for names Wikidata lacks or has wrong.
  It is separate so that a new Wikidata lookup never overwrites it.
- player_nicknames.csv, a short hand-written list such as SKY for SA Yadav.

Run it after the match files are loaded, because aliases are only added for
players already in the database. Running it twice changes nothing.

Usage:
    python -m ingest.load_full_names
"""

from ingest.db import connect, forget_saved_answers
from ingest.seeds import SEED_DIR, read_csv_rows

FULL_NAMES_FILE = SEED_DIR / "player_full_names.csv"
CORRECTIONS_FILE = SEED_DIR / "player_name_corrections.csv"
NICKNAMES_FILE = SEED_DIR / "player_nicknames.csv"


def add_player_aliases(cursor, rows, name_column):
    """Insert one alias per row, read from name_column. Returns how many were new."""
    added = 0
    for row in rows:
        # Selecting from players skips anyone who is not loaded.
        cursor.execute(
            "INSERT INTO aliases (alias, entity_type, entity_id)"
            " SELECT %s, 'player', player_id FROM players WHERE player_id = %s"
            " ON CONFLICT DO NOTHING",
            (row[name_column], row["player_id"]),
        )
        added += cursor.rowcount
    return added


def main():
    full_name_rows = read_csv_rows(FULL_NAMES_FILE) + read_csv_rows(CORRECTIONS_FILE)
    nickname_rows = read_csv_rows(NICKNAMES_FILE)
    with connect() as connection:
        with connection.cursor() as cursor:
            added = add_player_aliases(cursor, full_name_rows, "full_name")
            added += add_player_aliases(cursor, nickname_rows, "nickname")
        forget_saved_answers(connection)
    print(f"Read {len(full_name_rows)} full names and {len(nickname_rows)} nicknames,"
          f" added {added} new aliases.")


if __name__ == "__main__":
    main()
