"""Parse and check every match file without touching the database.

Reads one file at a time, so memory stays small. Prints totals to compare
with the known counts in docs/01-data-exploration.md, then any problems.

Usage:
    python -m ingest.dry_run
"""

import json
from collections import Counter

from ingest.checks import find_blocking_problems, find_warnings
from ingest.parse_match import MatchDataError, parse_match
from ingest.seeds import SEED_DIR, read_csv_rows
from ingest.settings import PROJECT_ROOT

MATCH_DIR = PROJECT_ROOT / "data" / "ipl_json"


def main():
    known_team_names = {row["team_name"] for row in read_csv_rows(SEED_DIR / "teams.csv")}
    totals = Counter()
    phases = Counter()
    blocked = []
    warnings = []

    for path in sorted(MATCH_DIR.glob("*.json")):
        match_id = int(path.stem)
        with open(path, encoding="utf-8") as file:
            match_json = json.load(file)
        try:
            parsed = parse_match(match_id, match_json)
        except MatchDataError as error:
            blocked.append(f"{match_id}: {error}")
            continue

        for problem in find_blocking_problems(parsed, known_team_names):
            blocked.append(f"{match_id}: {problem}")
        for warning in find_warnings(parsed):
            warnings.append(f"{match_id}: {warning}")

        totals["matches"] += 1
        for table in ["innings", "deliveries", "wickets", "wicket_fielders", "match_players"]:
            totals[table] += len(parsed[table])
        totals["bowler wickets"] += sum(row["is_bowler_wicket"] for row in parsed["wickets"])
        totals["free hits"] += sum(row["is_free_hit"] for row in parsed["deliveries"])
        phases.update(str(row["phase"]) for row in parsed["deliveries"])

    print("Totals:", dict(totals))
    print("Phases:", dict(phases))
    print(f"Blocking problems: {len(blocked)}")
    for message in blocked[:10]:
        print("  ", message)
    print(f"Warnings: {len(warnings)}")
    for message in warnings[:10]:
        print("  ", message)


if __name__ == "__main__":
    main()
