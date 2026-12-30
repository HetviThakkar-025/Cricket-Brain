"""Open connections to the Cricket Brain database."""

import psycopg

from ingest.settings import LIMITS_KEYS, NAMES_KEYS, READER_KEYS, STORIES_KEYS, load_db_settings

READER = "cricket_reader"
NAMES_READER = "cricket_names"
STORIES_READER = "cricket_stories"
LIMITS_USER = "cricket_limits"


def choose_sslmode(host):
    """Passwords and data must be encrypted on the way to a hosted database."""
    if host in ("localhost", "127.0.0.1"):
        return "prefer"
    return "require"


def connect():
    """Return a new psycopg connection using the settings from .env."""
    settings = load_db_settings()
    return psycopg.connect(
        host=settings["PGHOST"],
        port=settings["PGPORT"],
        sslmode=choose_sslmode(settings["PGHOST"]),
        dbname=settings["PGDATABASE"],
        user=settings["PGUSER"],
        password=settings["PGPASSWORD"],
    )


def connect_as_reader():
    """Return a connection for SQL written by the language model (D-010).

    It logs in as the user that can only read the stats views.
    """
    settings = load_db_settings(READER_KEYS)
    return psycopg.connect(
        host=settings["PGHOST"],
        port=settings["PGPORT"],
        sslmode=choose_sslmode(settings["PGHOST"]),
        dbname=settings["PGDATABASE"],
        user=READER,
        password=settings["READER_PASSWORD"],
    )


def connect_for_names():
    """Return a connection for looking up player and team names (D-014).

    It logs in as the user that can only read the name tables, so the public
    server does not need the main login.
    """
    settings = load_db_settings(NAMES_KEYS)
    return psycopg.connect(
        host=settings["PGHOST"],
        port=settings["PGPORT"],
        sslmode=choose_sslmode(settings["PGHOST"]),
        dbname=settings["PGDATABASE"],
        user=NAMES_READER,
        password=settings["NAMES_PASSWORD"],
    )


def connect_for_stories():
    """Return a connection for searching the story text. This login can read nothing else."""
    settings = load_db_settings(STORIES_KEYS)
    return psycopg.connect(
        host=settings["PGHOST"],
        port=settings["PGPORT"],
        sslmode=choose_sslmode(settings["PGHOST"]),
        dbname=settings["PGDATABASE"],
        user=STORIES_READER,
        password=settings["STORIES_PASSWORD"],
    )


def connect_for_limits():
    """Return a connection for counting questions (D-022). This login can use only that table."""
    settings = load_db_settings(LIMITS_KEYS)
    return psycopg.connect(
        host=settings["PGHOST"],
        port=settings["PGPORT"],
        sslmode=choose_sslmode(settings["PGHOST"]),
        dbname=settings["PGDATABASE"],
        user=LIMITS_USER,
        password=settings["LIMITS_PASSWORD"],
    )


def forget_saved_answers(connection):
    """Delete the saved answers, because they may not fit the new data (D-023).

    Call it in the same transaction as the change. The table is missing on a
    computer that never ran api.setup_limits.
    """
    if connection.execute("SELECT to_regclass('public.saved_answers')").fetchone()[0] is not None:
        connection.execute("DELETE FROM public.saved_answers")
