"""Load Cricsheet match files into Postgres, one transaction per match (D-007).

A file whose hash is unchanged is skipped. A new or changed file has its old
rows deleted and its new rows inserted together, so a match is never half-loaded.

Usage:
    python -m ingest.load                   load every match file
    python -m ingest.load 335982 392190     load only these matches
"""

import csv
import hashlib
import json
import sys
from collections import Counter

import psycopg
from psycopg.types.json import Jsonb

from ingest.checks import find_blocking_problems, find_warnings
from ingest.db import connect, forget_saved_answers
from ingest.parse_match import MatchDataError, parse_match
from ingest.settings import PROJECT_ROOT

DATA_DIR = PROJECT_ROOT / "data"
MATCH_DIR = DATA_DIR / "ipl_json"

# The columns we insert into each table. Generated columns are left out,
# because Postgres computes them itself (D-006).
TABLE_COLUMNS = {
    "matches": [
        "match_id", "season_label", "season_year", "start_date", "end_date", "event_name",
        "match_number", "event_stage", "gender", "match_type", "team_type", "overs_per_innings",
        "balls_per_over", "venue_id", "city", "team1_id", "team2_id", "toss_winner_id",
        "toss_decision", "outcome_winner_id", "outcome_eliminator_id", "outcome_result",
        "outcome_method", "win_by_runs", "win_by_wickets", "player_of_match_id",
    ],
    "match_players": ["match_id", "player_id", "team_id"],
    "innings": [
        "match_id", "innings_no", "batting_team_id", "bowling_team_id", "is_super_over",
        "target_runs", "target_overs", "has_miscounted_overs",
    ],
    "deliveries": [
        "match_id", "innings_no", "row_seq", "over_index", "ball_label", "batter_id", "bowler_id",
        "non_striker_id", "runs_batter", "runs_extras", "runs_total", "non_boundary",
        "extras_wides", "extras_noballs", "extras_byes", "extras_legbyes", "extras_penalty",
        "is_super_over", "is_free_hit", "phase",
    ],
    "wickets": [
        "match_id", "innings_no", "row_seq", "wicket_seq", "player_out_id", "kind", "is_bowler_wicket",
    ],
    "wicket_fielders": [
        "match_id", "innings_no", "row_seq", "wicket_seq", "fielder_seq", "fielder_id", "is_substitute",
    ],
}


# --- Reading files ----------------------------------------------------------

def read_register(path):
    """Read a Cricsheet register (people.csv or venues.csv) into a dict keyed by id."""
    with open(path, newline="", encoding="utf-8") as file:
        return {row["identifier"]: row for row in csv.DictReader(file)}


def parse_file(match_id, file_bytes):
    """Return (match_json, parsed). Any structural problem becomes a MatchDataError."""
    try:
        match_json = json.loads(file_bytes)
        return match_json, parse_match(match_id, match_json)
    except json.JSONDecodeError as error:
        raise MatchDataError(f"Not valid JSON: {error}")
    except KeyError as error:
        raise MatchDataError(f"Missing key {error}")


# --- Small database helpers -------------------------------------------------

def fetch_team_ids(cursor):
    """Map each seeded team name to its id."""
    cursor.execute("SELECT name, team_id FROM teams")
    return dict(cursor.fetchall())


def insert_rows(cursor, table, rows):
    """Insert a list of dicts. Extra keys in a dict are ignored."""
    columns = TABLE_COLUMNS[table]
    column_list = ", ".join(columns)
    # Only our own column names go into the SQL text; values are passed separately.
    placeholders = ", ".join(f"%({column})s" for column in columns)
    cursor.executemany(f"INSERT INTO {table} ({column_list}) VALUES ({placeholders})", rows)


def insert_alias(cursor, alias, entity_type, entity_id):
    cursor.execute(
        "INSERT INTO aliases (alias, entity_type, entity_id) VALUES (%s, %s, %s)"
        " ON CONFLICT DO NOTHING",
        (alias, entity_type, entity_id),
    )


# --- Players and venues: added or updated, never deleted ----------------------

def save_players(cursor, player_ids, names_in_match, people_register):
    """Add the players of this match, with every spelling of their name as an alias."""
    for player_id in sorted(player_ids):
        if player_id not in people_register:
            raise MatchDataError(f"Player id {player_id} is not in people.csv")
        person = people_register[player_id]
        cursor.execute(
            "INSERT INTO players (player_id, name, unique_name, cricinfo_id) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (player_id) DO UPDATE SET name = EXCLUDED.name,"
            " unique_name = EXCLUDED.unique_name, cricinfo_id = EXCLUDED.cricinfo_id",
            (player_id, person["name"], person["unique_name"], person["key_cricinfo"] or None),
        )
        insert_alias(cursor, person["name"], "player", player_id)

    for name, person_id in names_in_match.items():
        # The registry also lists umpires, who are not in player_ids.
        if person_id in player_ids:
            insert_alias(cursor, name, "player", person_id)


def save_venue(cursor, venue_id, name_in_match, venue_register):
    """Add the venue. Its display name is corrected later by update_venue_name."""
    if venue_id not in venue_register:
        raise MatchDataError(f"Venue id {venue_id} is not in venues.csv")
    cursor.execute(
        "INSERT INTO venues (venue_id, name) VALUES (%s, %s) ON CONFLICT DO NOTHING",
        (venue_id, name_in_match),
    )
    insert_alias(cursor, name_in_match, "venue", venue_id)
    insert_alias(cursor, venue_register[venue_id]["name"], "venue", venue_id)


def update_venue_name(cursor, venue_id):
    """Show the name used in the venue's most recent loaded match.

    Asking the database, instead of trusting the current file, gives the same
    name whatever order the files are loaded in.
    """
    cursor.execute(
        "SELECT match_id FROM matches WHERE venue_id = %s"
        " ORDER BY start_date DESC, match_id DESC LIMIT 1",
        (venue_id,),
    )
    latest_match_id = cursor.fetchone()[0]
    cursor.execute(
        "UPDATE venues SET name = (SELECT raw->'info'->>'venue' FROM source_files WHERE match_id = %s)"
        " WHERE venue_id = %s",
        (latest_match_id, venue_id),
    )


# --- Writing one match --------------------------------------------------------

def delete_match(cursor, match_id):
    """Remove an old version. Innings, deliveries and wickets go with the match row (CASCADE)."""
    cursor.execute("DELETE FROM matches WHERE match_id = %s", (match_id,))
    cursor.execute("DELETE FROM source_files WHERE match_id = %s", (match_id,))


def insert_source_file(cursor, match_id, file_name, file_hash, match_json):
    meta = match_json.get("meta", {})
    cursor.execute(
        "INSERT INTO source_files (match_id, file_name, file_hash, revision, data_version, raw)"
        " VALUES (%s, %s, %s, %s, %s, %s)",
        (match_id, file_name, file_hash, meta.get("revision"), meta.get("data_version"), Jsonb(match_json)),
    )


def add_team_ids(parsed, team_ids):
    """Fill in the team id columns, because the parser only knows team names."""
    match = parsed["match"]
    match["team1_id"] = team_ids[match["team1_name"]]
    match["team2_id"] = team_ids[match["team2_name"]]
    # These three can be None (for example a no-result has no winner).
    match["toss_winner_id"] = team_ids.get(match["toss_winner_name"])
    match["outcome_winner_id"] = team_ids.get(match["outcome_winner_name"])
    match["outcome_eliminator_id"] = team_ids.get(match["outcome_eliminator_name"])

    for row in parsed["match_players"]:
        row["match_id"] = match["match_id"]
        row["team_id"] = team_ids[row["team_name"]]
    for row in parsed["innings"]:
        row["batting_team_id"] = team_ids[row["batting_team_name"]]
        row["bowling_team_id"] = team_ids[row["bowling_team_name"]]


def write_match(cursor, parsed, match_json, file_name, file_hash, people_register, venue_register):
    """Replace one match. The caller wraps this in a transaction."""
    match = parsed["match"]
    match_id = match["match_id"]

    delete_match(cursor, match_id)
    names_in_match = match_json["info"]["registry"]["people"]
    save_players(cursor, parsed["player_ids"], names_in_match, people_register)
    save_venue(cursor, match["venue_id"], match["venue_name"], venue_register)

    # Parents before children, so every foreign key finds its row.
    insert_source_file(cursor, match_id, file_name, file_hash, match_json)
    insert_rows(cursor, "matches", [match])
    for table in ["match_players", "innings", "deliveries", "wickets", "wicket_fielders"]:
        insert_rows(cursor, table, parsed[table])

    update_venue_name(cursor, match["venue_id"])


def load_file(connection, path, people_register, venue_register):
    """Load one file. Returns (status, warnings); status is 'skipped' or 'loaded'.

    Raises MatchDataError if the match is blocked. Its old rows, if any, stay.
    """
    match_id = int(path.stem)
    file_bytes = path.read_bytes()
    file_hash = hashlib.sha256(file_bytes).hexdigest()

    # Leaving this block normally commits; an exception undoes everything inside it.
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SELECT file_hash FROM source_files WHERE match_id = %s", (match_id,))
        stored = cursor.fetchone()
        if stored and stored[0] == file_hash:
            return "skipped", []

        match_json, parsed = parse_file(match_id, file_bytes)
        team_ids = fetch_team_ids(cursor)
        problems = find_blocking_problems(parsed, team_ids)
        if problems:
            raise MatchDataError("; ".join(problems[:5]))

        add_team_ids(parsed, team_ids)
        write_match(cursor, parsed, match_json, path.name, file_hash, people_register, venue_register)
        forget_saved_answers(connection)
        return "loaded", find_warnings(parsed)


# --- Command line ---------------------------------------------------------------

def choose_files(match_ids):
    """The files for the given match ids, or every file when none are given."""
    if not match_ids:
        return sorted(MATCH_DIR.glob("*.json"))
    paths = [MATCH_DIR / f"{match_id}.json" for match_id in match_ids]
    missing = [path.name for path in paths if not path.exists()]
    if missing:
        raise SystemExit("No such match file: " + ", ".join(missing))
    return paths


def main():
    paths = choose_files(sys.argv[1:])
    people_register = read_register(DATA_DIR / "people.csv")
    venue_register = read_register(DATA_DIR / "venues.csv")
    counts = Counter()

    with connect() as connection:
        # Without autocommit, all the matches would share one big transaction.
        connection.autocommit = True
        for number, path in enumerate(paths, start=1):
            try:
                status, warnings = load_file(connection, path, people_register, venue_register)
            except (MatchDataError, psycopg.DataError, psycopg.IntegrityError) as error:
                # Only problems with this match's data; a lost connection still stops the run.
                status, warnings = "blocked", []
                print(f"BLOCKED {path.stem}: {error}")
            counts[status] += 1
            for warning in warnings:
                print(f"warning {path.stem}: {warning}")
            if number % 100 == 0:
                print(f"{number} of {len(paths)} files done")

    print(f"Loaded {counts['loaded']}, skipped {counts['skipped']}, blocked {counts['blocked']}.")
    if counts["blocked"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
