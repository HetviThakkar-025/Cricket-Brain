"""Tests for the query runner, logging in as cricket_reader on the loaded database."""

import time

import psycopg
import pytest

from ask import run_sql as runner
from ask.check_sql import SqlRejected
from ask.run_sql import MAX_ROWS, QueryFailed, run_sql
from ingest.db import READER, connect_as_reader


def test_a_real_question():
    result = run_sql(
        "SELECT count(*) AS sixes FROM balls"
        " WHERE batter = 'RK Singh' AND season = 2023 AND phase = 'death' AND is_six"
    )
    assert result.columns == ["sixes"]
    assert result.rows == [(22,)]
    assert result.was_cut is False


def test_long_result_is_cut_and_keeps_its_order():
    result = run_sql("SELECT runs FROM batting_innings ORDER BY runs DESC")
    assert len(result.rows) == MAX_ROWS
    assert result.was_cut is True
    assert result.rows[0] == (175,)


def test_exactly_the_limit_is_not_called_cut():
    result = run_sql(f"SELECT match_id FROM matches LIMIT {MAX_ROWS}")
    assert len(result.rows) == MAX_ROWS
    assert result.was_cut is False


def test_no_rows_is_a_normal_result():
    result = run_sql("SELECT match_id FROM matches WHERE season = 1990")
    assert result.rows == []


def test_percent_sign_is_not_treated_as_a_parameter():
    assert run_sql("SELECT count(*) FROM matches WHERE venue LIKE '%Eden%'").rows[0][0] > 0


def test_database_error_message_helps_the_model():
    with pytest.raises(QueryFailed, match='column "sixes_hit" does not exist'):
        run_sql("SELECT sixes_hit FROM balls")


def test_slow_query_is_stopped(monkeypatch):
    monkeypatch.setattr(runner, "TIMEOUT_SECONDS", 1)
    start = time.monotonic()
    with pytest.raises(QueryFailed, match="longer than 1 seconds"):
        # A believable mistake: joining on season alone pairs every ball with thousands of others.
        run_sql("SELECT a.batter, count(*) FROM balls a JOIN balls b ON a.season = b.season GROUP BY a.batter")
    assert time.monotonic() - start < 3


def test_rejected_sql_never_reaches_the_database(monkeypatch):
    def fail():
        raise AssertionError("connected to the database")
    monkeypatch.setattr(runner, "connect_as_reader", fail)
    with pytest.raises(SqlRejected):
        run_sql("DELETE FROM balls")


def test_database_refuses_even_without_the_checker(monkeypatch):
    """If the checker had a gap, the reader user must still be stopped."""
    monkeypatch.setattr(runner, "check_sql", lambda sql: sql)
    with pytest.raises(QueryFailed, match="permission denied"):
        run_sql("SELECT * FROM public.source_files")


def test_reader_login_is_read_only():
    connection = connect_as_reader()
    try:
        assert connection.execute("SELECT current_user").fetchone() == (READER,)
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            connection.execute("CREATE TEMP TABLE mine (x int)")
    finally:
        connection.close()
