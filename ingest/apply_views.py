"""Create the views, the functions and the read-only user from D-010.

Safe to run again at any time: it rebuilds the views and touches no data.

Usage:
    python -m ingest.apply_views
"""

import os

from psycopg import sql

from ingest.db import READER, connect
from ingest.settings import ENV_FILE, PROJECT_ROOT, parse_env_text

VIEWS_FILE = PROJECT_ROOT / "db" / "views.sql"


def create_reader_if_missing(cursor):
    cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (READER,))
    if cursor.fetchone() is None:
        # With no password set, Postgres refuses every login as this user.
        cursor.execute(f"CREATE ROLE {READER} LOGIN")


def limit_reader(cursor):
    """Let the reader use the stats schema and nothing else of ours."""
    cursor.execute(f"GRANT USAGE ON SCHEMA stats TO {READER}")
    cursor.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA stats TO {READER}")
    # Defaults for every login. The query runner will set the first two again itself.
    cursor.execute(f"ALTER ROLE {READER} SET default_transaction_read_only = on")
    cursor.execute(f"ALTER ROLE {READER} SET statement_timeout = '5s'")
    cursor.execute(f"ALTER ROLE {READER} SET search_path = stats")
    # A badly written join can spill hundreds of MB to disk and overrun the timeout
    # while Postgres cleans up. These two keep it small; normal queries need about 60MB.
    cursor.execute(f"ALTER ROLE {READER} SET temp_file_limit = '256MB'")
    cursor.execute(f"ALTER ROLE {READER} SET max_parallel_workers_per_gather = 0")


def read_reader_password():
    """The password from the environment or .env, or None if it is not set yet."""
    file_values = {}
    if ENV_FILE.exists():
        file_values = parse_env_text(ENV_FILE.read_text(encoding="utf-8"))
    return os.environ.get("READER_PASSWORD") or file_values.get("READER_PASSWORD")


def set_reader_password(cursor, password):
    # ALTER ROLE does not accept parameters, so psycopg quotes the value safely.
    cursor.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(READER), sql.Literal(password)))


def main():
    password = read_reader_password()
    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(VIEWS_FILE.read_text(encoding="utf-8"))
            create_reader_if_missing(cursor)
            limit_reader(cursor)
            if password:
                set_reader_password(cursor, password)

    print(f"Created the stats views and functions, readable by {READER}.")
    if not password:
        print(f"{READER} cannot log in yet: add READER_PASSWORD to .env and run this again.")


if __name__ == "__main__":
    main()
