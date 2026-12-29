"""Ask the model for a short answer that uses only the given story text (D-011)."""

import json

INSTRUCTIONS = """You answer a question about an IPL match using only the numbered texts below the question.

- Use only facts in the texts. Do not add anything you remember about the match or the players.
- Copy numbers and names exactly as they are written. Do not calculate new numbers.
- Do not describe feelings, pressure, shots, pitch or crowd: the texts do not contain them.
- Write 2 to 4 short sentences, or up to 6 when the question asks about a whole match. Plain sentences only,
  no lists and no headings. Say which match it is.
- A score such as 148/7 means 148 runs for 7 wickets.
- enough: false when the texts do not contain what the question asks, or are about another match. Then leave
  answer empty. Never fill a gap with a guess.
- used: the numbers of the texts your answer is based on."""

ANSWER_SCHEMA = {
    "type": "object",
    "properties": {
        "enough": {"type": "boolean"},
        "answer": {"type": "string"},
        "used": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["enough", "answer", "used"],
    "additionalProperties": False,
}


class DraftInvalid(Exception):
    """The model's reply broke the agreed format. The message is sent back to it."""


def build_messages(question, chunks, problem=""):
    texts = [f"[{number}] {chunk['title']}\n{chunk['text']}" for number, chunk in enumerate(chunks, start=1)]
    content = f"Question: {question}\n\n" + "\n\n".join(texts)
    if problem:
        content += f"\n\nYour last answer was refused: {problem} Write a corrected answer."
    return [{"role": "system", "content": INSTRUCTIONS}, {"role": "user", "content": content}]


def read_draft(text, chunk_count):
    """Turn the model's text into a dict and check it."""
    try:
        draft = json.loads(text)
    except json.JSONDecodeError:
        raise DraftInvalid("The reply was not valid JSON.")
    if not isinstance(draft, dict) or not isinstance(draft.get("enough"), bool) \
            or not isinstance(draft.get("answer"), str) or not isinstance(draft.get("used"), list):
        raise DraftInvalid("A field is missing or has the wrong type.")
    if draft["enough"]:
        if not draft["answer"].strip():
            raise DraftInvalid("The answer is empty.")
        if not draft["used"] or any(number not in range(1, chunk_count + 1) for number in draft["used"]):
            raise DraftInvalid(f"'used' must name texts between 1 and {chunk_count}.")
    return draft
