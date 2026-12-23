"""Add full player names to the alias table (D-007 part 4).

Reads two seed files, so 'Virat Kohli' leads to V Kohli:
- player_full_names.csv, written by scripts/fetch_full_names.py
- player_name_corrections.csv, written by hand for names Wikidata lacks or has wrong.
  It is separate so that a new Wikidata lookup never overwrites it.

Run it after the match files are loaded, because aliases are only added for
players already in the database. Running it twice changes nothing.

Usage:
    python -m ingest.load_full_names
"""

from ingest.db import connect
from ingest.seeds import SEED_DIR, read_csv_rows

FULL_NAMES_FILE = SEED_DIR / "player_full_names.csv"
CORRECTIONS_FILE = SEED_DIR / "player_name_corrections.csv"


def add_full_name_aliases(cursor, rows):
    """Insert one alias per row. Returns how many were new."""
    added = 0
    for row in rows:
        # Selecting from players skips anyone who is not loaded.
        cursor.execute(
            "INSERT INTO aliases (alias, entity_type, entity_id)"
            " SELECT %s, 'player', player_id FROM players WHERE player_id = %s"
            " ON CONFLICT DO NOTHING",
            (row["full_name"], row["player_id"]),
        )
        added += cursor.rowcount
    return added


def main():
    rows = read_csv_rows(FULL_NAMES_FILE) + read_csv_rows(CORRECTIONS_FILE)
    with connect() as connection:
        with connection.cursor() as cursor:
            added = add_full_name_aliases(cursor, rows)
    print(f"Read {len(rows)} full names, added {added} new aliases.")


if __name__ == "__main__":
    main()
