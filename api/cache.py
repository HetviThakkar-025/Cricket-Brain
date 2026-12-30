"""Keep finished answers, so a repeated question needs no model call (D-023).

The public site keeps them in the database, where every copy of the server finds
them. AnswerCache keeps them in memory: for a computer without the limits login,
and for questions that wait for a choice between names.
"""

import hashlib
import hmac
import json
import logging
from threading import Lock

import psycopg

from ingest.db import connect_for_limits
from ingest.settings import PROJECT_ROOT

DAYS_KEPT = 30
MAX_SAVED_ANSWERS = 2000

logger = logging.getLogger("uvicorn.error")

FIND_SQL = """
SELECT reply FROM saved_answers
WHERE question_hash = %s AND code_version = %s AND saved_at > now() - make_interval(days => %s)
"""

SAVE_SQL = """
INSERT INTO saved_answers (question_hash, code_version, reply) VALUES (%s, %s, %s::jsonb)
ON CONFLICT (question_hash) DO UPDATE
SET code_version = EXCLUDED.code_version, reply = EXCLUDED.reply, saved_at = now()
"""

DELETE_OLD_SQL = """
DELETE FROM saved_answers
WHERE saved_at <= now() - make_interval(days => %s)
   OR question_hash IN (SELECT question_hash FROM saved_answers ORDER BY saved_at DESC, question_hash OFFSET %s)
"""


def make_key(question, choices):
    """The same question typed with other capitals, spaces or a missing question mark gets the same key."""
    same_style = " ".join(question.lower().split()).rstrip("?. ")
    return same_style, tuple(sorted(choices.items()))


class AnswerCache:
    """Answers in memory. They are lost when the server restarts."""

    def __init__(self, max_answers):
        self.max_answers = max_answers
        self.replies = {}  # a dict remembers the order in which keys were added
        self.lock = Lock()  # FastAPI answers several requests at once, in threads

    def get(self, question, choices):
        """The saved reply, or None."""
        with self.lock:
            return self.replies.get(make_key(question, choices))

    def save(self, question, choices, reply):
        with self.lock:
            self.replies[make_key(question, choices)] = reply
            if len(self.replies) > self.max_answers:
                oldest = next(iter(self.replies))
                del self.replies[oldest]


# --- Answers in the database ----------------------------------------------------

def list_code_files(root=PROJECT_ROOT):
    """Everything that can change an answer, apart from the data."""
    files = [path for folder in ("api", "ask", "stories") for path in (root / folder).glob("*.py")]
    return sorted(files) + [root / "db" / "views.sql"]


def make_code_version(files):
    """One hash of all the files. A change in any of them gives another hash."""
    combined = hashlib.sha256()
    for path in files:
        # Each file is hashed on its own first, so text cannot move between files unnoticed.
        combined.update(path.name.encode() + hashlib.sha256(path.read_bytes()).digest())
    return combined.hexdigest()


def hash_question(question, choices, salt):
    """The secret salt keeps anyone who sees the table from testing guesses of the question."""
    text = json.dumps(make_key(question, choices))
    return hmac.new(salt.encode(), text.encode(), hashlib.sha256).hexdigest()


def find_answer(connection, question_hash, code_version):
    row = connection.execute(FIND_SQL, [question_hash, code_version, DAYS_KEPT]).fetchone()
    return row[0] if row else None


def store_answer(connection, question_hash, code_version, reply):
    connection.execute(SAVE_SQL, [question_hash, code_version, json.dumps(reply)])
    connection.execute(DELETE_OLD_SQL, [DAYS_KEPT, MAX_SAVED_ANSWERS])


class DatabaseAnswers:
    """The same get and save as AnswerCache. A problem is only logged: visitors can do without saved answers."""

    def __init__(self, salt, connect=connect_for_limits):
        self.salt = salt
        self.connect = connect
        self.code_version = make_code_version(list_code_files())

    def get(self, question, choices):
        try:
            with self.connect() as connection:
                return find_answer(connection, hash_question(question, choices, self.salt), self.code_version)
        except psycopg.Error as error:
            logger.error("Could not look for a saved answer: %s: %s", type(error).__name__, error)
            return None

    def save(self, question, choices, reply):
        try:
            with self.connect() as connection:
                store_answer(connection, hash_question(question, choices, self.salt), self.code_version, reply)
        except psycopg.Error as error:
            logger.error("Could not save an answer: %s: %s", type(error).__name__, error)
