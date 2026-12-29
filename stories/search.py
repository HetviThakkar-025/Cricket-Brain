"""Search the story text by keywords, after filtering by labels (D-008, D-011).

Usage:
    python -m stories.search "Malinga last over" --season 2019 --stage Final
    python -m stories.search "Gayle sixes" --team "Royal Challengers Bengaluru"
"""

import argparse

from psycopg.rows import dict_row

from ingest.db import connect

# plainto_tsquery wants every word to be present, and a question always has words
# the text lacks. With "or" instead, text with more of the words ranks higher.
SEARCH_SQL = """
WITH question AS (
    SELECT replace(plainto_tsquery('english', %(question)s)::text, ' & ', ' | ')::tsquery AS words
)
SELECT chunk_id, match_id, title, text, ts_rank(search_words, words) AS score
FROM story_chunks, question
WHERE search_words @@ words
  AND (%(season)s::integer IS NULL OR season = %(season)s)
  AND (%(stage)s::text IS NULL OR stage = %(stage)s)
  AND (%(phase)s::text IS NULL OR phase = %(phase)s)
  AND (%(team)s::text IS NULL OR %(team)s = ANY(franchises))
ORDER BY score DESC, chunk_id
LIMIT %(limit)s
"""


def search_chunks(connection, question, season=None, stage=None, phase=None, team=None, limit=5):
    """The best matching pieces of text, best first. team is the current franchise name."""
    values = {"question": question, "season": season, "stage": stage, "phase": phase,
              "team": team, "limit": limit}
    return connection.cursor(row_factory=dict_row).execute(SEARCH_SQL, values).fetchall()


def main():
    parser = argparse.ArgumentParser(description="Search the story text by keywords.")
    parser.add_argument("question")
    parser.add_argument("--season", type=int)
    parser.add_argument("--stage", help="for example Final or Eliminator")
    parser.add_argument("--phase", choices=["powerplay", "middle", "death", "super over"])
    parser.add_argument("--team", help="the team's current full name")
    options = parser.parse_args()

    with connect() as connection:
        connection.read_only = True
        found = search_chunks(connection, options.question, options.season, options.stage,
                              options.phase, options.team)
    if not found:
        print("Nothing found.")
    for place, chunk in enumerate(found, start=1):
        print(f"{place}. {chunk['title']}  (score {chunk['score']:.3f}, {chunk['chunk_id']})")


if __name__ == "__main__":
    main()
