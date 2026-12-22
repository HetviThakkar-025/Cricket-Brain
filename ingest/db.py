"""Open a connection to the Cricket Brain database."""

import psycopg

from ingest.settings import load_db_settings


def connect():
    """Return a new psycopg connection using the settings from .env."""
    settings = load_db_settings()
    return psycopg.connect(
        host=settings["PGHOST"],
        port=settings["PGPORT"],
        dbname=settings["PGDATABASE"],
        user=settings["PGUSER"],
        password=settings["PGPASSWORD"],
    )
