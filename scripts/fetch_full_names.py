"""Look up full player names on Wikidata by Cricinfo id (D-007 part 4).

Cricsheet only has short names such as 'V Kohli'. This writes
db/seed/player_full_names.csv, which is committed, so the lookup is a one-time
step and loading the database never needs the internet.

Wikidata's data is public domain (CC0).

Usage (after the full load):
    python -m scripts.fetch_full_names
"""

import csv
import json
import time
import urllib.parse
import urllib.request

from ingest.db import connect
from ingest.seeds import SEED_DIR

WIKIDATA_URL = "https://query.wikidata.org/sparql"
OUTPUT_FILE = SEED_DIR / "player_full_names.csv"
BATCH_SIZE = 100
TIMEOUT_SECONDS = 20
MAX_TRIES = 3
PAUSE_SECONDS = 1  # be polite to a free public service


def build_query(cricinfo_ids):
    """P2697 is Wikidata's property for the ESPNcricinfo player id."""
    id_list = " ".join(f'"{cricinfo_id}"' for cricinfo_id in cricinfo_ids)
    # Some names are stored under 'mul' (same in every language) instead of 'en'.
    return f"""
        SELECT ?cricinfo_id ?person ?personLabel WHERE {{
          VALUES ?cricinfo_id {{ {id_list} }}
          ?person wdt:P2697 ?cricinfo_id .
          SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en,mul". }}
        }}"""


def ask_wikidata(query):
    """Send one query and return its result rows."""
    request = urllib.request.Request(
        WIKIDATA_URL,
        data=urllib.parse.urlencode({"query": query}).encode("utf-8"),
        headers={
            "Accept": "application/sparql-results+json",
            "User-Agent": "player-name-lookup/1.0 (python-urllib)",
        },
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response)["results"]["bindings"]


def ask_with_retry(query):
    """The service sometimes stalls, so try a few times before giving up."""
    for attempt in range(1, MAX_TRIES + 1):
        try:
            return ask_wikidata(query)
        except OSError as error:  # covers timeouts and network errors
            print(f"Try {attempt} of {MAX_TRIES} failed: {error}")
            time.sleep(PAUSE_SECONDS * 5)
    raise SystemExit("Wikidata did not answer. Nothing was written; try again later.")


def read_names(result_rows):
    """Map each Cricinfo id to a list of (wikidata_id, full_name)."""
    names = {}
    for row in result_rows:
        wikidata_id = row["person"]["value"].rsplit("/", 1)[-1]
        full_name = row["personLabel"]["value"]
        # With no name to show, the label service returns the id itself.
        if full_name == wikidata_id:
            continue
        found = names.setdefault(row["cricinfo_id"]["value"], [])
        if (wikidata_id, full_name) not in found:
            found.append((wikidata_id, full_name))
    return names


def fetch_players():
    """Every loaded player, most balls batted or bowled first, so gaps in well-known players show."""
    with connect() as connection:
        return connection.execute(
            "SELECT p.player_id, p.name, p.cricinfo_id, count(d.match_id) AS balls"
            " FROM players p LEFT JOIN deliveries d ON p.player_id IN (d.batter_id, d.bowler_id)"
            " GROUP BY p.player_id ORDER BY balls DESC, p.player_id"
        ).fetchall()


def main():
    players = fetch_players()
    cricinfo_ids = [cricinfo_id for _, _, cricinfo_id, _ in players if cricinfo_id]

    names = {}
    for start in range(0, len(cricinfo_ids), BATCH_SIZE):
        batch = cricinfo_ids[start:start + BATCH_SIZE]
        names.update(read_names(ask_with_retry(build_query(batch))))
        time.sleep(PAUSE_SECONDS)

    found_rows = []
    missing = []
    for player_id, short_name, cricinfo_id, balls in players:
        matches = names.get(cricinfo_id, [])
        if not matches:
            missing.append(f"{short_name} ({balls} balls)")
            continue
        if len(matches) > 1:
            print(f"More than one Wikidata entry for {short_name}: {matches}")
        for wikidata_id, full_name in matches:
            found_rows.append([player_id, short_name, full_name, wikidata_id])

    found_rows.sort()
    with open(OUTPUT_FILE, "w", newline="", encoding="utf-8") as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["player_id", "cricsheet_name", "full_name", "wikidata_id"])
        writer.writerows(found_rows)

    print(f"Found {len(players) - len(missing)} of {len(players)} players.")
    print("Missing players with the most balls:", ", ".join(missing[:15]))


if __name__ == "__main__":
    main()
