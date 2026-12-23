"""Check and run SQL written by the language model, with limits (D-010)."""

from dataclasses import dataclass

import psycopg

from ask.check_sql import check_sql
from ingest.db import connect_as_reader

TIMEOUT_SECONDS = 5
MAX_ROWS = 100


class QueryFailed(Exception):
    """Postgres refused or stopped the query. The message is sent to the model."""


@dataclass
class QueryResult:
    sql: str          # exactly what ran, to show the user
    columns: list
    rows: list
    was_cut: bool     # True when there were more than MAX_ROWS rows


def run_sql(sql_text):
    """Return a QueryResult, or raise SqlRejected or QueryFailed."""
    checked_sql = check_sql(sql_text)

    # A connection problem is not the model's fault, so it is not caught here.
    connection = connect_as_reader()
    try:
        connection.read_only = True
        connection.execute(f"SET LOCAL statement_timeout = '{TIMEOUT_SECONDS}s'")
        return fetch_limited(connection, checked_sql)
    except psycopg.errors.QueryCanceled:
        raise QueryFailed(f"The query took longer than {TIMEOUT_SECONDS} seconds. Write a simpler one.")
    except psycopg.Error as error:
        raise QueryFailed(error.diag.message_primary or str(error))
    finally:
        connection.close()


def fetch_limited(connection, checked_sql):
    """Read at most MAX_ROWS rows.

    Naming the cursor keeps the result inside Postgres until we ask for rows,
    so a query with a million rows does not fill our memory.
    """
    with connection.cursor(name="answer") as cursor:
        cursor.execute(checked_sql)
        # One extra row tells us whether the list was cut.
        rows = cursor.fetchmany(MAX_ROWS + 1)
        columns = [column.name for column in cursor.description]
    return QueryResult(checked_sql, columns, rows[:MAX_ROWS], len(rows) > MAX_ROWS)
