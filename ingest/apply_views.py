"""Create the views, the functions and the two read-only users (D-010, D-014).

Safe to run again at any time: it rebuilds the views and touches no data.

Usage:
    python -m ingest.apply_views
"""

import os

from psycopg import errors, sql

from ingest.db import NAMES_READER, READER, connect, forget_saved_answers
from ingest.settings import ENV_FILE, PROJECT_ROOT, parse_env_text

VIEWS_FILE = PROJECT_ROOT / "db" / "views.sql"

# What the name lookup reads. match_players gives the number of matches per player.
NAME_TABLES = "players, aliases, match_players, franchises"


def create_user_if_missing(cursor, user):
    cursor.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (user,))
    if cursor.fetchone() is None:
        # With no password set, Postgres refuses every login as this user.
        cursor.execute(f"CREATE ROLE {user} LOGIN")


def limit_reader(cursor):
    """Let the reader use the stats schema and nothing else of ours."""
    cursor.execute(f"GRANT USAGE ON SCHEMA stats TO {READER}")
    cursor.execute(f"GRANT SELECT ON ALL TABLES IN SCHEMA stats TO {READER}")
    # Defaults for every login. The query runner will set the first two again itself.
    cursor.execute(f"ALTER ROLE {READER} SET default_transaction_read_only = on")
    cursor.execute(f"ALTER ROLE {READER} SET statement_timeout = '5s'")
    cursor.execute(f"ALTER ROLE {READER} SET search_path = stats")
    # A badly written join can spill hundreds of MB to disk and overrun the timeout
    # while Postgres cleans up. This and limit_temp_files keep it small.
    cursor.execute(f"ALTER ROLE {READER} SET max_parallel_workers_per_gather = 0")


def limit_temp_files(cursor):
    """Return False when the server refuses: only a superuser may set this, and hosts keep that role."""
    try:
        # The inner transaction keeps a refusal from undoing the rest of the work.
        with cursor.connection.transaction():
            # Normal queries need about 60MB.
            cursor.execute(f"ALTER ROLE {READER} SET temp_file_limit = '256MB'")
    except errors.InsufficientPrivilege:
        return False
    return True


def limit_names_reader(cursor):
    """Let the names user read the name tables and nothing else of ours."""
    cursor.execute(f"GRANT SELECT ON {NAME_TABLES} TO {NAMES_READER}")
    cursor.execute(f"ALTER ROLE {NAMES_READER} SET default_transaction_read_only = on")


def read_password(key):
    """The password from the environment or .env, or None if it is not set yet."""
    file_values = {}
    if ENV_FILE.exists():
        file_values = parse_env_text(ENV_FILE.read_text(encoding="utf-8"))
    return os.environ.get(key) or file_values.get(key)


def set_password(cursor, user, password):
    # ALTER ROLE does not accept parameters, so psycopg quotes the value safely.
    cursor.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(user), sql.Literal(password)))


def main():
    passwords = {READER: read_password("READER_PASSWORD"), NAMES_READER: read_password("NAMES_PASSWORD")}
    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute(VIEWS_FILE.read_text(encoding="utf-8"))
            for user in passwords:
                create_user_if_missing(cursor, user)
            limit_reader(cursor)
            has_temp_limit = limit_temp_files(cursor)
            limit_names_reader(cursor)
            for user, password in passwords.items():
                if password:
                    set_password(cursor, user, password)
        forget_saved_answers(connection)

    print(f"Created the stats views and functions, readable by {READER}. {NAMES_READER} can read the name tables.")
    if not has_temp_limit:
        print("Warning: this server does not allow temp_file_limit. Only the timeout stops runaway queries.")
    for user, password in passwords.items():
        if not password:
            print(f"No password found for {user}: set READER_PASSWORD and NAMES_PASSWORD in .env and run this again.")


if __name__ == "__main__":
    main()
