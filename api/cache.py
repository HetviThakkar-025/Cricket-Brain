"""Keep finished answers in memory, so a repeated question needs no model call (D-013).

The answers are lost when the server restarts. That is also when newly loaded
matches appear, so an old answer cannot outlive the data it came from.
"""

from threading import Lock


def make_key(question, choices):
    """The same question typed with other capitals or spaces gets the same key."""
    same_style = " ".join(question.lower().split())
    return same_style, tuple(sorted(choices.items()))


class AnswerCache:
    def __init__(self, max_answers):
        self.max_answers = max_answers
        self.replies = {}  # a dict remembers the order in which keys were added
        self.lock = Lock()  # FastAPI answers several requests at once, in threads

    def get(self, question, choices):
        """The saved reply, or None."""
        with self.lock:
            return self.replies.get(make_key(question, choices))

    def save(self, question, choices, reply):
        with self.lock:
            self.replies[make_key(question, choices)] = reply
            if len(self.replies) > self.max_answers:
                oldest = next(iter(self.replies))
                del self.replies[oldest]
