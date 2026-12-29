"""Ask the evaluation questions, save every reply, and report the score (D-012).

Usage:
    python -m evaluation.run --name first                      the 40 improvement questions
    python -m evaluation.run --name first --ids S01 T01 X01    only these
    python -m evaluation.run --name first --report             score the saved replies, no model calls
    python -m evaluation.run --name final --held-out           the 20 held-back questions

Run the same command again to continue a stopped run. Use a new name after
changing the system, because saved questions are not asked again.
"""

import argparse
import json
import re
import sys
import time

import psycopg

from ask.__main__ import load_names
from ask.answer import answer_question
from ask.model import ModelFailed, make_asker
from ask.run_sql import run_sql
from evaluation.score import only_failed_safely, score_statistic, score_story, score_trap
from ingest.db import STORIES_READER, choose_sslmode
from ingest.settings import PROJECT_ROOT, STORIES_KEYS, parse_env_text
from stories.tell import make_story_teller

QUESTIONS_FILE = PROJECT_ROOT / "evaluation" / "questions.json"
RESULTS_FOLDER = PROJECT_ROOT / "docs" / "internal" / "evaluation"  # git-ignored
STORIES_ENV_FILE = PROJECT_ROOT / ".env.neon-dev"  # the local database has no embeddings

IMPROVE = "improve"
HELD_OUT = "held_out"

MODEL = "groq"  # one model only, so that the score describes one system
# Groq allows 8,000 tokens a minute. A story uses several calls, so it needs a longer pause.
PAUSE_SECONDS = {"statistic": 25, "trap": 25, "story": 60}
WAIT_AFTER_FAILURE = 65  # the limit per minute is over by then
MAX_TRIES = 2


class SearchDegraded(Exception):
    """The meaning search was down, so the reply would not show what the system can do."""


# An outage says nothing about the answers, so it is not scored.
OUTAGES = (ModelFailed, SearchDegraded, psycopg.OperationalError)


# --- Files --------------------------------------------------------------------

def load_questions():
    return json.loads(QUESTIONS_FILE.read_text(encoding="utf-8"))


def choose_questions(questions, held_out, ids):
    """The questions of one group. A held-back id without --held-out is refused, not skipped."""
    group = HELD_OUT if held_out else IMPROVE
    chosen = [question for question in questions if question["group"] == group]
    if not ids:
        return chosen
    unknown = set(ids) - {question["id"] for question in chosen}
    if unknown:
        raise SystemExit(f"Not in the group '{group}': {', '.join(sorted(unknown))}")
    return [question for question in chosen if question["id"] in ids]


def read_replies(path):
    """Return {question id: saved reply}."""
    if not path.exists():
        return {}
    replies = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
    return {reply["id"]: reply for reply in replies}


def add_line(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.write(text + "\n")


def make_record(question, answer):
    """Keep what is needed to score the reply and to see why it was wrong."""
    result = answer.result
    return {
        "id": question["id"], "question": question["question"], "status": answer.status,
        "rows": result.rows if result else [], "sql": result.sql if result else "",
        "story": answer.story, "sources": [{"title": s["title"], "text": s["text"]} for s in answer.sources],
        "message": answer.message, "problem": answer.problem, "notes": answer.model_notes,
        "model": answer.model_name, "attempts": answer.attempts,
    }


def format_for_reading(record):
    """One story for Hetvi to read. Facts nobody listed can only be caught by reading."""
    sources = "\n\n".join(f"**{source['title']}**\n\n{source['text']}" for source in record["sources"])
    return (f"## {record['id']}: {record['question']}\n\n{record['story'] or record['message']}\n\n"
            f"Correct? [ ] yes [ ] no, because:\n\n<details><summary>Source text</summary>\n\n{sources}\n\n</details>\n")


# --- Asking -------------------------------------------------------------------

def connect_to_dev_stories():
    settings = parse_env_text(STORIES_ENV_FILE.read_text(encoding="utf-8"))
    missing = [key for key in STORIES_KEYS if not settings.get(key)]
    if missing:
        raise SystemExit(f"Missing in {STORIES_ENV_FILE.name}: {', '.join(missing)}")
    return psycopg.connect(
        host=settings["PGHOST"], port=settings["PGPORT"], dbname=settings["PGDATABASE"],
        sslmode=choose_sslmode(settings["PGHOST"]), user=STORIES_READER, password=settings["STORIES_PASSWORD"],
    )


def stop_on_search_problem(problem):
    raise SearchDegraded(f"The meaning search did not work: {problem}")


def make_ask():
    """Return ask(question text) -> Answer. It uses the same code as the site, with Groq only."""
    players, teams = load_names()
    tell_story = make_story_teller(players, MODEL, connect_to_dev_stories, stop_on_search_problem)

    def ask(text):
        # Nobody is there to choose between two players, so an unclear name stays unclear.
        return answer_question(text, make_asker(MODEL), players, teams, lambda typed, options: None,
                               tell_story=tell_story)

    return ask


def ask_with_retry(ask, text, sleep):
    for attempt in range(1, MAX_TRIES + 1):
        try:
            return ask(text)
        except OUTAGES as error:
            if attempt == MAX_TRIES:
                raise
            print(f"  {error} Waiting {WAIT_AFTER_FAILURE} seconds.", flush=True)
            sleep(WAIT_AFTER_FAILURE)


def run_questions(questions, ask, replies_file, sheet_file, sleep=time.sleep):
    """Ask what is not saved yet. Returns False when an outage stopped the run."""
    saved = read_replies(replies_file)
    waiting = [question for question in questions if question["id"] not in saved]
    for position, question in enumerate(waiting):
        print(f"{question['id']} {question['question']}", flush=True)
        try:
            answer = ask_with_retry(ask, question["question"], sleep)
        except OUTAGES as error:
            print(f"Stopped: {error} Run the same command later to continue.")
            return False
        record = make_record(question, answer)
        # str: the database returns decimals and dates, which JSON does not know.
        add_line(replies_file, json.dumps(record, ensure_ascii=False, default=str))
        if question["kind"] == "story":
            add_line(sheet_file, format_for_reading(record))
        if position < len(waiting) - 1:
            sleep(PAUSE_SECONDS[question["kind"]])
    return True


# --- Report -------------------------------------------------------------------

def score(question, reply, get_correct_rows):
    if question["kind"] == "statistic":
        return score_statistic(reply, get_correct_rows(question["answer_sql"]))
    if question["kind"] == "story":
        return score_story(reply, question)
    return score_trap(reply, question)


def make_report(questions, replies, get_correct_rows):
    """Return the report as text. Counts come first, because one question changes a percentage a lot."""
    lines, failures = [], []
    for kind in ("statistic", "story", "trap"):
        asked = [question for question in questions if question["kind"] == kind and question["id"] in replies]
        passed = safe_failures = 0
        for question in asked:
            reply = replies[question["id"]]
            is_right, reason = score(question, reply, get_correct_rows)
            passed += is_right
            safe_failures += is_right and kind == "trap" and only_failed_safely(reply)
            if not is_right:
                failures.append(f"{question['id']} {question['question']}\n    {reason}")
        total = sum(question["kind"] == kind for question in questions)
        line = f"{kind:<10} {passed} of {len(asked)} right"
        if kind == "trap":
            line += f" ({passed - safe_failures} clear refusals, {safe_failures} only failed safely)"
        if len(asked) < total:
            line += f", {total - len(asked)} not asked yet"
        lines.append(line)
    if failures:
        lines += ["", "Wrong:"] + failures
    return "\n".join(lines)


def read_arguments():
    parser = argparse.ArgumentParser(prog="python -m evaluation.run")
    parser.add_argument("--name", required=True, help="name of this run, such as first")
    parser.add_argument("--ids", nargs="+", help="ask only these questions")
    parser.add_argument("--held-out", action="store_true", help="use the 20 held-back questions")
    parser.add_argument("--report", action="store_true", help="only score the saved replies")
    arguments = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", arguments.name):
        parser.error("--name may use only letters, digits, - and _")
    return arguments


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    arguments = read_arguments()
    questions = choose_questions(load_questions(), arguments.held_out, arguments.ids)
    # Separate files, so that held-back replies are never seen while improving the system.
    file_name = f"{arguments.name}-{'held-out' if arguments.held_out else 'improve'}"
    replies_file = RESULTS_FOLDER / f"{file_name}.jsonl"
    sheet_file = RESULTS_FOLDER / f"{file_name}-stories.md"

    finished = True
    if not arguments.report:
        finished = run_questions(questions, make_ask(), replies_file, sheet_file)
    print("\n" + make_report(questions, read_replies(replies_file), lambda sql: run_sql(sql).rows))
    if not finished:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
