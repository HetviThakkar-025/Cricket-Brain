"""Turn a name typed by a user into one player or one team (D-016).

The rules are plain functions that take a list of names, so they can be tested
without a database. load_players and load_teams read those lists from Postgres.

Try it from the command line:
    python -m ask.find_names player Kohli
    python -m ask.find_names team DC 2010
"""

import sys
from dataclasses import dataclass

from ingest.db import connect

FOUND = "found"
ASK = "ask"
NOT_FOUND = "not found"

# The top player must have at least this many times the matches of the next one.
CLEAR_LEAD = 5

# "SK" or "R" is a set of initials, not a first name.
SHORTEST_FIRST_NAME = 3

# Other shared names, such as Pune, always lead to a question. DC is common enough
# to settle from the season.
DECCAN_LAST_SEASON = 2012
DELHI_CAPITALS_FIRST_SEASON = 2019


@dataclass
class Player:
    player_id: str
    name: str        # the scorecard name, as the stats views show it
    all_names: list  # every name that can find this player
    matches: int


@dataclass
class Team:
    name: str        # the current name, as the stats views show it
    all_names: list


@dataclass
class NameResult:
    status: str             # FOUND, ASK or NOT_FOUND
    match: object = None    # the Player or Team, when FOUND
    options: list = None    # the choices to offer, when ASK
    was_assumed: bool = False  # True when others matched too, so the answer must say so


def split_words(name):
    """'M.S.  Dhoni' becomes ['ms', 'dhoni'], so typing style does not matter."""
    return name.lower().replace(".", "").split()


def is_complete_name(typed, words):
    return words == typed


def is_surname(typed, words):
    # Comparing the end of the name lets 'du Plessis' work as well as 'Kohli'.
    return len(words) > len(typed) and words[-len(typed):] == typed


def is_first_name(typed, words):
    if len(typed[0]) < SHORTEST_FIRST_NAME:
        return False
    return len(words) > len(typed) and words[:len(typed)] == typed


def players_matching(rule, typed, players):
    """Players with at least one name that fits the rule, most matches first."""
    matching = []
    for player in players:
        if any(rule(typed, split_words(name)) for name in player.all_names):
            matching.append(player)
    return sorted(matching, key=lambda player: player.matches, reverse=True)


def choose_player(matching):
    """Pick the only player, or a clear leader, or ask the user."""
    if len(matching) == 1:
        return NameResult(FOUND, match=matching[0])

    top, second = matching[0], matching[1]
    # Without the first check, two players with 0 matches would count as a clear lead.
    if top.matches > 0 and top.matches >= CLEAR_LEAD * second.matches:
        return NameResult(FOUND, match=top, was_assumed=True)
    return NameResult(ASK, options=matching)


def find_player(typed_name, players):
    """Try complete name, then surname, then first name; stop at the first that matches."""
    typed = split_words(typed_name)
    if not typed:
        return NameResult(NOT_FOUND)

    for rule in (is_complete_name, is_surname, is_first_name):
        matching = players_matching(rule, typed, players)
        if matching:
            return choose_player(matching)
    return NameResult(NOT_FOUND)


def team_for_dc(season):
    """The team DC meant in a season, or None when the season does not settle it."""
    if season is None:
        return None
    if season <= DECCAN_LAST_SEASON:
        return "Deccan Chargers"
    if season >= DELHI_CAPITALS_FIRST_SEASON:
        return "Delhi Capitals"
    return None


def find_team(typed_name, teams, season=None):
    """Find a team by its complete name, an old name or a short form such as CSK."""
    typed = split_words(typed_name)
    matching = []
    for team in teams:
        if any(split_words(name) == typed for name in team.all_names):
            matching.append(team)

    if not matching:
        return NameResult(NOT_FOUND)
    if len(matching) == 1:
        return NameResult(FOUND, match=matching[0])

    if typed == ["dc"]:
        wanted = team_for_dc(season)
        for team in matching:
            if team.name == wanted:
                return NameResult(FOUND, match=team)
    return NameResult(ASK, options=matching)


def load_players(connection):
    rows = connection.execute(
        "SELECT p.player_id, p.name,"
        " ARRAY(SELECT alias FROM aliases a"
        "       WHERE a.entity_type = 'player' AND a.entity_id = p.player_id),"
        " (SELECT count(*) FROM match_players mp WHERE mp.player_id = p.player_id)"
        " FROM players p"
    ).fetchall()
    return [Player(player_id, name, [name] + aliases, matches)
            for player_id, name, aliases, matches in rows]


def load_teams(connection):
    rows = connection.execute(
        "SELECT f.name,"
        " ARRAY(SELECT alias FROM aliases a"
        "       WHERE a.entity_type = 'franchise' AND a.entity_id = f.franchise_id::text)"
        " FROM franchises f ORDER BY f.name"
    ).fetchall()
    return [Team(name, [name] + aliases) for name, aliases in rows]


def describe(result):
    """One or more lines of text for the command line."""
    if result.status == NOT_FOUND:
        return "Not found."
    if result.status == FOUND:
        note = " (assumed: other players share this name)" if result.was_assumed else ""
        return f"Found: {result.match.name}{note}"
    lines = ["Which one?"]
    for option in result.options:
        lines.append("  " + " / ".join(sorted(set(option.all_names))))
    return "\n".join(lines)


def main():
    if len(sys.argv) < 3 or sys.argv[1] not in ("player", "team"):
        raise SystemExit("Usage: python -m ask.find_names player NAME | team NAME [SEASON]")
    kind, words = sys.argv[1], sys.argv[2:]

    # The reader user cannot see the aliases table. This SQL is ours, not the
    # model's, so the main user is fine, and read_only still blocks any change.
    connection = connect()
    try:
        connection.read_only = True
        if kind == "player":
            result = find_player(" ".join(words), load_players(connection))
        else:
            season = None
            if len(words) > 1 and words[-1].isdigit():
                season = int(words.pop())
            result = find_team(" ".join(words), load_teams(connection), season)
    finally:
        connection.close()
    print(describe(result))


if __name__ == "__main__":
    main()
