"""Tests for the whole question flow with a fake model: no key and no quota needed.

The SQL runs on the loaded database.
"""

import json

import pytest

from ask.__main__ import format_answer, load_names
from ask.answer import (
    ANSWERED, FAILED, NEEDS_CHOICE, NO_DATA, NOT_SUPPORTED, SCOPE_REFUSED,
    answer_question, choose_from, true_notes,
)
from ask.prompt import OUT_OF_SCOPE, STAT, STORY, VIEWS
from ask.run_sql import run_sql

KOHLI_SQL = "SELECT count(*) AS matches FROM batting_innings WHERE batter_id = 'PLAYER_1'"


@pytest.fixture(scope="module")
def names():
    return load_names()


def reply(sql="", names=(), route=STAT, reason="", notes=""):
    return json.dumps({
        "route": route, "reason": reason, "sql": sql, "notes": notes,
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
    assert answer.status == ANSWERED
    assert answer.result.rows == [(22,)]
    assert answer.attempts == 1


def test_assumed_player_is_stated(names):
    model = FakeModel(reply(KOHLI_SQL, [("PLAYER_1", "Kohli", None)]))
    answer = answer_question("How many innings for Kohli?", model, *names, no_choice)
    assert answer.name_notes == ["'Kohli' was taken as V Kohli (other players share this name)"]
    assert "V Kohli" in format_answer(answer)


def test_refusal_is_passed_on(names):
    model = FakeModel(reply(route=OUT_OF_SCOPE, reason="It asks for a prediction."))
    answer = answer_question("Who will win next year?", model, *names, no_choice)
    assert answer.status == SCOPE_REFUSED
    assert answer.result is None
    assert "prediction" in answer.message


def test_story_question_is_not_supported_yet(names):
    model = FakeModel(reply(route=STORY, reason="It asks how an over unfolded."))
    answer = answer_question("Describe the last over of the 2019 final", model, *names, no_choice)
    assert answer.status == NOT_SUPPORTED
    assert answer.result is None
    assert "not supported yet" in answer.message


def test_unknown_name_stops_without_a_retry(names):
    model = FakeModel(reply(KOHLI_SQL, [("PLAYER_1", "Kohly", None)]))
    answer = answer_question("How many innings for Kohly?", model, *names, no_choice)
    assert answer.status == FAILED
    assert "could not find a player called 'Kohly'" in answer.message
    assert len(model.calls) == 1


def test_unclear_name_uses_the_users_choice(names):
    model = FakeModel(reply(KOHLI_SQL, [("PLAYER_1", "Pandya", None)]))
    answer = answer_question("How many innings for Pandya?", model, *names, lambda typed, options: options[1])
    assert answer.name_notes == ["'Pandya' was taken as KH Pandya"]


def test_unclear_name_without_a_choice(names):
    model = FakeModel(reply(KOHLI_SQL, [("PLAYER_1", "Pandya", None)]))
    answer = answer_question("How many innings for Pandya?", model, *names, no_choice)
    assert answer.status == NEEDS_CHOICE
    assert "more than one player" in answer.message
    assert [option.name for option in answer.unclear_names[0].options] == ["HH Pandya", "KH Pandya"]
    assert len(model.calls) == 1


def test_all_unclear_names_are_returned_together(names):
    sql = "SELECT count(*) AS n FROM batting_innings WHERE batter_id IN ('PLAYER_1', 'PLAYER_2')"
    model = FakeModel(reply(sql, [("PLAYER_1", "Pandya", None), ("PLAYER_2", "Sharma", None)]))
    answer = answer_question("How many innings for Pandya and Sharma?", model, *names, no_choice)
    assert [name.typed for name in answer.unclear_names] == ["Pandya", "Sharma"]


def test_choice_sent_with_the_question(names):
    pandya = [("PLAYER_1", "Pandya", None)]
    question = "How many innings for Pandya?"
    first = answer_question(question, FakeModel(reply(KOHLI_SQL, pandya)), *names, choose_from({}))
    krunal = first.unclear_names[0].options[1]

    second = answer_question(question, FakeModel(reply(KOHLI_SQL, pandya)), *names,
                             choose_from({"pandya": krunal.player_id}))
    assert second.status == ANSWERED
    assert second.name_notes == ["'Pandya' was taken as KH Pandya"]


def test_choice_that_is_not_an_option_is_ignored(names):
    kohli_id = next(player.player_id for player in names[0] if player.name == "V Kohli")
    model = FakeModel(reply(KOHLI_SQL, [("PLAYER_1", "Pandya", None)]))
    answer = answer_question("How many innings for Pandya?", model, *names, choose_from({"Pandya": kohli_id}))
    assert answer.status == NEEDS_CHOICE


def test_team_choice(names):
    model = FakeModel(reply("SELECT count(*) AS wins FROM matches WHERE winner = 'TEAM_1'",
                            [("TEAM_1", "Hyderabad", None)]))
    answer = answer_question("How many wins for Hyderabad?", model, *names,
                             choose_from({"Hyderabad": "Deccan Chargers"}))
    assert answer.name_notes == ["'Hyderabad' was taken as Deccan Chargers"]


def test_dc_uses_the_season(names):
    model = FakeModel(reply("SELECT count(*) FROM matches WHERE winner = 'TEAM_1' AND season = 2009",
                            [("TEAM_1", "DC", 2009)]))
    answer = answer_question("How many matches did DC win in 2009?", model, *names, no_choice)
    assert answer.name_notes == ["'DC' was taken as Deccan Chargers"]


@pytest.mark.parametrize("bad_reply, error", [
    ("not json", "not valid JSON"),
    ("{}", "route"),
    (reply(route="GOSSIP"), "must be one of"),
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
    assert answer.status == FAILED
    assert "could not answer" in answer.message
    assert "JSON" not in answer.message
    assert "not valid JSON" in answer.problem
    assert "not valid JSON" in format_answer(answer)  # the command line still shows the cause
    assert len(model.calls) == 2


class FakeClock:
    """A clock that only moves when a test moves it."""

    def __init__(self):
        self.now = 0

    def __call__(self):
        return self.now


@pytest.mark.parametrize("seconds, calls", [(25, 2), (26, 1)])
def test_no_late_retry(names, seconds, calls):
    clock = FakeClock()
    model = FakeModel("bad", "bad")

    def slow_model(messages):
        clock.now += seconds
        return model(messages)

    answer = answer_question("How many sixes?", slow_model, *names, no_choice, clock)
    assert answer.status == FAILED
    assert len(model.calls) == answer.attempts == calls


def test_time_spent_choosing_does_not_stop_the_retry(names):
    clock = FakeClock()

    def slow_choice(typed, options):
        clock.now += 60
        return options[0]

    pandya = [("PLAYER_1", "Pandya", None)]
    model = FakeModel(reply("SELECT oops FROM balls WHERE batter_id = 'PLAYER_1'", pandya),
                      reply(KOHLI_SQL, pandya))
    answer = answer_question("How many innings for Pandya?", model, *names, slow_choice, clock)
    assert answer.status == ANSWERED
    assert answer.attempts == 2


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
    assert answer.status == NO_DATA
    assert format_answer(answer).startswith("No matching data.")


@pytest.mark.parametrize("view", VIEWS)
def test_prompt_columns_match_the_real_view(view):
    real = set(run_sql(f"SELECT * FROM {view} LIMIT 1").columns)
    # The old team names are left out on purpose: comparing with them would miss seasons.
    assert set(VIEWS[view].split(", ")) == real - {"team1_name_then", "team2_name_then"}
