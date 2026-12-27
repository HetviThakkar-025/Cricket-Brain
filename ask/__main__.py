"""Ask a cricket question from the command line.

Usage:
    python -m ask "How many sixes did Kohli hit in 2023?"
    python -m ask --model groq "How many sixes did Kohli hit in 2023?"
"""

import argparse
import sys

from ask.answer import answer_question
from ask.find_names import load_players, load_teams
from ask.model import PROVIDERS, ModelFailed, make_asker
from ingest.db import connect

MAX_OPTIONS = 10


def load_names():
    # Our own fixed SQL, so the main user is fine; read_only still blocks changes.
    connection = connect()
    try:
        connection.read_only = True
        return load_players(connection), load_teams(connection)
    finally:
        connection.close()


def choose_from_keyboard(typed, options):
    """Show a numbered list and return the chosen option, or None."""
    print(f"Which '{typed}' do you mean?")
    for number, option in enumerate(options[:MAX_OPTIONS], start=1):
        print(f"  {number}. {' / '.join(sorted(set(option.all_names)))}")
    if len(options) > MAX_OPTIONS:
        print(f"  ... and {len(options) - MAX_OPTIONS} more. For those, ask again with the full name.")
    try:
        text = input("Number (or Enter to stop): ").strip()
    except EOFError:
        return None
    if text.isdecimal() and 1 <= int(text) <= min(len(options), MAX_OPTIONS):
        return options[int(text) - 1]
    return None


def format_table(columns, rows):
    """Line up the columns so the rows are easy to read."""
    lines = [list(columns)]
    for row in rows:
        lines.append(["-" if value is None else str(value) for value in row])
    widths = [max(len(line[i]) for line in lines) for i in range(len(columns))]
    lines.insert(1, ["-" * width for width in widths])
    return "\n".join("  ".join(cell.ljust(width) for cell, width in zip(line, widths)).rstrip()
                     for line in lines)


def has_no_data(rows):
    """True for no rows, and for the single empty row that sum() gives over nothing."""
    return all(value is None for row in rows for value in row)


def format_answer(answer):
    if answer.result is None:
        return answer.message

    parts = []
    if has_no_data(answer.result.rows):
        parts.append("No matching data.")
    else:
        parts.append(format_table(answer.result.columns, answer.result.rows))
    if answer.result.was_cut:
        parts.append(f"Only the first {len(answer.result.rows)} rows are shown.")

    notes = [f"- {note}" for note in answer.name_notes]
    if answer.model_notes:
        notes.append(f"- {answer.model_notes}")
    if notes:
        parts.append("Notes:\n" + "\n".join(notes))
    parts.append("SQL:\n" + answer.result.sql)
    parts.append(f"Model: {answer.model_name}, attempts: {answer.attempts}. Data: Cricsheet.")
    return "\n\n".join(parts)


def main():
    # The Windows console may not use UTF-8, and a name could then stop the program.
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="python -m ask")
    parser.add_argument("question")
    parser.add_argument("--model", choices=[provider.name for provider in PROVIDERS],
                        help="use only this model (default: the first that is available)")
    arguments = parser.parse_args()

    players, teams = load_names()
    try:
        answer = answer_question(
            arguments.question, make_asker(arguments.model), players, teams, choose_from_keyboard,
        )
    except ModelFailed as error:
        raise SystemExit(str(error))
    print(format_answer(answer))


if __name__ == "__main__":
    main()
