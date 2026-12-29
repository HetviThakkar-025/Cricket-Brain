"""Embeddings and the merged search (D-011). No test calls Cloudflare.

The database tests need pgvector and saved embeddings, so they are skipped on the
local database. To run them:  set CRICKET_ENV_FILE=.env.neon-dev
Whatever they write is rolled back.
"""

import openai
import pytest

from ingest.db import connect
from stories import embed as embed_module
from stories.embed import EmbeddingFailed, embed_texts
from stories.embed_chunks import embed_waiting, to_vector_text
from stories.search import has_embeddings, merge_by_rank, search_meaning, search_stories

FINAL_2019 = 1181768
DEATH_CHUNK = f"{FINAL_2019}-2-death"


def make_embedding(position):
    """All zeros except one place, so two different positions have nothing in common."""
    return [1.0 if index == position else 0.0 for index in range(1024)]


def chunks(*ids):
    return [{"chunk_id": chunk_id} for chunk_id in ids]


def ids_of(found):
    return [chunk["chunk_id"] for chunk in found]


def failing_embed(texts):
    raise EmbeddingFailed("RateLimitError (status 429)")


# --- Merging ------------------------------------------------------------------

def test_a_chunk_in_both_lists_wins():
    assert ids_of(merge_by_rank([chunks("a", "b"), chunks("c", "b")], limit=3)) == ["b", "a", "c"]


def test_merge_keeps_the_limit_and_accepts_empty_lists():
    assert ids_of(merge_by_rank([chunks("a", "b", "c"), []], limit=2)) == ["a", "b"]
    assert merge_by_rank([[], []], limit=5) == []


# --- Calling the service ------------------------------------------------------

def test_vector_text():
    assert to_vector_text([0.5, -1.0]) == "[0.5,-1.0]"


def test_missing_key_is_reported(monkeypatch):
    monkeypatch.setattr(embed_module, "read_secret", lambda name: None)
    with pytest.raises(EmbeddingFailed, match="not set"):
        embed_texts(["hello"])


def test_error_does_not_show_the_account_id(monkeypatch):
    class BrokenClient:
        def __init__(self, **settings):
            self.embeddings = self

        def create(self, **request):
            raise openai.OpenAIError("failed for account secret-id")

    monkeypatch.setattr(embed_module, "read_secret", lambda name: "secret-id")
    monkeypatch.setattr(openai, "OpenAI", BrokenClient)
    with pytest.raises(EmbeddingFailed) as caught:
        embed_texts(["hello"])
    assert "secret-id" not in str(caught.value)


# --- With the database --------------------------------------------------------

@pytest.fixture
def connection():
    connection = connect()
    yield connection
    connection.rollback()
    connection.close()


@pytest.fixture
def vector_connection(connection):
    if not has_embeddings(connection):
        pytest.skip("this database has no embeddings")
    return connection


def test_failed_service_leaves_keyword_search(connection):
    found, problem = search_stories(connection, "Malinga last over", embed=failing_embed, season=2019, stage="Final")
    assert found[0]["chunk_id"] == DEATH_CHUNK
    assert problem


def test_nearest_meaning_comes_first(vector_connection):
    vector_connection.execute("UPDATE story_embeddings SET embedding = %s::vector WHERE chunk_id = %s",
                              [to_vector_text(make_embedding(7)), DEATH_CHUNK])
    found = search_meaning(vector_connection, make_embedding(7), season=2019, stage="Final")
    assert found[0]["chunk_id"] == DEATH_CHUNK
    assert {chunk["match_id"] for chunk in found} == {FINAL_2019}  # the filter works here too


def test_only_missing_and_changed_text_is_embedded(vector_connection):
    sent = []

    def fake_embed(texts):
        sent.extend(texts)
        return [make_embedding(1) for _ in texts]

    vector_connection.execute("DELETE FROM story_embeddings WHERE chunk_id = %s", [DEATH_CHUNK])
    vector_connection.execute("UPDATE story_chunks SET text = 'changed' WHERE chunk_id = %s", [f"{FINAL_2019}-summary"])
    assert embed_waiting(vector_connection, only_playoffs=True, embed=fake_embed) == (2, 2, None)
    assert any(text.endswith("\nchanged") for text in sent)
    assert embed_waiting(vector_connection, only_playoffs=True, embed=fake_embed) == (0, 0, None)


def test_a_failure_is_reported_and_can_be_continued(vector_connection):
    vector_connection.execute("DELETE FROM story_embeddings WHERE chunk_id = %s", [DEATH_CHUNK])
    saved, waiting, problem = embed_waiting(vector_connection, only_playoffs=True, embed=failing_embed)
    assert (saved, waiting) == (0, 1)
    assert "429" in problem
