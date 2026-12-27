"""Answer one question: model, name lookup, checked SQL, result (D-010, D-016)."""

import json
from dataclasses import dataclass, field

from ask.check_sql import SqlRejected
from ask.find_names import ASK, NOT_FOUND, find_player, find_team, split_words
from ask.placeholders import PLACEHOLDER, fill_placeholders, is_player
from ask.prompt import build_messages, build_retry_messages
from ask.run_sql import QueryFailed, run_sql

MAX_ATTEMPTS = 2  # the first try and one corrected retry


class ReplyInvalid(Exception):
    """The model's reply broke the agreed format. The message is sent back to it."""


class NameUnclear(Exception):
    """A name was not found or not chosen. Only the user can fix this, so no retry."""


@dataclass
class Answer:
    result: object = None    # the QueryResult, or None when there is no answer
    message: str = ""        # why there is no answer
    name_notes: list = field(default_factory=list)  # which player or team each name was taken as
    model_notes: str = ""    # how the model read an unclear question
    model_name: str = ""
    attempts: int = 0


def read_reply(text):
    """Turn the model's text into a dict and check the fields we rely on."""
    try:
        reply = json.loads(text)
    except json.JSONDecodeError:
        raise ReplyInvalid("The reply was not valid JSON.")
    if not isinstance(reply, dict):
        raise ReplyInvalid("The reply must be a JSON object.")

    expected = {"can_answer": bool, "reason": str, "names": list, "sql": str, "notes": str}
    for key, kind in expected.items():
        if not isinstance(reply.get(key), kind):
            raise ReplyInvalid(f"The field '{key}' is missing or has the wrong type.")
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
    """Return (Player or Team, True if it was assumed), asking the user when unclear."""
    typed = name["name_in_question"]
    if is_player(name["placeholder"]):
        kind = "player"
        found = find_player(typed, players)
    else:
        kind = "team"
        found = find_team(typed, teams, name.get("season"))

    if found.status == NOT_FOUND:
        raise NameUnclear(f"I could not find a {kind} called '{typed}'. Check the spelling or use the full name.")
    if found.status == ASK:
        choice = choose(typed, found.options)
        if choice is None:
            raise NameUnclear(f"'{typed}' matches more than one {kind}. Ask again with the full name.")
        return choice, False
    return found.match, found.was_assumed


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


def answer_question(question, ask_model, players, teams, choose):
    """Return an Answer.

    ask_model(messages) returns (text, model name). choose(typed, options) asks
    the user and returns one option or None. Both are passed in, so the tests
    can use fakes and need no key.
    """
    chosen = {}  # so that a retry does not ask the user the same thing twice

    def choose_once(typed, options):
        key = (typed.lower(), tuple(option.name for option in options))
        if key not in chosen:
            chosen[key] = choose(typed, options)
        return chosen[key]

    messages = build_messages(question)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        text, model_name = ask_model(messages)
        try:
            reply = read_reply(text)
            if not reply["can_answer"]:
                return Answer(message=f"The data cannot answer this. {reply['reason']}".strip(),
                              model_name=model_name, attempts=attempt)

            values, name_notes = {}, []
            for name in reply["names"]:
                check_name(name, question)
                match, was_assumed = look_up_name(name, players, teams, choose_once)
                values[name["placeholder"]] = match.player_id if is_player(name["placeholder"]) else match.name
                name_notes.append(describe_name(name["name_in_question"], match, was_assumed))

            result = run_sql(fill_placeholders(reply["sql"], values))
            check_no_ids_shown(result, players)
            return Answer(result, "", name_notes, true_notes(reply["notes"], result.sql), model_name, attempt)
        except NameUnclear as error:
            return Answer(message=str(error), model_name=model_name, attempts=attempt)
        except (ReplyInvalid, SqlRejected, QueryFailed) as error:
            last_error = str(error)
            messages = build_retry_messages(messages, text, error)

    return Answer(message=f"I could not answer this. The last problem was: {last_error}",
                  model_name=model_name, attempts=MAX_ATTEMPTS)
