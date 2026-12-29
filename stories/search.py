"""Search the story text by keywords and by meaning, after filtering by labels (D-008, D-011).

Usage:
    python -m stories.search "Malinga last over" --season 2019 --stage Final
    python -m stories.search "Gayle sixes" --team "Royal Challengers Bengaluru"
    python -m stories.search "a dramatic collapse" --by meaning
"""

import argparse

from psycopg.rows import dict_row

from ingest.db import connect
from stories.embed import MODEL, EmbeddingFailed, embed_texts
from stories.embed_chunks import to_vector_text
from stories.rerank import rerank

# How many results each kind of search gives to the merge.
CANDIDATES = 20
# The usual value for this method. It keeps one first place from beating two good places.
RANK_CONSTANT = 60

FILTERS = """
      (%(season)s::integer IS NULL OR s.season = %(season)s)
  AND (%(stage)s::text IS NULL OR s.stage = %(stage)s)
  AND (%(phase)s::text IS NULL OR s.phase = %(phase)s)
  AND (%(match_ids)s::integer[] IS NULL OR s.match_id = ANY(%(match_ids)s))
  AND (%(team)s::text IS NULL OR %(team)s = ANY(s.franchises))
"""

# plainto_tsquery wants every word to be present, and a question always has words
# the text lacks. With "or" instead, text with more of the words ranks higher.
KEYWORD_SQL = f"""
WITH question AS (
    SELECT replace(plainto_tsquery('english', %(question)s)::text, ' & ', ' | ')::tsquery AS words
)
SELECT s.chunk_id, s.match_id, s.title, s.text, s.other_names
FROM story_chunks s, question
WHERE s.search_words @@ words AND {FILTERS}
ORDER BY ts_rank(s.search_words, words) DESC, s.chunk_id
LIMIT %(limit)s
"""

# <=> is the cosine distance: the smaller it is, the closer the meaning.
MEANING_SQL = f"""
SELECT s.chunk_id, s.match_id, s.title, s.text, s.other_names
FROM story_chunks s
JOIN story_embeddings e ON e.chunk_id = s.chunk_id AND e.model = %(model)s
WHERE {FILTERS}
ORDER BY e.embedding <=> %(embedding)s::vector, s.chunk_id
LIMIT %(limit)s
"""


def make_values(labels, limit):
    """Every filter needs a value; None switches it off."""
    values = {"season": None, "stage": None, "phase": None, "team": None, "match_ids": None,
              "limit": limit}
    unknown = set(labels) - set(values)
    if unknown:
        raise ValueError(f"Unknown labels: {', '.join(sorted(unknown))}")
    return {**values, **labels}


def search_keywords(connection, question, limit=CANDIDATES, **labels):
    values = {**make_values(labels, limit), "question": question}
    return connection.cursor(row_factory=dict_row).execute(KEYWORD_SQL, values).fetchall()


def search_meaning(connection, embedding, limit=CANDIDATES, **labels):
    values = {**make_values(labels, limit), "embedding": to_vector_text(embedding), "model": MODEL}
    return connection.cursor(row_factory=dict_row).execute(MEANING_SQL, values).fetchall()


def merge_by_rank(result_lists, limit):
    """Reciprocal rank fusion: add 1 / (60 + place) for every list a chunk is in.

    Only places are used, because the scores of the two searches cannot be compared.
    """
    scores, chunks = {}, {}
    for results in result_lists:
        for place, chunk in enumerate(results, start=1):
            chunk_id = chunk["chunk_id"]
            chunks[chunk_id] = chunk
            scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (RANK_CONSTANT + place)
    best = sorted(scores, key=lambda chunk_id: (-scores[chunk_id], chunk_id))
    return [chunks[chunk_id] for chunk_id in best[:limit]]


def has_embeddings(connection):
    """False on a database without pgvector, such as the one on this computer."""
    return connection.execute("SELECT to_regclass('story_embeddings') IS NOT NULL").fetchone()[0]


def search_stories(connection, question, limit=5, embed=embed_texts, rerank=None, **labels):
    """Both searches merged. Returns (chunks, problem): with a problem, only keywords were used.

    rerank is off by default; pass stories.rerank.rerank to use it.
    """
    keyword_results = search_keywords(connection, question, **labels)
    if not has_embeddings(connection):
        return keyword_results[:limit], "This database has no embeddings."
    try:
        embedding = embed([question])[0]
    except EmbeddingFailed as error:
        return keyword_results[:limit], str(error)
    meaning_results = search_meaning(connection, embedding, **labels)
    if rerank is None:
        return merge_by_rank([keyword_results, meaning_results], limit), None
    merged = merge_by_rank([keyword_results, meaning_results], CANDIDATES)
    return rerank(question, merged)[:limit], None


def main():
    parser = argparse.ArgumentParser(description="Search the story text.")
    parser.add_argument("question")
    parser.add_argument("--by", choices=["both", "keywords", "meaning"], default="both")
    parser.add_argument("--season", type=int)
    parser.add_argument("--stage", help="for example Final or Eliminator")
    parser.add_argument("--phase", choices=["powerplay", "middle", "death", "super over"])
    parser.add_argument("--team", help="the team's current full name")
    parser.add_argument("--rerank", action="store_true", help="reorder the results with a second model")
    options = parser.parse_args()
    labels = {name: getattr(options, name) for name in ("season", "stage", "phase", "team")}

    with connect() as connection:
        connection.read_only = True
        problem = None
        if options.by == "keywords":
            found = search_keywords(connection, options.question, 5, **labels)
        elif options.by == "meaning":
            found = search_meaning(connection, embed_texts([options.question])[0], 5, **labels)
        else:
            found, problem = search_stories(connection, options.question,
                                            rerank=rerank if options.rerank else None, **labels)
    if problem:
        print(f"Keywords only: {problem}")
    if not found:
        print("Nothing found.")
    for place, chunk in enumerate(found, start=1):
        print(f"{place}. {chunk['title']}  ({chunk['chunk_id']})")


if __name__ == "__main__":
    main()
