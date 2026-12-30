"""Copy the finished local database to the hosted one (D-014).

The normal loader sends many small commands per match. That is fine on one
computer but takes hours over the internet, so this sends everything at once
with PostgreSQL's own tools, pg_dump and pg_restore.

Reads the local settings from .env and the hosted ones from .env.neon.

Usage:
    python -m ingest.copy_to_host             copy into an empty database
    python -m ingest.copy_to_host --replace   delete our hosted tables first, then copy

Afterwards run ingest.apply_views with the hosted settings, for the views and
the two read-only users.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import psycopg

from ingest.apply_schema import OUR_TABLES, drop_our_tables
from ingest.db import choose_sslmode, forget_saved_answers
from ingest.settings import PROJECT_ROOT, REQUIRED_KEYS, parse_env_text

WINDOWS_TOOLS = Path("C:/Program Files/PostgreSQL/16/bin")


def read_settings(file_name):
    """The five connection settings from one file, or stop and say what is missing."""
    path = PROJECT_ROOT / file_name
    if not path.exists():
        raise SystemExit(f"{file_name} does not exist.")
    values = parse_env_text(path.read_text(encoding="utf-8"))
    missing = [key for key in REQUIRED_KEYS if not values.get(key)]
    if missing:
        raise SystemExit(f"Missing in {file_name}: {', '.join(missing)}")
    settings = {key: values[key] for key in REQUIRED_KEYS}
    settings["PGSSLMODE"] = choose_sslmode(settings["PGHOST"])
    return settings


def check_hosts(local, hosted):
    """Stop when the two files are mixed up, because --replace deletes tables."""
    if choose_sslmode(local["PGHOST"]) != "prefer":
        raise SystemExit(".env must point to the database on this computer.")
    if choose_sslmode(hosted["PGHOST"]) != "require":
        raise SystemExit(".env.neon must point to the hosted database, not to this computer.")


def find_tool(name):
    found = shutil.which(name) or shutil.which(str(WINDOWS_TOOLS / name))
    if not found:
        raise SystemExit(f"{name} was not found. It comes with PostgreSQL 16.")
    return found


def run_tool(command, settings):
    # The tools read the PG... variables, so no password appears in the command.
    result = subprocess.run(command, env={**os.environ, **settings})
    if result.returncode != 0:
        raise SystemExit(f"{Path(command[0]).stem} failed, so the copy is not complete.")


def connect_to_hosted(hosted):
    return psycopg.connect(
        host=hosted["PGHOST"], port=hosted["PGPORT"], dbname=hosted["PGDATABASE"],
        user=hosted["PGUSER"], password=hosted["PGPASSWORD"], sslmode=hosted["PGSSLMODE"],
    )


def prepare_hosted(hosted, replace):
    """Make sure our tables are not there yet."""
    with connect_to_hosted(hosted) as connection, connection.cursor() as cursor:
        if replace:
            drop_our_tables(cursor)
            return
        cursor.execute("SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY(%s)",
                       (OUR_TABLES,))
        if cursor.fetchone()[0] > 0:
            raise SystemExit("The hosted database already has our tables. Use --replace to delete and copy again.")


def main():
    local, hosted = read_settings(".env"), read_settings(".env.neon")
    check_hosts(local, hosted)
    dump_tool, restore_tool = find_tool("pg_dump"), find_tool("pg_restore")

    with tempfile.TemporaryDirectory() as folder:
        dump_file = str(Path(folder) / "cricket_brain.dump")
        # Only our tables. The owner and permissions of this computer do not exist on the host.
        tables = [f"--table=public.{table}" for table in OUR_TABLES]
        run_tool([dump_tool, "--format=custom", "--no-owner", "--no-privileges", *tables,
                  f"--file={dump_file}"], local)
        size_mb = Path(dump_file).stat().st_size / 1_000_000
        print(f"Saved the local tables ({size_mb:.0f} MB compressed). Copying to {hosted['PGHOST']} ...")

        prepare_hosted(hosted, "--replace" in sys.argv)
        # One transaction: either everything arrives or nothing does.
        run_tool([restore_tool, "--no-owner", "--no-privileges", "--single-transaction", "--exit-on-error",
                  f"--dbname={hosted['PGDATABASE']}", dump_file], hosted)
    with connect_to_hosted(hosted) as connection:
        forget_saved_answers(connection)
    print("Copied. Next: run ingest.apply_views with the hosted settings.")


if __name__ == "__main__":
    main()
