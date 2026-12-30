"""Tests for the daily question limits (D-022).

The table and login are made inside a transaction that is undone, so nothing
stays in the database and no LIMITS_PASSWORD is needed.
"""

from datetime import date, timedelta
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient

from api import app as api
from api import limits
from api.cache import AnswerCache
from api.limits import (
    QUESTIONS_PER_SITE, QUESTIONS_PER_VISITOR, SITE, LimitReached, count_question, get_visitor_address, hash_visitor,
)
from api.setup_limits import create_limits
from ingest.db import LIMITS_USER, READER, connect
from tests.test_api import INNINGS_SQL, pandya_options, use_model

# Far in the future, so real counts on this computer never mix with the tests.
TODAY = date(2999, 1, 1)
SALT = "test salt"


# --- Visitors -----------------------------------------------------------------

def test_hash_hides_the_address_and_needs_the_salt():
    hashed = hash_visitor("203.0.113.7", TODAY, SALT)
    assert "203.0.113.7" not in hashed
    assert hashed == hash_visitor("203.0.113.7", TODAY, SALT)
    assert hashed != hash_visitor("203.0.113.8", TODAY, SALT)
    assert hashed != hash_visitor("203.0.113.7", TODAY, "another salt")


def test_hash_changes_every_day():
    tomorrow = TODAY + timedelta(days=1)
    assert hash_visitor("203.0.113.7", TODAY, SALT) != hash_visitor("203.0.113.7", tomorrow, SALT)


def test_ipv6_block_is_one_visitor():
    first = hash_visitor("2001:db8:1:2::1", TODAY, SALT)
    assert first == hash_visitor("2001:db8:1:2:ffff::9", TODAY, SALT)
    assert first != hash_visitor("2001:db8:1:3::1", TODAY, SALT)


def test_ipv4_written_as_ipv6_is_the_same_visitor():
    assert hash_visitor("::ffff:203.0.113.7", TODAY, SALT) == hash_visitor("203.0.113.7", TODAY, SALT)
    assert hash_visitor("::ffff:203.0.113.7", TODAY, SALT) != hash_visitor("::ffff:203.0.113.8", TODAY, SALT)


def test_address_comes_from_the_header_of_the_host():
    client = SimpleNamespace(host="10.0.0.1")
    behind_vercel = SimpleNamespace(headers={"x-forwarded-for": "203.0.113.7"}, client=client)
    direct = SimpleNamespace(headers={}, client=client)
    assert get_visitor_address(behind_vercel) == "203.0.113.7"
    assert get_visitor_address(direct) == "10.0.0.1"


# --- Counting -----------------------------------------------------------------

@pytest.fixture
def connection():
    """A connection with the rights of the limits login. Everything is undone afterwards."""
    connection = connect()
    try:
        create_limits(connection.cursor())
        connection.execute(f"SET ROLE {LIMITS_USER}")
        yield connection
    finally:
        connection.rollback()
        connection.close()


def saved_count(connection, counted_for, day=TODAY):
    row = connection.execute("SELECT questions FROM question_counts WHERE day = %s AND counted_for = %s",
                             [day, counted_for]).fetchone()
    return row[0] if row else 0


def test_visitor_is_stopped_after_the_last_allowed_question(connection):
    for _ in range(QUESTIONS_PER_VISITOR):
        count_question(connection, "visitor", TODAY)
    with pytest.raises(LimitReached, match=f"today's {QUESTIONS_PER_VISITOR} new questions"):
        count_question(connection, "visitor", TODAY)
    # The refused question is not counted for the site either.
    assert saved_count(connection, SITE) == QUESTIONS_PER_VISITOR
    count_question(connection, "someone else", TODAY)


def test_site_is_stopped_after_the_last_allowed_question(connection):
    for number in range(QUESTIONS_PER_SITE):
        count_question(connection, f"visitor {number}", TODAY)
    with pytest.raises(LimitReached, match="The site has reached its limit"):
        count_question(connection, "new visitor", TODAY)
    assert saved_count(connection, "new visitor") == 0
    assert saved_count(connection, SITE) == QUESTIONS_PER_SITE


def test_new_day_starts_at_zero_and_deletes_the_old_day(connection):
    for _ in range(QUESTIONS_PER_VISITOR):
        count_question(connection, "visitor", TODAY)
    tomorrow = TODAY + timedelta(days=1)
    count_question(connection, "visitor", tomorrow)
    assert saved_count(connection, "visitor", tomorrow) == 1
    assert saved_count(connection, "visitor", TODAY) == 0


@pytest.mark.parametrize("sql", [
    "SELECT * FROM players",
    "SELECT * FROM stats.balls",
    "SELECT raw FROM source_files",
    "DROP TABLE question_counts",
])
def test_limits_login_is_refused_everything_else(connection, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        connection.execute(sql)


@pytest.mark.parametrize("table", ["question_counts", "saved_answers"])
def test_login_for_the_models_sql_cannot_see_our_tables(connection, table):
    connection.execute("RESET ROLE")
    connection.execute(f"SET ROLE {READER}")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        connection.execute(f"SELECT * FROM public.{table}")


# --- The API ------------------------------------------------------------------

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(api, "waiting_replies", AnswerCache(10))
    with TestClient(api.app) as test_client:
        api.app.state.stories_on = False
        api.app.state.limits_on = True
        api.app.state.answers = AnswerCache(10)
        yield test_client


@pytest.fixture
def counted(monkeypatch):
    """Count in a list instead of the database."""
    requests = []
    monkeypatch.setattr(api, "count_request", requests.append)
    return requests


def test_saved_answer_is_free(client, monkeypatch, counted):
    use_model(monkeypatch, "SELECT count(*) AS n FROM matches")
    for _ in range(3):
        assert client.post("/ask", json={"question": "How many matches?"}).json()["status"] == "answered"
    assert len(counted) == 1


def test_name_choice_is_free(client, monkeypatch, counted):
    use_model(monkeypatch, INNINGS_SQL, "Pandya")
    key = pandya_options(client)[0]["key"]
    body = {"question": "How many innings for Pandya?", "choices": {"Pandya": key}}
    assert client.post("/ask", json=body).json()["status"] == "answered"
    assert len(counted) == 1


def test_corrected_retry_counts_once(client, monkeypatch, counted):
    calls = use_model(monkeypatch, "SELECT oops FROM matches")
    client.post("/ask", json={"question": "How many matches?"})
    assert len(calls) == 2
    assert len(counted) == 1


def test_over_the_limit_gets_429_and_never_reaches_the_model(client, monkeypatch):
    calls = use_model(monkeypatch, "SELECT count(*) AS n FROM matches")

    def refuse(request):
        raise LimitReached(limits.VISITOR_MESSAGE)

    monkeypatch.setattr(api, "count_request", refuse)
    response = client.post("/ask", json={"question": "How many matches?"})
    assert response.status_code == 429
    assert response.json()["status"] == "limit_reached"
    assert response.json()["message"] == limits.VISITOR_MESSAGE
    assert calls == []


def test_question_is_refused_when_the_counter_is_down(client, monkeypatch):
    calls = use_model(monkeypatch, "SELECT count(*) AS n FROM matches")

    def fail(request):
        raise psycopg.OperationalError("secret host name")

    monkeypatch.setattr(api, "count_request", fail)
    response = client.post("/ask", json={"question": "How many matches?"})
    assert response.status_code == 503
    assert "secret" not in response.text
    assert calls == []


@pytest.mark.parametrize("missing", ["LIMITS_PASSWORD", "LIMITS_SALT"])
def test_limits_need_both_settings(monkeypatch, missing):
    settings = {"PGHOST": "h", "PGPORT": "1", "PGDATABASE": "d", "LIMITS_PASSWORD": "p", "LIMITS_SALT": "s"}
    monkeypatch.setattr("ingest.settings.ENV_FILE", SimpleNamespace(exists=lambda: False))
    for key, value in settings.items():
        monkeypatch.setenv(key, value)
    assert limits.limits_are_on()
    monkeypatch.delenv(missing)
    assert not limits.limits_are_on()
