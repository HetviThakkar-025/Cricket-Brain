"""Connect the story flow to the database and the models."""

from ask.model import ask_model
from ingest.db import connect_for_stories
from ingest.settings import STORIES_KEYS, load_db_settings


def stories_are_on():
    """Stories are switched on by setting STORIES_PASSWORD."""
    try:
        load_db_settings(STORIES_KEYS)
    except SystemExit:
        return False
    return True


def make_story_teller(players, only_model=None, connect=None, on_search_problem=None):
    """Return the tell_story function that answer_question needs.

    The evaluation passes the last two: connect opens another database, and
    on_search_problem(problem) is called when only the keyword search worked.
    """
    surnames = {player.name.split()[-1] for player in players}

    def ask_writer(messages, schema):
        # Free to use either model: writing needs nothing from the call that found the match,
        # and that call may have used up the first model's limit for this minute.
        return ask_model(messages, only_model, schema)

    def tell_story(question, match_ids):
        # Loading LangGraph takes seconds, so statistics questions do not wait for it.
        from stories.flow import answer_story
        from stories.search import search_stories

        connection = (connect or connect_for_stories)()
        try:
            # Without this, one transaction would stay open while the model writes.
            connection.autocommit = True

            def search(question, match_ids, limit):
                chunks, problem = search_stories(connection, question, limit, match_ids=match_ids)
                if problem and on_search_problem:
                    on_search_problem(problem)
                return chunks

            return answer_story(question, match_ids, search, ask_writer, surnames)
        finally:
            connection.close()

    return tell_story
