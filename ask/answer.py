"""Answer one question: model, route, name lookup, checked SQL, result (D-009, D-010, D-016)."""

import json
import time
from dataclasses import dataclass, field

from ask.check_sql import SqlRejected
from ask.find_names import ASK, NOT_FOUND, find_player, find_team, split_words
from ask.placeholders import PLACEHOLDER, fill_placeholders, is_player
from ask.prompt import OUT_OF_SCOPE, ROUTES, STORY, build_messages, build_retry_messages
from ask.run_sql import QueryFailed, run_sql

MAX_ATTEMPTS = 2  # the first try and one corrected retry
LATEST_RETRY_SECONDS = 25  # a later retry would keep the user waiting too long

# Every Answer has exactly one of these.
ANSWERED = "answered"
NO_DATA = "no_data"
NEEDS_CHOICE = "needs_choice"
NOT_SUPPORTED = "not_supported"
SCOPE_REFUSED = "out_of_scope"
FAILED = "failed"


class ReplyInvalid(Exception):
    """The model's reply broke the agreed format. The message is sent back to it."""


class NameNotFound(Exception):
    """No player or team has this name. Only the user can fix this, so no retry."""


@dataclass
class UnclearName:
    typed: str     # the words in the question
    kind: str      # "player" or "team"
    options: list  # the Players or Teams it could mean


@dataclass
class Answer:
    status: str
    result: object = None    # the QueryResult, or None when there is no answer
    message: str = ""        # why there is no answer, in words for the user
    name_notes: list = field(default_factory=list)  # which player or team each name was taken as
    model_notes: str = ""    # how the model read an unclear question
    model_name: str = ""
    attempts: int = 0
    problem: str = ""        # the technical cause when both tries failed, for us and not for visitors
    unclear_names: list = field(default_factory=list)  # filled when the status is NEEDS_CHOICE
    model_reply: str = ""    # also for NEEDS_CHOICE: the model's text, to use again with the choice


def read_reply(text):
    """Turn the model's text into a dict and check the fields we rely on."""
    try:
        reply = json.loads(text)
    except json.JSONDecodeError:
        raise ReplyInvalid("The reply was not valid JSON.")
    if not isinstance(reply, dict):
        raise ReplyInvalid("The reply must be a JSON object.")

    expected = {"route": str, "reason": str, "names": list, "sql": str, "notes": str}
    for key, kind in expected.items():
        if not isinstance(reply.get(key), kind):
            raise ReplyInvalid(f"The field '{key}' is missing or has the wrong type.")
    if reply["route"] not in ROUTES:
        raise ReplyInvalid(f"The field 'route' must be one of {', '.join(ROUTES)}.")
    return reply


def check_name(name, question):
    """Refuse a name the model changed or made up."""
    if not isinstance(name, dict) or not PLACEHOLDER.fullmatch(str(name.get("placeholder"))):
        raise ReplyInvalid("Each placeholder must look like PLAYER_1 or TEAM_1.")
    typed = " ".join(split_words(str(name.get("name_in_question") or "")))
    if not typed or typed not in " ".join(split_words(question)):
        raise ReplyInvalid(f"'{name.get('name_in_question')}' is not in the question. "
                           f"Copy the name for {name['placeholder']} exactly as the question has it.")


def look_up_name(name, players, teams, choose):
    """Return (Player or Team, True if it was assumed), or an UnclearName when nobody chose."""
    typed = name["name_in_question"]
    if is_player(name["placeholder"]):
        kind = "player"
        found = find_player(typed, players)
    else:
        kind = "team"
        found = find_team(typed, teams, name.get("season"))

    if found.status == NOT_FOUND:
        raise NameNotFound(f"I could not find a {kind} called '{typed}'. Check the spelling or use the full name.")
    if found.status == ASK:
        choice = choose(typed, found.options)
        if choice is None:
            return UnclearName(typed, kind, found.options), False
        return choice, False
    return found.match, found.was_assumed


def option_key(option):
    """What identifies an option: the id of a player, because two can share a name, or a team's name."""
    return getattr(option, "player_id", option.name)


def choose_from(choices):
    """Return a choose function that uses choices sent along with the question.

    choices maps the typed name to an option key. A key that is not one of the
    real options is ignored, so the user is asked again.
    """
    wanted_keys = {" ".join(split_words(typed)): key for typed, key in choices.items()}

    def choose(typed, options):
        wanted = wanted_keys.get(" ".join(split_words(typed)))
        for option in options:
            if option_key(option) == wanted:
                return option
        return None

    return choose


def describe_unclear(unclear_names):
    parts = [f"'{name.typed}' matches more than one {name.kind}." for name in unclear_names]
    return " ".join(parts) + " Choose one, or ask again with the full name."


def has_no_data(rows):
    """True for no rows, and for the single empty row that sum() gives over nothing."""
    return all(value is None for row in rows for value in row)


def describe_name(typed, match, was_assumed):
    note = f"'{typed}' was taken as {match.name}"
    if was_assumed:
        note += " (other players share this name)"
    return note


def check_no_ids_shown(result, players):
    """Refuse a result that shows player ids, which mean nothing to the user."""
    player_ids = {player.player_id for player in players}
    for row in result.rows:
        if any(value in player_ids for value in row):
            raise SqlRejected("The result shows player ids. Select the player's name column instead.")


def true_notes(notes, sql):
    """Drop a note about a minimum when the SQL applies none, because it would be false."""
    if "minimum" in notes.lower() and ">" not in sql:
        return ""
    return notes


def refuse(reply, model_name, attempts):
    """The Answer for a question that is not a statistics question."""
    if reply["route"] == STORY:
        return Answer(NOT_SUPPORTED, message="Questions about how a match unfolded are not supported yet."
                      " You can ask for a statistic.", model_name=model_name, attempts=attempts)
    return Answer(SCOPE_REFUSED, message=f"The data cannot answer this. {reply['reason']}".strip(),
                  model_name=model_name, attempts=attempts)


def answer_question(question, ask_model, players, teams, choose, clock=time.monotonic):
    """Return an Answer.

    ask_model(messages) returns (text, model name). choose(typed, options) asks
    the user and returns one option or None. clock() gives the time in seconds.
    All are passed in, so the tests can use fakes and need no key.
    """
    started = clock()
    chosen = {}  # so that a retry does not ask the user the same thing twice

    def choose_once(typed, options):
        nonlocal started
        key = (typed.lower(), tuple(option.name for option in options))
        if key not in chosen:
            asked_at = clock()
            chosen[key] = choose(typed, options)
            started += clock() - asked_at  # the user's thinking time is not our delay
        return chosen[key]

    messages = build_messages(question)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        text, model_name = ask_model(messages)
        try:
            reply = read_reply(text)
            if reply["route"] in (STORY, OUT_OF_SCOPE):
                return refuse(reply, model_name, attempt)

            values, name_notes, unclear_names = {}, [], []
            for name in reply["names"]:
                check_name(name, question)
                match, was_assumed = look_up_name(name, players, teams, choose_once)
                if isinstance(match, UnclearName):
                    unclear_names.append(match)
                    continue
                values[name["placeholder"]] = match.player_id if is_player(name["placeholder"]) else match.name
                name_notes.append(describe_name(name["name_in_question"], match, was_assumed))

            if unclear_names:
                return Answer(NEEDS_CHOICE, message=describe_unclear(unclear_names), model_name=model_name,
                              attempts=attempt, unclear_names=unclear_names, model_reply=text)

            result = run_sql(fill_placeholders(reply["sql"], values))
            check_no_ids_shown(result, players)
            status = NO_DATA if has_no_data(result.rows) else ANSWERED
            return Answer(status, result, "", name_notes, true_notes(reply["notes"], result.sql),
                          model_name, attempt)
        except NameNotFound as error:
            return Answer(FAILED, message=str(error), model_name=model_name, attempts=attempt)
        except (ReplyInvalid, SqlRejected, QueryFailed) as error:
            last_error = str(error)
            messages = build_retry_messages(messages, text, error)
        if clock() - started > LATEST_RETRY_SECONDS:
            break

    return Answer(FAILED, message="I could not answer this. Try other words, or a simpler question.",
                  model_name=model_name, attempts=attempt, problem=last_error)
