"""Save an embedding for every piece of story text that has none yet (D-011).

It saves after every batch, so it can stop at any time and continue later.
Text that has not changed is never sent again.

Usage:
    python -m stories.embed_chunks --playoffs    only finals and playoffs
    python -m stories.embed_chunks               everything, playoffs first
"""

import sys

from ingest.db import connect, forget_saved_answers
from ingest.settings import PROJECT_ROOT
from stories.embed import MODEL, EmbeddingFailed, embed_texts

TABLE_FILE = PROJECT_ROOT / "db" / "story_embeddings.sql"
BATCH_SIZE = 50

# New text, changed text, or text embedded by another model. League matches have no stage.
WAITING_SQL = """
SELECT s.chunk_id, s.title || E'\\n' || s.text
FROM story_chunks s
LEFT JOIN story_embeddings e ON e.chunk_id = s.chunk_id
    AND e.text_hash = md5(s.title || E'\\n' || s.text) AND e.model = %s
WHERE e.chunk_id IS NULL AND (s.stage IS NOT NULL OR NOT %s)
ORDER BY (s.stage IS NULL), s.season DESC, s.chunk_id
"""

SAVE_SQL = """
INSERT INTO story_embeddings (chunk_id, text_hash, model, embedding)
VALUES (%s, md5(%s), %s, %s::vector)
ON CONFLICT (chunk_id) DO UPDATE
SET text_hash = EXCLUDED.text_hash, model = EXCLUDED.model, embedding = EXCLUDED.embedding
"""


def to_vector_text(embedding):
    """pgvector reads a vector written as [0.1,0.2]."""
    return "[" + ",".join(str(number) for number in embedding) + "]"


def save_embeddings(connection, batch, embeddings):
    rows = [(chunk_id, text, MODEL, to_vector_text(embedding))
            for (chunk_id, text), embedding in zip(batch, embeddings, strict=True)]
    with connection.cursor() as cursor:
        cursor.executemany(SAVE_SQL, rows)


def embed_waiting(connection, only_playoffs=False, embed=embed_texts):
    """Embed what is missing. Returns (saved, waiting, problem or None)."""
    waiting = connection.execute(WAITING_SQL, [MODEL, only_playoffs]).fetchall()
    saved = 0
    for start in range(0, len(waiting), BATCH_SIZE):
        batch = waiting[start:start + BATCH_SIZE]
        try:
            embeddings = embed([text for _, text in batch])
        except EmbeddingFailed as error:
            return saved, len(waiting), str(error)
        # Its own transaction, so a later failure does not undo this batch.
        with connection.transaction():
            save_embeddings(connection, batch, embeddings)
            forget_saved_answers(connection)
        saved += len(batch)
    return saved, len(waiting), None


def main():
    only_playoffs = "--playoffs" in sys.argv[1:]
    with connect() as connection:
        connection.autocommit = True
        connection.execute(TABLE_FILE.read_text(encoding="utf-8"))
        saved, waiting, problem = embed_waiting(connection, only_playoffs)
        # Text of matches that were removed.
        connection.execute("DELETE FROM story_embeddings e WHERE NOT EXISTS"
                           " (SELECT 1 FROM story_chunks s WHERE s.chunk_id = e.chunk_id)")
    print(f"Saved {saved} of {waiting} embeddings that were missing.")
    if problem:
        raise SystemExit(f"Stopped: {problem}. Run it again later to continue.")


if __name__ == "__main__":
    main()
