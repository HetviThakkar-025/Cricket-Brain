"""Create the tables for question counts and saved answers, and the login that can use only these (D-022, D-023).

Usage:
    python -m api.setup_limits
"""

from ingest.apply_views import create_user_if_missing, read_password, set_password
from ingest.db import LIMITS_USER, connect
from ingest.settings import PROJECT_ROOT

TABLE_FILES = ["limits.sql", "answers.sql"]


def create_limits(cursor):
    for name in TABLE_FILES:
        cursor.execute((PROJECT_ROOT / "db" / name).read_text(encoding="utf-8"))
    create_user_if_missing(cursor, LIMITS_USER)
    cursor.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON question_counts, saved_answers TO {LIMITS_USER}")
    cursor.execute(f"ALTER ROLE {LIMITS_USER} SET statement_timeout = '5s'")


def main():
    password = read_password("LIMITS_PASSWORD")
    if not password:
        raise SystemExit("Set LIMITS_PASSWORD in the settings file first.")
    with connect() as connection:
        with connection.cursor() as cursor:
            create_limits(cursor)
            set_password(cursor, LIMITS_USER, password)
        host = connection.info.host
    print(f"{LIMITS_USER} can count questions and save answers on {host}.")


if __name__ == "__main__":
    main()
