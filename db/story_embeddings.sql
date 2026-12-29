-- What each piece of story text means, as 1,024 numbers (D-011).
-- Run by: python -m stories.embed_chunks. Needs the pgvector extension.

CREATE EXTENSION IF NOT EXISTS vector;

-- Not a column of story_chunks, and no foreign key to it: stories.load deletes and
-- rewrites those rows, and the embeddings of unchanged text must survive that.
CREATE TABLE IF NOT EXISTS story_embeddings (
    chunk_id   text PRIMARY KEY,
    text_hash  text NOT NULL,          -- of the text that was sent; a difference means the text changed
    model      text NOT NULL,          -- numbers from two models cannot be compared
    embedding  vector(1024) NOT NULL
);
