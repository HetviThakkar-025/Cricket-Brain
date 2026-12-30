"""Create the table that counts questions, and the login that can use only this table (D-022).

Usage:
    python -m api.setup_limits
"""

from ingest.apply_views import create_user_if_missing, read_password, set_password
from ingest.db import LIMITS_USER, connect
from ingest.settings import PROJECT_ROOT

TABLE_FILE = PROJECT_ROOT / "db" / "limits.sql"


def create_limits(cursor):
    cursor.execute(TABLE_FILE.read_text(encoding="utf-8"))
    create_user_if_missing(cursor, LIMITS_USER)
    cursor.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON question_counts TO {LIMITS_USER}")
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
    print(f"{LIMITS_USER} can count questions on {host}.")


if __name__ == "__main__":
    main()
