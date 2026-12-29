"""The story flow with fakes: no key, no quota and no internet (D-011)."""

import json

import pytest

from ask.__main__ import format_answer, load_names
from ask.answer import ANSWERED, FAILED, NEEDS_CHOICE, NO_DATA, NOT_SUPPORTED, answer_question
from stories import search, tell
from stories.flow import FIRST_LIMIT, GOOD, NOT_ENOUGH, WIDE_LIMIT, WRONG, StoryResult, answer_story
from stories.rerank import rerank
from stories.support import find_unsupported
from tests.test_answer import FakeModel, no_choice, reply

SURNAMES = {"Malinga", "Dhoni", "Watson"}
SOURCE = "IPL 2019 Final\nOver 20, bowled by SL Malinga: 7 runs and 2 wickets. SR Watson hit a six. Score 148/7."
CHUNKS = [{"chunk_id": str(number), "title": "IPL 2019 Final", "text": SOURCE, "other_names": "CSK, Lasith Malinga"} for number in range(10)]


# --- Support check ------------------------------------------------------------

@pytest.mark.parametrize("answer, missing", [
    ("SL Malinga took 2 wickets for 7 runs, and the score was 148/7.", []),
    ("Malinga's over cost 7 runs.", []),
    ("The over brought two wickets.", []),
    ("Watson hit a six.", []),
    ("One of the batters was Watson.", []),
    ("The over cost 9 runs.", ["9"]),
    ("The over brought three wickets.", ["three"]),
    ("Then MS Dhoni was out.", ["MS", "Dhoni"]),
    ("Dhoni was out.", ["Dhoni"]),  # at the start of a sentence only surnames are checked
    ("It was played in Hyderabad.", ["Hyderabad"]),
])
def test_unsupported(answer, missing):
    assert find_unsupported(answer, "What happened?", SOURCE, SURNAMES) == missing


def test_a_name_from_the_question_may_be_repeated():
    assert find_unsupported("The text does not mention Dhoni.", "What did Dhoni do?", SOURCE, SURNAMES) == []


CHASE = "Over 19: 7 runs. Score 141/5. 9 needed from 6 balls. Over 20: 7 runs."


@pytest.mark.parametrize("answer, missing", [
    ("They needed 9 runs and scored 7.", []),
    ("9 runs were needed and 7 came.", []),
    ("With 9 needed from 6 balls, 7 came.", []),
    ("They needed 7 runs and scored exactly 7.", ["7 needed"]),  # a real wrong answer from the live site
    ("7 runs were required.", ["7 needed"]),
])
def test_needed_runs_must_be_the_needed_runs(answer, missing):
    assert find_unsupported(answer, "", CHASE, SURNAMES) == missing


@pytest.mark.parametrize("answer, missing", [
    ("Watson hit five consecutive sixes.", []),
    ("Watson hit 5 sixes and a four.", []),
    ("Watson hit six consecutive sixes.", ["six sixes"]),  # another wrong answer from the live site
    ("Watson hit 4 sixes.", ["4 sixes"]),
    ("Watson hit five fours.", ["five fours"]),
])
def test_number_of_boundaries(answer, missing):
    source = "Over 14 brought 6 runs. SR Watson hit 5 sixes. SR Watson hit a four. Score 4/0."
    assert find_unsupported(answer, "", source, SURNAMES) == missing


def test_short_and_full_names_are_accepted_but_not_their_numbers():
    names = "CSK, Lasith Malinga, Team 99"
    assert find_unsupported("CSK lost to Lasith Malinga.", "", SOURCE, SURNAMES, names) == []
    assert find_unsupported("CSK scored 99.", "", SOURCE, SURNAMES, names) == ["99"]


# --- The flow -----------------------------------------------------------------

def draft(answer="Malinga conceded 7 runs.", enough=True, used=(1,)):
    return json.dumps({"enough": enough, "answer": answer, "used": list(used)})


def run(*replies, available=10):
    """Run the flow. Returns the result, the limits that were searched and the messages sent."""
    limits, sent, remaining = [], [], list(replies)

    def search(question, match_ids, limit):
        limits.append(limit)
        return CHUNKS[:min(limit, available)]

    def ask_model(messages, schema):
        sent.append(messages[-1]["content"])
        return remaining.pop(0), "fake"

    return answer_story("What happened?", [1], search, ask_model, SURNAMES), limits, sent


def test_good_answer_needs_one_try():
    result, limits, _ = run(draft(used=(2,)))
    assert (result.outcome, result.text, result.tries) == (GOOD, "Malinga conceded 7 runs.", 1)
    assert result.sources == [CHUNKS[1]]  # only the text it used
    assert limits == [FIRST_LIMIT]


def test_team_short_name_is_accepted_in_an_answer():
    result, _, _ = run(draft("Malinga conceded 7 runs against CSK."))
    assert result.outcome == GOOD


def test_too_little_text_widens_the_search_once():
    result, limits, _ = run(draft("", enough=False), draft())
    assert result.outcome == GOOD
    assert limits == [FIRST_LIMIT, WIDE_LIMIT]


def test_still_too_little_text_ends_without_an_answer():
    result, _, sent = run(draft("", enough=False), draft("", enough=False))
    assert (result.outcome, result.text, len(sent)) == (NOT_ENOUGH, "", 2)


def test_no_second_call_when_there_is_no_more_text():
    result, _, sent = run(draft("", enough=False), available=3)
    assert (result.outcome, len(sent)) == (NOT_ENOUGH, 1)


def test_no_text_at_all_asks_no_model():
    result, _, sent = run(available=0)
    assert (result.outcome, sent) == (NOT_ENOUGH, [])


def test_invented_number_is_sent_back_once():
    result, limits, sent = run(draft("Malinga conceded 9 runs."), draft())
    assert result.outcome == GOOD
    assert "not in the texts you used: 9" in sent[1]
    assert limits == [FIRST_LIMIT]  # the text was fine, so no new search


@pytest.mark.parametrize("bad", [draft("Malinga conceded 9 runs."), "not json", draft(used=()), draft(used=(99,))])
def test_two_wrong_answers_are_never_shown(bad):
    result, _, _ = run(bad, bad)
    assert (result.outcome, result.text) == (WRONG, "")
    assert result.problem


# --- Reranker -----------------------------------------------------------------

def test_rerank_sorts_and_keeps_what_was_left_out():
    chunks = CHUNKS[:3]
    found = rerank("q", chunks, call=lambda question, texts: [{"id": 0, "score": 0.1}, {"id": 2, "score": 0.9}])
    assert [chunk["chunk_id"] for chunk in found] == ["2", "0", "1"]


def test_rerank_failure_keeps_the_order():
    def broken(question, texts):
        raise TimeoutError
    assert rerank("q", CHUNKS[:3], call=broken) == CHUNKS[:3]


# --- From the question to the story -------------------------------------------

FINAL_SQL = "SELECT match_id FROM matches WHERE season = 2019 AND stage = 'Final'"


@pytest.fixture(scope="module")
def names():
    return load_names()


def ask(names, *model_replies, outcome=GOOD):
    asked = []

    def tell_story(question, match_ids):
        asked.append(match_ids)
        return StoryResult(outcome, "The story." if outcome == GOOD else "", CHUNKS[:1], problem="cause")

    question = "Describe the 2019 final with Kohli and Pandya"
    return answer_question(question, FakeModel(*model_replies), *names, no_choice, tell_story=tell_story), asked


def test_sql_finds_the_match(names):
    answer, asked = ask(names, reply(FINAL_SQL, route="STORY"))
    assert (answer.status, answer.story, asked) == (ANSWERED, "The story.", [[1181768]])
    assert "SQL that found the match" in format_answer(answer)


def test_no_sql_searches_every_match(names):
    answer, asked = ask(names, reply(route="STORY"))
    assert (answer.status, asked) == (ANSWERED, [None])
    assert "The story." in format_answer(answer)


def test_no_such_match_tells_no_story(names):
    nothing = reply("SELECT match_id FROM matches WHERE season = 1990", route="STORY")
    answer, asked = ask(names, nothing, nothing)
    assert (answer.status, answer.attempts, asked) == (NO_DATA, 2, [])


def test_empty_match_search_is_corrected_once(names):
    nothing = reply("SELECT match_id FROM matches WHERE season = 1990", route="STORY")
    answer, asked = ask(names, nothing, reply(FINAL_SQL, route="STORY"))
    assert (answer.status, answer.attempts, asked) == (ANSWERED, 2, [[1181768]])


def test_unclear_name_is_asked_for_stories_too(names):
    sql = "SELECT match_id FROM batting_innings WHERE batter_id = 'PLAYER_1' LIMIT 1"
    answer, asked = ask(names, reply(sql, [("PLAYER_1", "Pandya", None)], route="STORY"))
    assert (answer.status, asked) == (NEEDS_CHOICE, [])


@pytest.mark.parametrize("outcome, status", [(NOT_ENOUGH, NO_DATA), (WRONG, FAILED)])
def test_failed_story_shows_a_message(names, outcome, status):
    answer, _ = ask(names, reply(FINAL_SQL, route="STORY"), outcome=outcome)
    assert (answer.status, answer.story) == (status, "")
    assert answer.message


def test_stories_are_refused_when_switched_off(names):
    """The public site has no story text yet."""
    answer = answer_question("Describe the 2019 final", FakeModel(reply(FINAL_SQL, route="STORY")), *names, no_choice)
    assert answer.status == NOT_SUPPORTED


def test_writing_may_use_the_other_model(monkeypatch):
    """The model that found the match can be out of quota when the story is written."""
    class FakeConnection:
        closed = False

        def close(self):
            FakeConnection.closed = True

    used = []

    def fake_ask_model(messages, only, schema):
        used.append(only)
        return draft(), "gemini"

    monkeypatch.setattr(tell, "connect_for_stories", FakeConnection)
    monkeypatch.setattr(tell, "ask_model", fake_ask_model)
    monkeypatch.setattr(search, "search_stories", lambda connection, question, limit, match_ids: (CHUNKS[:limit], None))
    result = tell.make_story_teller(players=[])("What happened?", [1])
    assert (result.outcome, result.model_name) == (GOOD, "gemini")
    assert used == [None]  # not tied to one model
    assert FakeConnection.closed


def test_stories_need_their_password(monkeypatch):
    def no_settings(keys):
        raise SystemExit("Missing database settings: STORIES_PASSWORD")
    monkeypatch.setattr(tell, "load_db_settings", no_settings)
    assert tell.stories_are_on() is False
