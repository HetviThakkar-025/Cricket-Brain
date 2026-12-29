-- The story text that a search can return (D-008). Run by: python -m stories.load
-- It is made from the match tables, so it can be deleted and written again.

CREATE TABLE IF NOT EXISTS story_chunks (
    chunk_id    text PRIMARY KEY,     -- for example '1181768-2-death'; stays the same after a reload
    source      text NOT NULL CHECK (source IN ('ball data', 'wikipedia')),
    -- A reloaded match loses its old text, so the text never describes old data.
    match_id    integer NOT NULL REFERENCES matches (match_id) ON DELETE CASCADE,

    -- Labels, to filter before searching.
    season      integer NOT NULL,
    stage       text,                 -- NULL for league matches
    innings_no  smallint,             -- NULL when the text covers the whole match
    phase       text CHECK (phase IN ('powerplay', 'middle', 'death', 'super over')),
    franchises  text[] NOT NULL,      -- current names, so RCB finds Bangalore and Bengaluru
    player_ids  text[] NOT NULL,      -- everyone who took part

    title       text NOT NULL,
    text        text NOT NULL,
    other_names text NOT NULL,        -- full names and nicknames, for searching and checking; never shown

    -- What keyword search reads. A word in the title counts most, in other_names least.
    search_words tsvector NOT NULL GENERATED ALWAYS AS (
        setweight(to_tsvector('english', title), 'A')
        || setweight(to_tsvector('english', text), 'B')
        || setweight(to_tsvector('english', other_names), 'D')
    ) STORED
);

CREATE INDEX IF NOT EXISTS story_chunks_search ON story_chunks USING gin (search_words);
