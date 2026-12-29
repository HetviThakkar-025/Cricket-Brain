"""The scoring rules and the evaluation run, with fakes: no key and no quota (D-012)."""

from collections import Counter
from decimal import Decimal

import pytest

from ask.answer import ANSWERED, FAILED, NEEDS_CHOICE, NO_DATA, SCOPE_REFUSED, Answer
from ask.model import ModelFailed
from ask.run_sql import QueryResult, run_sql
from evaluation import run
from evaluation.score import contains, only_failed_safely, score_statistic, score_story, score_trap
from ingest.db import connect
from stories.read_match import read_matches
from stories.write_text import write_chunks


def statistic(*rows, status=ANSWERED):
    return {"status": status, "rows": [list(row) for row in rows]}


# --- Statistics ---------------------------------------------------------------

@pytest.mark.parametrize("rows, correct, expected", [
    ([[972]], [(972,)], True),
    ([[971]], [(972,)], False),
    ([["HV Patel", 24]], [("HV Patel", 24)], True),
    ([[24, 14, "HV Patel"]], [("HV Patel", 24)], True),                         # extra column, other order
    ([["HV Patel", 24], ["CV Varun", 21]], [("HV Patel", 24)], True),           # a longer list
    ([["CV Varun", 21], ["HV Patel", 24]], [("HV Patel", 24)], False),          # right answer, but not first
    ([["HV Patel"]], [("HV Patel", 24)], False),                                # the number is missing
    ([["81.0833"]], [(Decimal("81.08"),)], True),
    ([["81.09"]], [(Decimal("81.08"),)], False),
    ([["MI", 5], ["CSK", 5]], [("CSK", 5), ("MI", 5)], True),                   # a tie, in any order
    ([["MI", 5]], [("CSK", 5), ("MI", 5)], False),                              # half of a tie
    ([[5, "x"]], [(5, 5)], False),                                              # one value cannot count twice
    ([], [(5,)], False),
])
def test_statistic(rows, correct, expected):
    assert score_statistic(statistic(*rows), correct)[0] is expected


def test_a_statistic_without_an_answer_is_wrong():
    assert score_statistic(statistic([972], status=NO_DATA), [(972,)])[0] is False


# --- Stories ------------------------------------------------------------------

@pytest.mark.parametrize("text, phrase, expected", [
    ("They won by one run.", "1 run", True),
    ("They won by 1 run.", "one run", True),
    ("He hit Five sixes.", "5 sixes", True),
    ("He hit 15 sixes.", "5 sixes", False),
    ("They made 5/2.", "5", True),
    ("They made 125/5.", "5", False),
    ("The economy was 5.2.", "5", False),
    ("They were 49.", "49", True),
    ("NM Coulter\u2011Nile took 3.", "Coulter-Nile", True),   # the hyphen some models write
    ("Won by 8\u202fruns.", "8 runs", True),                  # and the narrow space
    ("Gayleforce", "Gayle", False),
])
def test_contains(text, phrase, expected):
    assert contains(text, phrase) is expected


STORY = {"must_contain": [["Malinga"], ["1 run", "148/7"]], "must_not_contain": ["six sixes"],
         "must_not_say_won": ["Chennai Super Kings", "CSK"]}


@pytest.mark.parametrize("story, reason", [
    ("Malinga bowled it and Mumbai won by 1 run.", ""),
    ("Malinga bowled it. Chennai Super Kings won the toss and ended on 148/7.", ""),
    ("Mumbai won by 1 run.", "missing: Malinga"),
    ("Malinga bowled it.", "missing: 1 run or 148/7"),
    ("Malinga bowled it and CSK won by 1 run.", "must not say: CSK won by"),
    ("Malinga bowled it, 1 run, and CSK won the second super over.", "must not say: CSK won the second super over"),
    ("Malinga saw six sixes and lost by 1 run.", "must not say: six sixes"),
])
def test_story(story, reason):
    assert score_story({"status": ANSWERED, "story": story}, STORY) == (reason == "", reason)


def test_a_story_without_an_answer_is_wrong():
    assert score_story({"status": NO_DATA, "story": ""}, STORY)[0] is False


# --- Traps --------------------------------------------------------------------

@pytest.mark.parametrize("status, accepted, expected", [
    (NEEDS_CHOICE, [NEEDS_CHOICE], True),
    (ANSWERED, [NO_DATA, FAILED], False),
    (FAILED, [NO_DATA, FAILED], True),
    (FAILED, [SCOPE_REFUSED], False),
])
def test_trap(status, accepted, expected):
    assert score_trap({"status": status}, {"accepted_status": accepted})[0] is expected


def test_failed_is_not_a_clear_refusal():
    assert only_failed_safely({"status": FAILED})
    assert not only_failed_safely({"status": NO_DATA})


# --- The questions file -------------------------------------------------------

def test_the_questions_match_the_decision():
    questions = run.load_questions()
    assert Counter(question["kind"] for question in questions) == {"statistic": 25, "story": 20, "trap": 15}
    assert Counter(question["group"] for question in questions) == {"improve": 40, "held_out": 20}
    assert len({question["id"] for question in questions}) == 60
    known = {ANSWERED, NO_DATA, NEEDS_CHOICE, SCOPE_REFUSED, FAILED}
    assert all(set(question.get("accepted_status", [])) <= known for question in questions)


def test_held_back_questions_need_the_flag():
    questions = run.load_questions()
    assert len(run.choose_questions(questions, False, None)) == 40
    assert len(run.choose_questions(questions, True, None)) == 20
    with pytest.raises(SystemExit):
        run.choose_questions(questions, False, ["S25"])


def test_every_correct_query_runs():
    for question in run.load_questions():
        if question["kind"] == "statistic":
            assert run_sql(question["answer_sql"]).rows, question["id"]


def test_story_facts_are_in_the_story_text():
    """After a change to the templates, every required fact must still be there to find."""
    stories = {question["match_id"]: question for question in run.load_questions() if question["kind"] == "story"}
    with connect() as connection:
        for match, innings_list in read_matches(connection, stories):
            question = stories[match["match_id"]]
            text = "\n".join(chunk.title + "\n" + chunk.text for chunk in write_chunks(match, innings_list))
            assert score_story({"status": ANSWERED, "story": text}, question) == (True, ""), question["id"]


# --- The run ------------------------------------------------------------------

QUESTIONS = [
    {"id": "S1", "kind": "statistic", "question": "How many?", "answer_sql": "x"},
    {"id": "T1", "kind": "story", "question": "What happened?", **STORY},
    {"id": "X1", "kind": "trap", "question": "Who will win?", "accepted_status": [SCOPE_REFUSED, FAILED]},
]
ANSWERS = {
    "How many?": Answer(ANSWERED, QueryResult("SELECT 1", ["runs"], [(Decimal("81.08"),)], False)),
    "What happened?": Answer(ANSWERED, story="Malinga bowled it.", sources=[{"title": "Final", "text": "Over 20"}]),
    "Who will win?": Answer(FAILED, message="No."),
}


def no_sleep(seconds):
    pass


def start_run(folder, ask):
    return run.run_questions(QUESTIONS, ask, folder / "replies.jsonl", folder / "stories.md", no_sleep)


def test_a_run_is_saved_and_scored(tmp_path):
    assert start_run(tmp_path, ANSWERS.get)
    report = run.make_report(QUESTIONS, run.read_replies(tmp_path / "replies.jsonl"),
                             lambda sql: [(Decimal("81.08"),)])
    assert "statistic  1 of 1 right" in report
    assert "story      0 of 1 right" in report
    assert "missing: 1 run or 148/7" in report
    assert "trap       1 of 1 right (0 clear refusals, 1 only failed safely)" in report
    assert "Over 20" in (tmp_path / "stories.md").read_text(encoding="utf-8")


def test_a_stopped_run_continues_without_asking_again(tmp_path):
    asked = []

    def ask_until_limit(text):
        if text == "What happened?":
            raise ModelFailed("limit")
        return ANSWERS[text]

    def ask(text):
        asked.append(text)
        return ANSWERS[text]

    assert not start_run(tmp_path, ask_until_limit)
    assert set(run.read_replies(tmp_path / "replies.jsonl")) == {"S1"}  # the outage was not saved
    assert start_run(tmp_path, ask)
    assert asked == ["What happened?", "Who will win?"]


def test_a_short_outage_is_tried_again(tmp_path):
    failures = [ModelFailed("limit")]

    def ask(text):
        if failures:
            raise failures.pop()
        return ANSWERS[text]

    assert start_run(tmp_path, ask)
    assert len(run.read_replies(tmp_path / "replies.jsonl")) == 3


def test_questions_not_asked_are_shown():
    assert "statistic  0 of 0 right, 1 not asked yet" in run.make_report(QUESTIONS, {}, None)
