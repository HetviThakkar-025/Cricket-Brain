"""The web API and the web page: ask a question over HTTP (D-009, D-015).

Run it on this computer (the limits per day are off unless their settings are filled in):
    python -m uvicorn api.app:app

Then open http://127.0.0.1:8000 for the page, or /docs to try the API itself.
"""

import logging
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Annotated, Any

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from api.cache import AnswerCache, DatabaseAnswers
from api.limits import LimitReached, count_request, limits_are_on
from ask.__main__ import load_names
from ask.answer import FAILED, NEEDS_CHOICE, answer_question, choose_from, option_key
from ask.model import ModelFailed, make_asker
from ingest.settings import PROJECT_ROOT, LIMITS_KEYS, READER_KEYS, load_db_settings
from stories.tell import make_story_teller, stories_are_on

WEB_FOLDER = PROJECT_ROOT / "web"

MAX_QUESTION_LENGTH = 300
MAX_CHOICES = 5
MAX_CACHED_ANSWERS = 500
LIMIT_REACHED = "limit_reached"

# What the model wrote for questions that wait for a choice between names.
waiting_replies = AnswerCache(MAX_CACHED_ANSWERS)

logger = logging.getLogger("uvicorn.error")  # uvicorn already prints this one

Question = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)]
ShortText = Annotated[str, StringConstraints(max_length=100)]


class AskRequest(BaseModel):
    question: Question
    # The typed name and the key of the chosen option, for example {"Pandya": "<key>"}.
    choices: dict[ShortText, ShortText] = Field(default_factory=dict, max_length=MAX_CHOICES)


class NameOption(BaseModel):
    key: str    # what to send back in choices
    name: str
    also_known_as: list[str]
    matches: int | None  # helps to tell players apart; None for a team


class UnclearNameReply(BaseModel):
    typed: str
    kind: str
    options: list[NameOption]


class SourceReply(BaseModel):
    title: str
    text: str


class AskReply(BaseModel):
    status: str
    message: str = ""
    story: str = ""  # the answer to a story question, instead of columns and rows
    sources: list[SourceReply] = []  # the text the story is based on
    columns: list[str] = []
    rows: list[list[Any]] = []
    was_cut: bool = False  # True when there were more rows than we show
    notes: list[str] = []
    sql: str = ""
    unclear_names: list[UnclearNameReply] = []
    model: str = ""
    attempts: int = 0
    data_source: str = "Cricsheet"


def open_saved_answers(limits_on):
    """In the database when its login is set up, else in memory."""
    if limits_on:
        return DatabaseAnswers(load_db_settings(LIMITS_KEYS)["LIMITS_SALT"])
    return AnswerCache(MAX_CACHED_ANSWERS)


@asynccontextmanager
async def prepare(app):
    """Runs once at the start. A missing setting stops the server here, not during a question."""
    load_db_settings(READER_KEYS)
    # Names change only when new matches are loaded; restart the server after that.
    app.state.players, app.state.teams = load_names()
    app.state.stories_on = stories_are_on()
    app.state.limits_on = limits_are_on()
    app.state.answers = open_saved_answers(app.state.limits_on)
    yield


app = FastAPI(title="Cricket Brain", lifespan=prepare)
app.mount("/static", StaticFiles(directory=WEB_FOLDER), name="static")


def to_json_value(value):
    """Postgres decimals would become text in JSON, so send them as numbers."""
    if isinstance(value, Decimal):
        # sum() gives a decimal even for whole numbers; 972 should not become 972.0.
        has_no_decimals = value.as_tuple().exponent == 0
        return int(value) if has_no_decimals else float(value)
    return value


def describe_option(option):
    other_names = sorted(set(option.all_names) - {option.name})
    return NameOption(key=option_key(option), name=option.name, also_known_as=other_names,
                      matches=getattr(option, "matches", None))


def build_reply(answer):
    """Turn an Answer into the JSON reply."""
    reply = AskReply(status=answer.status, message=answer.message, notes=list(answer.name_notes),
                     model=answer.model_name, attempts=answer.attempts)
    if answer.model_notes:
        reply.notes.append(answer.model_notes)
    if answer.story:
        reply.story = answer.story
        reply.sources = [SourceReply(title=source["title"], text=source["text"]) for source in answer.sources]
        # The query only found the match, so its rows are not the answer.
        reply.sql = answer.result.sql if answer.result is not None else ""
    elif answer.result is not None:
        reply.columns = answer.result.columns
        reply.rows = [[to_json_value(value) for value in row] for row in answer.result.rows]
        reply.was_cut = answer.result.was_cut
        reply.sql = answer.result.sql
    for unclear in answer.unclear_names:
        options = [describe_option(option) for option in unclear.options]
        reply.unclear_names.append(UnclearNameReply(typed=unclear.typed, kind=unclear.kind, options=options))
    return reply


def make_asker_for(question, choices, count_use):
    """Return the function that asks the model.

    After a choice between names, the first call gives back what the model
    already wrote for this question. Only the name was missing, so asking again
    would waste quota. After a restart nothing is saved, and the model is asked.

    count_use() is called once, just before the model is first asked, so a reply
    that needs no model is free. It raises LimitReached when the day is used up.
    """
    ask_model = make_asker()
    saved = waiting_replies.get(question, {}) if choices else None
    is_counted = False

    def ask(messages):
        nonlocal saved, is_counted
        if saved is not None:
            reply, saved = saved, None  # a corrected retry must reach the model
            return reply
        if not is_counted:
            count_use()
            is_counted = True
        return ask_model(messages)

    return ask


@app.exception_handler(ModelFailed)
@app.exception_handler(psycopg.Error)
def service_unavailable(request: Request, error: Exception):
    """The details go to our log only: they can name keys, hosts and users."""
    logger.error("Question failed: %s: %s", type(error).__name__, error)
    reply = AskReply(status=FAILED, message="The service is not available right now. Please try again later.")
    return JSONResponse(reply.model_dump(), status_code=503)


@app.exception_handler(LimitReached)
def limit_reached(request: Request, error: LimitReached):
    reply = AskReply(status=LIMIT_REACHED, message=str(error))
    return JSONResponse(reply.model_dump(), status_code=429)


@app.get("/", include_in_schema=False)
def page():
    return FileResponse(WEB_FOLDER / "index.html")


@app.get("/health")
def health():
    return {"status": "ok"}


# A plain def, not async: the model call blocks, and FastAPI runs plain functions
# in separate threads so that other requests are not held up.
@app.post("/ask")
def ask(body: AskRequest, request: Request) -> AskReply:
    state = request.app.state
    saved_reply = state.answers.get(body.question, body.choices)
    if saved_reply is not None:
        return AskReply(**saved_reply)

    search_problems = []
    tell_story = None
    if state.stories_on:
        tell_story = make_story_teller(state.players, on_search_problem=search_problems.append)

    def count_use():
        if state.limits_on:
            count_request(request)

    answer = answer_question(body.question, make_asker_for(body.question, body.choices, count_use),
                             state.players, state.teams, choose_from(body.choices), tell_story=tell_story)
    if answer.status == NEEDS_CHOICE:
        waiting_replies.save(body.question, {}, (answer.model_reply, answer.model_name))
    reply = build_reply(answer)
    if answer.status == FAILED:
        # Not saved: another try may work. The visitor sees a plain message, the log has the cause.
        logger.warning("No answer: %s", answer.problem or answer.message)
    elif search_problems:
        # Not saved either: only the keyword search worked, so a later try may be better.
        logger.warning("Story search without meaning: %s", search_problems[0])
    else:
        state.answers.save(body.question, body.choices, reply.model_dump(mode="json"))
    return reply
