"""Tests for the saved answers, in memory and in the database (D-023).

The tables and login are made inside a transaction that is undone.
"""

import psycopg
import pytest

from api import cache as cache_module
from api.cache import (
    AnswerCache, DatabaseAnswers, find_answer, hash_question, list_code_files, make_code_version, store_answer,
)
from api.setup_limits import create_limits
from ingest.db import LIMITS_USER, connect, forget_saved_answers

SALT = "test salt"
REPLY = {"status": "answered", "rows": [["V Kohli", 83, 134.8, None]]}


def test_returns_what_was_saved():
    cache = AnswerCache(10)
    assert cache.get("Most sixes?", {}) is None
    cache.save("Most sixes?", {}, "reply")
    assert cache.get("Most sixes?", {}) == "reply"


def test_capitals_and_spaces_do_not_matter():
    cache = AnswerCache(10)
    cache.save("Most sixes in 2023?", {}, "reply")
    assert cache.get("  most  SIXES in 2023?", {}) == "reply"
    assert cache.get("Most sixes in 2022?", {}) is None


def test_final_punctuation_does_not_matter():
    cache = AnswerCache(10)
    cache.save("Most sixes in 2023?", {}, "reply")
    assert cache.get("Most sixes in 2023", {}) == "reply"
    assert cache.get("Most sixes in 2023.", {}) == "reply"


def test_each_choice_has_its_own_answer():
    cache = AnswerCache(10)
    cache.save("Runs for Pandya?", {"Pandya": "hardik"}, "A")
    assert cache.get("Runs for Pandya?", {"Pandya": "krunal"}) is None
    assert cache.get("Runs for Pandya?", {}) is None
    assert cache.get("Runs for Pandya?", {"Pandya": "hardik"}) == "A"


def test_the_oldest_answer_makes_room():
    cache = AnswerCache(2)
    for question in ("one", "two", "three"):
        cache.save(question, {}, question)
    assert [cache.get(question, {}) for question in ("one", "two", "three")] == [None, "two", "three"]


# --- The fingerprint of the code ------------------------------------------------

def test_code_version_changes_with_any_file(tmp_path):
    for folder in ("api", "ask", "stories", "db"):
        (tmp_path / folder).mkdir()
    (tmp_path / "ask" / "prompt.py").write_text("one")
    (tmp_path / "db" / "views.sql").write_text("views")
    first = make_code_version(list_code_files(tmp_path))
    assert first == make_code_version(list_code_files(tmp_path))

    (tmp_path / "ask" / "prompt.py").write_text("two")
    second = make_code_version(list_code_files(tmp_path))
    (tmp_path / "db" / "views.sql").write_text("other views")
    third = make_code_version(list_code_files(tmp_path))
    (tmp_path / "README.md").write_text("no effect")
    assert len({first, second, third}) == 3
    assert third == make_code_version(list_code_files(tmp_path))


def test_the_prompt_and_the_views_are_in_the_fingerprint():
    names = {path.name for path in list_code_files()}
    assert {"prompt.py", "write_answer.py", "app.py", "views.sql"} <= names


# --- Answers in the database ----------------------------------------------------

@pytest.fixture
def connection():
    """A connection with the rights of the limits login. Everything is undone afterwards."""
    connection = connect()
    try:
        create_limits(connection.cursor())
        connection.execute("DELETE FROM saved_answers")
        connection.execute(f"SET ROLE {LIMITS_USER}")
        yield connection
    finally:
        connection.rollback()
        connection.close()


def count_answers(connection):
    return connection.execute("SELECT count(*) FROM saved_answers").fetchone()[0]


def test_saved_answer_comes_back_the_same(connection):
    store_answer(connection, "question", "v1", REPLY)
    assert find_answer(connection, "question", "v1") == REPLY
    assert find_answer(connection, "another question", "v1") is None


def test_answer_from_other_code_is_ignored_and_then_replaced(connection):
    store_answer(connection, "question", "v1", REPLY)
    assert find_answer(connection, "question", "v2") is None
    store_answer(connection, "question", "v2", {"status": "no_data"})
    assert find_answer(connection, "question", "v2") == {"status": "no_data"}
    assert count_answers(connection) == 1


def test_answer_expires_and_is_deleted_at_the_next_save(connection):
    store_answer(connection, "old", "v1", REPLY)
    connection.execute("UPDATE saved_answers SET saved_at = now() - interval '31 days'")
    assert find_answer(connection, "old", "v1") is None
    store_answer(connection, "new", "v1", REPLY)
    assert count_answers(connection) == 1


def test_only_the_newest_answers_are_kept(connection, monkeypatch):
    monkeypatch.setattr(cache_module, "MAX_SAVED_ANSWERS", 2)
    for age, name in ((3, "oldest"), (2, "middle")):
        store_answer(connection, name, "v1", REPLY)
        connection.execute("UPDATE saved_answers SET saved_at = now() - make_interval(days => %s)"
                           " WHERE question_hash = %s", [age, name])
    store_answer(connection, "newest", "v1", REPLY)
    assert find_answer(connection, "oldest", "v1") is None
    assert find_answer(connection, "middle", "v1") == REPLY
    assert find_answer(connection, "newest", "v1") == REPLY


def test_new_data_deletes_every_answer(connection):
    store_answer(connection, "question", "v1", REPLY)
    forget_saved_answers(connection)
    assert count_answers(connection) == 0


def test_forgetting_needs_no_table(connection):
    connection.execute("RESET ROLE")
    connection.execute("DROP TABLE saved_answers")
    forget_saved_answers(connection)


def test_question_is_stored_only_as_a_hash():
    hashed = hash_question("Runs for Pandya?", {"Pandya": "hardik"}, SALT)
    assert "pandya" not in hashed.lower()
    assert hashed == hash_question("runs for pandya", {"Pandya": "hardik"}, SALT)
    assert hashed != hash_question("Runs for Pandya?", {"Pandya": "krunal"}, SALT)
    assert hashed != hash_question("Runs for Pandya?", {"Pandya": "hardik"}, "another salt")


def test_database_problem_does_not_stop_the_visitor():
    def broken_connect():
        raise psycopg.OperationalError("down")

    answers = DatabaseAnswers(SALT, broken_connect)
    answers.save("question", {}, REPLY)
    assert answers.get("question", {}) is None
