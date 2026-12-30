"""Load the hand-written reference data: franchises, teams and franchise aliases.

The seed files live in db/seed/ (committed, unlike data/). Running this twice
changes nothing the second time, so it is safe to rerun.

Usage:
    python -m ingest.seeds
"""

import csv

from ingest.db import connect, forget_saved_answers
from ingest.settings import PROJECT_ROOT

SEED_DIR = PROJECT_ROOT / "db" / "seed"


def read_csv_rows(path):
    """Return the rows of a CSV file as a list of dicts keyed by the header."""
    with open(path, newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def find_seed_problems(franchise_names, team_rows, alias_rows):
    """Return a list of problems in the seed data; an empty list means it is valid.

    Checked before touching the database, so a typo in a CSV never half-loads.
    """
    problems = []

    seen_franchises = set()
    for name in franchise_names:
        if name in seen_franchises:
            problems.append(f"Franchise listed twice: {name}")
        seen_franchises.add(name)

    seen_teams = set()
    for row in team_rows:
        if row["team_name"] in seen_teams:
            problems.append(f"Team listed twice: {row['team_name']}")
        seen_teams.add(row["team_name"])
        if row["franchise_name"] not in seen_franchises:
            problems.append(f"Team {row['team_name']} points to unknown franchise {row['franchise_name']}")

    for row in alias_rows:
        if row["franchise_name"] not in seen_franchises:
            problems.append(f"Alias {row['alias']} points to unknown franchise {row['franchise_name']}")

    return problems


def build_alias_rows(team_rows, abbreviation_rows):
    """Every name that should find a franchise: its team names plus abbreviations.

    A user may type an old name ("Delhi Daredevils") or a short form ("DD");
    both must lead to the franchise.
    """
    aliases = []
    for row in team_rows:
        aliases.append((row["team_name"], row["franchise_name"]))
    for row in abbreviation_rows:
        aliases.append((row["alias"], row["franchise_name"]))
    return aliases


def insert_franchises(cursor, franchise_names):
    for name in franchise_names:
        cursor.execute(
            "INSERT INTO franchises (name) VALUES (%s) ON CONFLICT (name) DO NOTHING",
            (name,),
        )


def fetch_franchise_ids(cursor):
    """Map franchise name to its generated id, as stored in the database."""
    cursor.execute("SELECT name, franchise_id FROM franchises")
    return dict(cursor.fetchall())


def insert_teams(cursor, team_rows, franchise_ids):
    # DO UPDATE so that fixing a team's franchise in the CSV fixes the database too.
    for row in team_rows:
        cursor.execute(
            "INSERT INTO teams (name, franchise_id) VALUES (%s, %s)"
            " ON CONFLICT (name) DO UPDATE SET franchise_id = EXCLUDED.franchise_id",
            (row["team_name"], franchise_ids[row["franchise_name"]]),
        )


def insert_franchise_aliases(cursor, alias_pairs, franchise_ids):
    for alias, franchise_name in alias_pairs:
        cursor.execute(
            "INSERT INTO aliases (alias, entity_type, entity_id) VALUES (%s, 'franchise', %s)"
            " ON CONFLICT DO NOTHING",
            (alias, str(franchise_ids[franchise_name])),
        )


def main():
    franchise_names = [row["name"] for row in read_csv_rows(SEED_DIR / "franchises.csv")]
    team_rows = read_csv_rows(SEED_DIR / "teams.csv")
    abbreviation_rows = read_csv_rows(SEED_DIR / "franchise_aliases.csv")

    problems = find_seed_problems(franchise_names, team_rows, abbreviation_rows)
    if problems:
        raise SystemExit("Seed files have problems:\n" + "\n".join(problems))

    alias_pairs = build_alias_rows(team_rows, abbreviation_rows)

    # One transaction, so the three tables are never out of step.
    with connect() as connection:
        with connection.cursor() as cursor:
            insert_franchises(cursor, franchise_names)
            franchise_ids = fetch_franchise_ids(cursor)
            insert_teams(cursor, team_rows, franchise_ids)
            insert_franchise_aliases(cursor, alias_pairs, franchise_ids)
        forget_saved_answers(connection)

    print(f"Seeds loaded: {len(franchise_names)} franchises, {len(team_rows)} teams, "
          f"{len(alias_pairs)} franchise aliases.")


if __name__ == "__main__":
    main()
