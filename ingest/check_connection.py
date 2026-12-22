"""Check that Python can reach the database, and list the tables it holds.

Usage:
    python -m ingest.check_connection
"""

from ingest.db import connect


def main():
    with connect() as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database(), version()")
            database_name, version = cursor.fetchone()
            print(f"Connected to database '{database_name}'.")
            print(version.split(",")[0])

            cursor.execute(
                "SELECT table_name FROM information_schema.tables"
                " WHERE table_schema = 'public' ORDER BY table_name"
            )
            tables = [row[0] for row in cursor.fetchall()]
            print(f"Tables ({len(tables)}): {', '.join(tables) if tables else 'none yet'}")


if __name__ == "__main__":
    main()
