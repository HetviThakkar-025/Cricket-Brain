"""Check that every number and name in an answer is in the text it came from (D-011).

This catches an invented score or player. It cannot catch a wrong claim made
only of right words, such as naming the wrong one of two bowlers.
"""

import re

NUMBER = re.compile(r"\d+(?:\.\d+)?")
WORD = re.compile(r"[^\W\d_][\w'’-]*")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")

# The source always writes "9 needed from 6 balls". An answer may say "needed 9 runs" or "9 runs were needed".
NEEDED_IN_SOURCE = re.compile(r"(\d+) needed from")
NEEDED_IN_ANSWER = re.compile(
    r"\b(?:need(?:ed|ing|s)?|requir(?:ed|ing|es?))\s+(?:only\s+|just\s+|another\s+)?(\d+)\b(?!\s+balls?)"
    r"|\b(\d+)\s+(?:more\s+)?(?:runs?\s+)?(?:were\s+|was\s+)?(?:needed|required)\b", re.IGNORECASE)

# "one" is left out, because it is also an ordinary word: "one of the bowlers".
NUMBER_WORDS = {word: str(number) for number, word in enumerate(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen"
    " seventeen eighteen nineteen twenty".split(), start=2)}


# At most one word in between: "five consecutive sixes".
BOUNDARIES = re.compile(rf"\b(\d+|{'|'.join(NUMBER_WORDS)})\s+(?:[a-z-]+\s+)?(fours|sixes)\b", re.IGNORECASE)


def words_in(text):
    """The words of a text, without 's at the end."""
    return [re.sub(r"['’]s?$", "", word) for word in WORD.findall(text)]


def find_unsupported_numbers(answer, source):
    known = set(NUMBER.findall(source))
    # The text writes boundaries as words: "hit a six", "2 fours".
    source_words = {word.lower() for word in words_in(source)}
    missing = [number for number in NUMBER.findall(answer) if number not in known]
    for word in words_in(answer):
        digits = NUMBER_WORDS.get(word.lower())
        if digits and digits not in known and word.lower() not in source_words:
            missing.append(word)
    return missing


def find_wrong_targets(answer, source):
    """Runs that the answer says were needed, when the source never says that number was needed.

    A small number is nearly always somewhere in the source, so finding it is not enough here.
    """
    known = set(NEEDED_IN_SOURCE.findall(source))
    claimed = [first or second for first, second in NEEDED_IN_ANSWER.findall(answer)]
    return [f"{number} needed" for number in claimed if number not in known]


def find_wrong_boundaries(answer, source):
    """Numbers of fours or sixes, such as "six consecutive sixes", that the source never gives.

    "six" is also the name of the shot, so the normal number check lets it pass.
    """
    known = set(BOUNDARIES.findall(source))
    missing = []
    for number, shot in BOUNDARIES.findall(answer):
        digits = NUMBER_WORDS.get(number.lower(), number)
        if (digits, shot) not in known:
            missing.append(f"{number} {shot}")
    return missing


def find_unsupported_names(answer, question, source, surnames):
    """Words with a capital letter that neither the text nor the question has.

    The first word of a sentence always has a capital, so there only a known
    surname counts as a name.
    """
    known = {word.lower() for word in words_in(source) + words_in(question)}
    missing = []
    for sentence in SENTENCE_END.split(answer):
        for position, word in enumerate(words_in(sentence)):
            if not word[:1].isupper() or word.lower() in known:
                continue
            if position > 0 or word in surnames:
                missing.append(word)
    return missing


def find_unsupported(answer, question, source, surnames, other_names=""):
    """Everything in the answer that has no support, without repeats.

    other_names holds the full names and short names of the teams and players in the
    source, so that CSK is accepted for Chennai Super Kings. Numbers never come from it.
    """
    missing = find_unsupported_numbers(answer, source)
    missing += find_wrong_targets(answer, source) + find_wrong_boundaries(answer, source)
    missing += find_unsupported_names(answer, question, source + " " + other_names, surnames)
    return list(dict.fromkeys(missing))
