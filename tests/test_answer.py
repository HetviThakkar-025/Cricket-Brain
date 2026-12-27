"""Tests for the whole question flow with a fake model: no key and no quota needed.

The SQL runs on the loaded database.
"""

import json

import pytest

from ask.__main__ import format_answer, load_names
from ask.answer import answer_question, true_notes
from ask.prompt import VIEWS
from ask.run_sql import run_sql

KOHLI_SQL = "SELECT count(*) AS matches FROM batting_innings WHERE batter_id = 'PLAYER_1'"


@pytest.fixture(scope="module")
def names():
    return load_names()


def reply(sql="", names=(), can_answer=True, reason="", notes=""):
    return json.dumps({
        "can_answer": can_answer, "reason": reason, "sql": sql, "notes": notes,
        "names": [{"placeholder": p, "name_in_question": typed, "season": season} for p, typed, season in names],
    })


class FakeModel:
    """Gives prepared replies in order and remembers what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = []

    def __call__(self, messages):
        self.calls.append(messages)
        return self.replies.pop(0), "fake"


def no_choice(typed, options):
    return None


def test_known_answer(names):
    # The same count as the golden check in test_run_sql.py.
    model = FakeModel(reply(
        "SELECT count(*) AS sixes FROM balls WHERE batter_id = 'PLAYER_1'"
        " AND season = 2023 AND phase = 'death' AND is_six",
        [("PLAYER_1", "Rinku Singh", 2023)],
    ))
    answer = answer_question("How many sixes did Rinku Singh hit in the death overs in 2023?",
                             model, *names, no_choice)
    assert answer.result.rows == [(22,)]
    assert answer.attempts == 1


def test_assumed_player_is_stated(names):
    model = FakeModel(reply(KOHLI_SQL, [("PLAYER_1", "Kohli", None)]))
    answer = answer_question("How many innings for Kohli?", model, *names, no_choice)
    assert answer.name_notes == ["'Kohli' was taken as V Kohli (other players share this name)"]
    assert "V Kohli" in format_answer(answer)


def test_refusal_is_passed_on(names):
    model = FakeModel(reply(can_answer=False, reason="It asks for a prediction."))
    answer = answer_question("Who will win next year?", model, *names, no_choice)
    assert answer.result is None
    assert "prediction" in answer.message


def test_unknown_name_stops_without_a_retry(names):
    model = FakeModel(reply(KOHLI_SQL, [("PLAYER_1", "Kohly", None)]))
    answer = answer_question("How many innings for Kohly?", model, *names, no_choice)
    assert "could not find a player called 'Kohly'" in answer.message
    assert len(model.calls) == 1


def test_unclear_name_uses_the_users_choice(names):
    model = FakeModel(reply(KOHLI_SQL, [("PLAYER_1", "Pandya", None)]))
    answer = answer_question("How many innings for Pandya?", model, *names, lambda typed, options: options[1])
    assert answer.name_notes == ["'Pandya' was taken as KH Pandya"]


def test_unclear_name_without_a_choice(names):
    model = FakeModel(reply(KOHLI_SQL, [("PLAYER_1", "Pandya", None)]))
    answer = answer_question("How many innings for Pandya?", model, *names, no_choice)
    assert "more than one player" in answer.message


def test_dc_uses_the_season(names):
    model = FakeModel(reply("SELECT count(*) FROM matches WHERE winner = 'TEAM_1' AND season = 2009",
                            [("TEAM_1", "DC", 2009)]))
    answer = answer_question("How many matches did DC win in 2009?", model, *names, no_choice)
    assert answer.name_notes == ["'DC' was taken as Deccan Chargers"]


@pytest.mark.parametrize("bad_reply, error", [
    ("not json", "not valid JSON"),
    ("{}", "can_answer"),
    (reply("SELECT nothing_here FROM balls"), "does not exist"),
    (reply("DELETE FROM balls"), "Only a SELECT"),
    (reply("SELECT count(*) FROM balls WHERE batter = 'V Kohli'"), "batter_id"),
    (reply(KOHLI_SQL, [("PLAYER_1", "Virat Kohli", None)]), "exactly as the question"),
    (reply("SELECT bowler_id AS top FROM bowling_innings LIMIT 1"), "shows player ids"),
])
def test_one_corrected_retry(names, bad_reply, error):
    model = FakeModel(bad_reply, reply(KOHLI_SQL, [("PLAYER_1", "Kohli", None)]))
    answer = answer_question("How many innings for Kohli?", model, *names, no_choice)
    assert answer.attempts == 2
    assert answer.result.rows[0][0] > 200
    assert error in model.calls[1][-1]["content"]


def test_gives_up_after_the_retry(names):
    model = FakeModel("bad", "bad", "never used")
    answer = answer_question("How many sixes?", model, *names, no_choice)
    assert answer.result is None
    assert "could not answer" in answer.message
    assert len(model.calls) == 2


def test_retry_does_not_ask_the_user_twice(names):
    asked = []

    def choose(typed, options):
        asked.append(typed)
        return options[0]

    pandya = [("PLAYER_1", "Pandya", None)]
    model = FakeModel(reply("SELECT oops FROM balls WHERE batter_id = 'PLAYER_1'", pandya),
                      reply(KOHLI_SQL, pandya))
    assert answer_question("How many innings for Pandya?", model, *names, choose).attempts == 2
    assert asked == ["Pandya"]


def test_false_note_about_a_minimum_is_dropped():
    assert true_notes("Minimum 60 legal balls.", "SELECT 1 FROM balls WHERE season = 2020") == ""
    assert true_notes("Minimum 60 legal balls.", "... HAVING count(*) >= 60") == "Minimum 60 legal balls."
    assert true_notes("Death overs only.", "SELECT 1 FROM balls") == "Death overs only."


def test_empty_total_is_reported_as_no_data(names):
    model = FakeModel(reply("SELECT sum(runs) AS runs FROM batting_innings WHERE season = 1990"))
    answer = answer_question("How many runs in 1990?", model, *names, no_choice)
    assert format_answer(answer).startswith("No matching data.")


@pytest.mark.parametrize("view", VIEWS)
def test_prompt_columns_match_the_real_view(view):
    real = set(run_sql(f"SELECT * FROM {view} LIMIT 1").columns)
    # The old team names are left out on purpose: comparing with them would miss seasons.
    assert set(VIEWS[view].split(", ")) == real - {"team1_name_then", "team2_name_then"}
