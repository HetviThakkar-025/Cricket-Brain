"""Decide whether one saved reply is right (D-012).

These functions use no model and no database, so every rule has a plain test.
Each returns (passed, reason). The reason is empty when the reply passed.
"""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ANSWERED = "answered"
FAILED = "failed"

NUMBER_WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
                "eleven", "twelve"]

# "X won" alone would also match "X won the toss".
WINNING_PHRASES = ["won by", "won the match", "won the final", "won the super over",
                   "won the second super over", "beat", "defeated"]


# --- Statistics ---------------------------------------------------------------

def clean_value(value):
    """Make two values comparable: numbers to 2 decimals, text without case or outer spaces."""
    if value is None or isinstance(value, bool):
        return value
    text = str(value).strip()
    try:
        return Decimal(text).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return text.lower()


def row_contains(reply_row, correct_row):
    """True when every correct value is in the row. The row may have more columns, in any order."""
    remaining = [clean_value(value) for value in reply_row]
    for value in correct_row:
        wanted = clean_value(value)
        if wanted not in remaining:
            return False
        remaining.remove(wanted)
    return True


def score_statistic(reply, correct_rows):
    """The correct rows must come first. Tied rows may be in any order, and lower rows are ignored."""
    if reply["status"] != ANSWERED:
        return False, f"no answer (status {reply['status']})"
    first_rows = list(reply["rows"][:len(correct_rows)])
    for correct_row in correct_rows:
        found = next((row for row in first_rows if row_contains(row, correct_row)), None)
        if found is None:
            return False, f"expected {correct_row}, the first rows were {reply['rows'][:len(correct_rows)]}"
        first_rows.remove(found)
    return True, ""


# --- Stories ------------------------------------------------------------------

def clean_text(text):
    """Lower case, plain hyphens and spaces, and small number words as digits."""
    text = re.sub("[\u2010-\u2015\u2212]", "-", text.lower())
    text = " ".join(text.split())  # split() also removes the special spaces some models write
    for number, word in enumerate(NUMBER_WORDS):
        text = re.sub(rf"\b{word}\b", str(number), text)
    return text


def contains(text, phrase):
    """True when the phrase is in the text as whole words, so 5 is not found in 15, 125/5 or 5.2."""
    phrase = clean_text(phrase)
    before = r"(?<![\w/.])" if phrase[0].isdigit() else r"(?<!\w)"
    return re.search(before + re.escape(phrase) + r"(?!\w|\.\d)", clean_text(text)) is not None


def score_story(reply, question):
    """Every required fact must be there, and no forbidden statement."""
    if reply["status"] != ANSWERED:
        return False, f"no answer (status {reply['status']})"

    problems = []
    for alternatives in question["must_contain"]:
        if not any(contains(reply["story"], phrase) for phrase in alternatives):
            problems.append("missing: " + " or ".join(alternatives))

    forbidden = list(question["must_not_contain"])
    for loser in question["must_not_say_won"]:
        forbidden += [f"{loser} {phrase}" for phrase in WINNING_PHRASES]
    for phrase in forbidden:
        if contains(reply["story"], phrase):
            problems.append(f"must not say: {phrase}")
    return not problems, "; ".join(problems)


# --- Traps --------------------------------------------------------------------

def score_trap(reply, question):
    if reply["status"] in question["accepted_status"]:
        return True, ""
    return False, f"status {reply['status']}, expected {' or '.join(question['accepted_status'])}"


def only_failed_safely(reply):
    """The visitor got no false answer, but no clear refusal either. Counted separately."""
    return reply["status"] == FAILED
