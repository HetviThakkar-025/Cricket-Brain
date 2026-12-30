"""Create the Cricket Brain tables from db/schema.sql.

Usage:
    python -m ingest.apply_schema           create the tables (fails if they already exist)
    python -m ingest.apply_schema --reset   drop our tables first, then create them

--reset deletes all loaded data. It exists because the schema will change
while we build, and reloading the data is cheap.
"""

import sys

from ingest.db import connect, forget_saved_answers
from ingest.settings import PROJECT_ROOT

SCHEMA_FILE = PROJECT_ROOT / "db" / "schema.sql"

# Children before parents, so no drop is blocked by a foreign key.
OUR_TABLES = [
    "wicket_fielders",
    "wickets",
    "deliveries",
    "innings",
    "match_players",
    "matches",
    "source_files",
    "aliases",
    "players",
    "venues",
    "teams",
    "franchises",
]


def drop_our_tables(cursor):
    # The views read these tables, so they have to go first.
    cursor.execute("DROP SCHEMA IF EXISTS stats CASCADE")
    # The story text points to matches. Like the views it can be made again, so it is not in OUR_TABLES.
    cursor.execute("DROP TABLE IF EXISTS story_chunks")
    for table in OUR_TABLES:
        cursor.execute(f"DROP TABLE IF EXISTS {table}")


def main():
    reset = "--reset" in sys.argv
    schema_sql = SCHEMA_FILE.read_text(encoding="utf-8")

    # One transaction: either every table is created or none is.
    with connect() as connection:
        with connection.cursor() as cursor:
            if reset:
                drop_our_tables(cursor)
                print("Dropped existing tables and views. After loading, run ingest.apply_views and stories.load again.")
            cursor.execute(schema_sql)
        forget_saved_answers(connection)
    print(f"Created {len(OUR_TABLES)} tables from {SCHEMA_FILE.name}.")


if __name__ == "__main__":
    main()
