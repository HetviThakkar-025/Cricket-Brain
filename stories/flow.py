"""The story flow: search, write, check, and correct once (corrective RAG, D-011).

    search -> write -> check -> done
      ^         ^        |
      |         +--------+  the answer had an error: write it again
      +-- widen <--------+  the text was not enough: search wider

Only one correction is made. If that fails too, the user is told so.
"""

from dataclasses import dataclass, field
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from stories.support import find_unsupported
from stories.write_answer import ANSWER_SCHEMA, DraftInvalid, build_messages, read_draft

FIRST_LIMIT = 5
WIDE_LIMIT = 8  # more would not fit in the free limit of tokens per minute
MAX_TRIES = 2

GOOD = "good"
NOT_ENOUGH = "not enough"
WRONG = "wrong"


@dataclass
class StoryResult:
    outcome: str                                # GOOD, NOT_ENOUGH or WRONG
    text: str = ""
    sources: list = field(default_factory=list)  # the chunks the answer is based on
    model_name: str = ""
    tries: int = 0
    problem: str = ""                           # the technical cause, for us and not for visitors


class StoryState(TypedDict):
    """What the steps pass to each other."""
    question: str
    match_ids: list | None   # None searches every match
    limit: int
    chunks: list
    reply: str               # the model's text
    model_name: str
    tries: int
    outcome: str
    answer: str
    sources: list
    problem: str


def build_flow(search, ask_model, surnames):
    """Return the finished graph.

    search(question, match_ids, limit) returns chunks. ask_model(messages, schema)
    returns (text, model name). Both are passed in, so tests can use fakes.
    """

    def search_step(state):
        chunks = search(state["question"], state["match_ids"], state["limit"])
        found_nothing_new = len(chunks) <= len(state["chunks"])
        return {"chunks": chunks, "outcome": NOT_ENOUGH if found_nothing_new else ""}

    def write_step(state):
        messages = build_messages(state["question"], state["chunks"], state["problem"])
        reply, model_name = ask_model(messages, ANSWER_SCHEMA)
        return {"reply": reply, "model_name": model_name, "tries": state["tries"] + 1}

    def check_step(state):
        try:
            draft = read_draft(state["reply"], len(state["chunks"]))
        except DraftInvalid as error:
            return {"outcome": WRONG, "problem": str(error)}
        if not draft["enough"]:
            return {"outcome": NOT_ENOUGH, "problem": ""}

        sources = [state["chunks"][number - 1] for number in dict.fromkeys(draft["used"])]
        source_text = "\n".join(chunk["title"] + "\n" + chunk["text"] for chunk in sources)
        other_names = " ".join(chunk["other_names"] for chunk in sources)
        missing = find_unsupported(draft["answer"], state["question"], source_text, surnames, other_names)
        if missing:
            return {"outcome": WRONG, "problem": f"These are not in the texts you used: {', '.join(missing)}."}
        return {"outcome": GOOD, "answer": draft["answer"].strip(), "sources": sources, "problem": ""}

    def widen_step(state):
        return {"limit": WIDE_LIMIT}

    def after_search(state):
        return END if state["outcome"] == NOT_ENOUGH else "write"

    def after_check(state):
        if state["outcome"] == GOOD or state["tries"] >= MAX_TRIES:
            return END
        return "widen" if state["outcome"] == NOT_ENOUGH else "write"

    graph = StateGraph(StoryState)
    graph.add_node("search", search_step)
    graph.add_node("write", write_step)
    graph.add_node("check", check_step)
    graph.add_node("widen", widen_step)
    graph.add_edge(START, "search")
    graph.add_conditional_edges("search", after_search, ["write", END])
    graph.add_edge("write", "check")
    graph.add_conditional_edges("check", after_check, ["widen", "write", END])
    graph.add_edge("widen", "search")
    return graph.compile()


def answer_story(question, match_ids, search, ask_model, surnames):
    """Run the flow for one question and return a StoryResult."""
    flow = build_flow(search, ask_model, surnames)
    end = flow.invoke({
        "question": question, "match_ids": match_ids, "limit": FIRST_LIMIT, "chunks": [], "reply": "",
        "model_name": "", "tries": 0, "outcome": "", "answer": "", "sources": [], "problem": "",
    })
    return StoryResult(end["outcome"], end["answer"], end["sources"], end["model_name"], end["tries"], end["problem"])
