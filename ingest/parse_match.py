"""Turn one Cricsheet match file (already read as JSON) into rows for our tables.

No database here: the output is plain dicts and lists, so every rule can be
tested with small hand-made inputs. Team names stay as names; the loader
turns them into team ids, because those ids live in the database.

A structural problem (a missing required key, a name with no registry id)
raises MatchDataError, which blocks this match from loading (D-007).
"""

from ingest import rules


class MatchDataError(Exception):
    """A problem that stops one match from loading."""


def require(mapping, key, where):
    """Return mapping[key], or stop this match with a clear message."""
    if key not in mapping:
        raise MatchDataError(f"Missing required key '{key}' in {where}")
    return mapping[key]


def person_id(people, name, where):
    """Look up a person's Cricsheet id by the name used in this match."""
    if name not in people:
        raise MatchDataError(f"No registry id for '{name}' ({where})")
    return people[name]


def parse_match_row(match_id, info, people):
    dates = require(info, "dates", "info")
    venue_name = require(info, "venue", "info")
    venues = require(info["registry"], "venues", "info.registry")
    if venue_name not in venues:
        raise MatchDataError(f"No registry id for venue '{venue_name}'")

    teams = require(info, "teams", "info")
    if len(teams) != 2:
        raise MatchDataError(f"Expected 2 teams, found {len(teams)}")

    event = info.get("event", {})
    toss = info.get("toss", {})
    outcome = require(info, "outcome", "info")
    outcome_by = outcome.get("by", {})

    player_of_match_id = None
    if info.get("player_of_match"):
        player_of_match_id = person_id(people, info["player_of_match"][0], "player_of_match")

    return {
        "match_id": match_id,
        "season_label": str(require(info, "season", "info")),
        "season_year": int(dates[0][:4]),  # year of the first match date (confirmed definition)
        "start_date": dates[0],
        "end_date": dates[-1] if len(dates) > 1 else None,
        "event_name": event.get("name"),
        "match_number": event.get("match_number"),
        "event_stage": event.get("stage"),
        "gender": require(info, "gender", "info"),
        "match_type": require(info, "match_type", "info"),
        "team_type": require(info, "team_type", "info"),
        "overs_per_innings": info.get("overs"),
        "balls_per_over": require(info, "balls_per_over", "info"),
        "venue_id": venues[venue_name],
        "venue_name": venue_name,
        "city": info.get("city"),
        "team1_name": teams[0],
        "team2_name": teams[1],
        "toss_winner_name": toss.get("winner"),
        "toss_decision": toss.get("decision"),
        "outcome_winner_name": outcome.get("winner"),
        "outcome_eliminator_name": outcome.get("eliminator"),
        "outcome_result": outcome.get("result"),
        "outcome_method": outcome.get("method"),
        "win_by_runs": outcome_by.get("runs"),
        "win_by_wickets": outcome_by.get("wickets"),
        "player_of_match_id": player_of_match_id,
    }


def parse_match_players(info, people):
    """One row per player in each team's squad for this match."""
    rows = []
    for team_name, names in require(info, "players", "info").items():
        for name in names:
            rows.append({"player_id": person_id(people, name, "info.players"), "team_name": team_name})
    return rows


def other_team(teams, batting_team):
    if batting_team not in teams:
        raise MatchDataError(f"Batting team '{batting_team}' is not one of the match teams")
    return teams[1] if batting_team == teams[0] else teams[0]


def parse_delivery(match_id, innings_no, row_seq, over_index, delivery, people):
    """One delivery row. Optional keys become None (D-007 part 3)."""
    runs = require(delivery, "runs", f"innings {innings_no} row {row_seq}")
    extras = delivery.get("extras", {})
    where = f"innings {innings_no} row {row_seq}"
    return {
        "match_id": match_id,
        "innings_no": innings_no,
        "row_seq": row_seq,
        "over_index": over_index,
        "ball_label": require(delivery, "actual_delivery", where),
        "batter_id": person_id(people, require(delivery, "batter", where), where),
        "bowler_id": person_id(people, require(delivery, "bowler", where), where),
        "non_striker_id": person_id(people, require(delivery, "non_striker", where), where),
        "runs_batter": runs["batter"],
        "runs_extras": runs["extras"],
        "runs_total": runs["total"],
        "non_boundary": runs.get("non_boundary"),
        "extras_wides": extras.get("wides"),
        "extras_noballs": extras.get("noballs"),
        "extras_byes": extras.get("byes"),
        "extras_legbyes": extras.get("legbyes"),
        "extras_penalty": extras.get("penalty"),
    }


def parse_wickets(match_id, innings_no, row_seq, delivery, people):
    """Wicket rows and fielder rows for one delivery (usually none)."""
    wicket_rows = []
    fielder_rows = []
    where = f"innings {innings_no} row {row_seq} wicket"
    for wicket_seq, wicket in enumerate(delivery.get("wickets", []), start=1):
        kind = require(wicket, "kind", where)
        wicket_rows.append({
            "match_id": match_id,
            "innings_no": innings_no,
            "row_seq": row_seq,
            "wicket_seq": wicket_seq,
            "player_out_id": person_id(people, require(wicket, "player_out", where), where),
            "kind": kind,
            "is_bowler_wicket": rules.is_bowler_wicket(kind),
        })
        for fielder_seq, fielder in enumerate(wicket.get("fielders", []), start=1):
            fielder_rows.append({
                "match_id": match_id,
                "innings_no": innings_no,
                "row_seq": row_seq,
                "wicket_seq": wicket_seq,
                "fielder_seq": fielder_seq,
                "fielder_id": person_id(people, require(fielder, "name", where), where),
                "is_substitute": fielder.get("substitute", False),
            })
    return wicket_rows, fielder_rows


def parse_one_innings(match_id, innings_no, innings, teams, people):
    """Rows for one innings: the innings row, its deliveries, wickets and fielders."""
    batting_team = require(innings, "team", f"innings {innings_no}")
    is_super_over = innings.get("super_over", False)
    target = innings.get("target", {})
    powerplay = rules.powerplay_range(match_id, innings_no, innings.get("powerplays", []))

    innings_row = {
        "match_id": match_id,
        "innings_no": innings_no,
        "batting_team_name": batting_team,
        "bowling_team_name": other_team(teams, batting_team),
        "is_super_over": is_super_over,
        "target_runs": target.get("runs"),
        "target_overs": target.get("overs"),
        "has_miscounted_overs": "miscounted_overs" in innings,
    }

    delivery_rows = []
    wicket_rows = []
    fielder_rows = []
    extras_in_order = []
    row_seq = 0
    for over in innings.get("overs", []):
        over_index = over["over"]
        for row_in_over, delivery in enumerate(over["deliveries"], start=1):
            row_seq += 1
            row = parse_delivery(match_id, innings_no, row_seq, over_index, delivery, people)
            row["is_super_over"] = is_super_over
            row["phase"] = rules.phase_for((over_index, row_in_over), powerplay, is_super_over)
            delivery_rows.append(row)
            extras_in_order.append(delivery.get("extras", {}))

            new_wickets, new_fielders = parse_wickets(match_id, innings_no, row_seq, delivery, people)
            wicket_rows.extend(new_wickets)
            fielder_rows.extend(new_fielders)

    # Free hits depend on the row before, so they are set after the whole innings is read.
    for row, is_free_hit in zip(delivery_rows, rules.free_hit_flags(extras_in_order)):
        row["is_free_hit"] = is_free_hit

    return innings_row, delivery_rows, wicket_rows, fielder_rows, powerplay


def collect_player_ids(parsed):
    """Every person who played or fielded in this match, so the loader can add them.

    The registry also lists umpires and referees, so it is not used directly.
    """
    ids = {row["player_id"] for row in parsed["match_players"]}
    for row in parsed["deliveries"]:
        ids.update([row["batter_id"], row["bowler_id"], row["non_striker_id"]])
    ids.update(row["player_out_id"] for row in parsed["wickets"])
    ids.update(row["fielder_id"] for row in parsed["wicket_fielders"])
    if parsed["match"]["player_of_match_id"]:
        ids.add(parsed["match"]["player_of_match_id"])
    return ids


def parse_match(match_id, match_json):
    """Turn one match file into a dict of row lists, one list per table."""
    info = require(match_json, "info", "file")
    registry = require(info, "registry", "info")
    people = require(registry, "people", "info.registry")

    parsed = {
        "match": parse_match_row(match_id, info, people),
        "match_players": parse_match_players(info, people),
        "innings": [],
        "deliveries": [],
        "wickets": [],
        "wicket_fielders": [],
        "powerplays": {},
    }
    for innings_no, innings in enumerate(require(match_json, "innings", "file"), start=1):
        innings_row, deliveries, wickets, fielders, powerplay = parse_one_innings(
            match_id, innings_no, innings, info["teams"], people
        )
        parsed["innings"].append(innings_row)
        parsed["deliveries"].extend(deliveries)
        parsed["wickets"].extend(wickets)
        parsed["wicket_fielders"].extend(fielders)
        parsed["powerplays"][innings_no] = powerplay

    parsed["player_ids"] = collect_player_ids(parsed)
    return parsed
