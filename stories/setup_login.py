"""Create the read-only login that the public server uses for story text (D-014).

It can read the two story tables and nothing else of ours. Run it after
stories.load and stories.embed_chunks, because it can only be given tables that exist.

Usage:
    python -m stories.setup_login
"""

from ingest.apply_views import create_user_if_missing, read_password, set_password
from ingest.db import STORIES_READER, connect

STORY_TABLES = ["story_chunks", "story_embeddings"]


def limit_stories_reader(cursor):
    """Let the user read the story tables. Returns the tables that do not exist yet."""
    missing = []
    for table in STORY_TABLES:
        if cursor.execute("SELECT to_regclass(%s)", [table]).fetchone()[0] is None:
            missing.append(table)
        else:
            cursor.execute(f"GRANT SELECT ON {table} TO {STORIES_READER}")
    cursor.execute(f"ALTER ROLE {STORIES_READER} SET default_transaction_read_only = on")
    cursor.execute(f"ALTER ROLE {STORIES_READER} SET statement_timeout = '10s'")
    return missing


def main():
    password = read_password("STORIES_PASSWORD")
    if not password:
        raise SystemExit("Set STORIES_PASSWORD in the settings file first.")
    with connect() as connection:
        with connection.cursor() as cursor:
            create_user_if_missing(cursor, STORIES_READER)
            missing = limit_stories_reader(cursor)
            set_password(cursor, STORIES_READER, password)
        host = connection.info.host
    print(f"{STORIES_READER} can read the story text on {host}.")
    if missing:
        print(f"Not there yet: {', '.join(missing)}. Run this again after creating them.")


if __name__ == "__main__":
    main()
