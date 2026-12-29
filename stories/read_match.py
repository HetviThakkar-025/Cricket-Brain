"""Read matches from the database, as plain dicts for the text templates."""

from psycopg.rows import dict_row

# Team names are the names at the time of the match, because this is a story of that day.
MATCH_SQL = """
SELECT m.match_id, m.season_year AS season, m.start_date, m.event_stage AS stage, m.match_number,
       v.name AS venue, m.city, t1.name AS team1, t2.name AS team2,
       toss.name AS toss_winner, m.toss_decision,
       winner.name AS winner, eliminator.name AS super_over_winner,
       m.outcome_result, m.outcome_method, m.win_by_runs, m.win_by_wickets,
       p.name AS player_of_match,
       f1.name AS franchise1, f2.name AS franchise2,
       ARRAY(SELECT player_id FROM match_players mp WHERE mp.match_id = m.match_id ORDER BY player_id) AS player_ids
FROM matches m
JOIN venues v ON v.venue_id = m.venue_id
JOIN teams t1 ON t1.team_id = m.team1_id
JOIN teams t2 ON t2.team_id = m.team2_id
JOIN franchises f1 ON f1.franchise_id = t1.franchise_id
JOIN franchises f2 ON f2.franchise_id = t2.franchise_id
LEFT JOIN teams toss ON toss.team_id = m.toss_winner_id
LEFT JOIN teams winner ON winner.team_id = m.outcome_winner_id
LEFT JOIN teams eliminator ON eliminator.team_id = m.outcome_eliminator_id
LEFT JOIN players p ON p.player_id = m.player_of_match_id
WHERE m.match_id = ANY(%s)
ORDER BY m.start_date, m.match_id
"""

INNINGS_SQL = """
SELECT i.match_id, i.innings_no, i.is_super_over, i.target_runs, i.target_overs, bat.name AS batting_team
FROM innings i
JOIN teams bat ON bat.team_id = i.batting_team_id
WHERE i.match_id = ANY(%s)
ORDER BY i.match_id, i.innings_no
"""

BALLS_SQL = """
SELECT d.match_id, d.innings_no, d.row_seq, d.over_index, d.phase, d.runs_batter, d.runs_extras, d.runs_total,
       COALESCE(d.extras_wides, 0) AS wides, COALESCE(d.extras_noballs, 0) AS noballs,
       COALESCE(d.extras_byes, 0) AS byes, COALESCE(d.extras_legbyes, 0) AS legbyes,
       COALESCE(d.extras_penalty, 0) AS penalty,
       d.is_legal_ball, d.counts_as_ball_faced, d.is_four, d.is_six,
       d.batter_id, batter.name AS batter, d.bowler_id, bowler.name AS bowler,
       d.non_striker_id
FROM deliveries d
JOIN players batter ON batter.player_id = d.batter_id
JOIN players bowler ON bowler.player_id = d.bowler_id
WHERE d.match_id = ANY(%s)
ORDER BY d.match_id, d.innings_no, d.row_seq
"""

WICKETS_SQL = """
SELECT w.match_id, w.innings_no, w.row_seq, w.wicket_seq, w.kind, w.is_bowler_wicket, w.player_out_id,
       p.name AS player_out
FROM wickets w
JOIN players p ON p.player_id = w.player_out_id
WHERE w.match_id = ANY(%s)
ORDER BY w.match_id, w.innings_no, w.row_seq, w.wicket_seq
"""

FIELDERS_SQL = """
SELECT f.match_id, f.innings_no, f.row_seq, f.wicket_seq, f.fielder_id, p.name, f.is_substitute
FROM wicket_fielders f
JOIN players p ON p.player_id = f.fielder_id
WHERE f.match_id = ANY(%s)
ORDER BY f.match_id, f.innings_no, f.row_seq, f.wicket_seq, f.fielder_seq
"""


def read_matches(connection, match_ids):
    """Return a list of (match, innings_list), oldest match first.

    Each innings has its "balls", each ball its "wickets", each wicket its "fielders".
    Many matches are read at once, because every query to a hosted database costs a trip.
    """
    cursor = connection.cursor(row_factory=dict_row)
    match_ids = list(match_ids)
    matches = cursor.execute(MATCH_SQL, [match_ids]).fetchall()
    all_innings = cursor.execute(INNINGS_SQL, [match_ids]).fetchall()
    balls = cursor.execute(BALLS_SQL, [match_ids]).fetchall()
    wickets = cursor.execute(WICKETS_SQL, [match_ids]).fetchall()
    fielders = cursor.execute(FIELDERS_SQL, [match_ids]).fetchall()

    innings_of_match = {match["match_id"]: [] for match in matches}
    innings_by_key = {}
    for innings in all_innings:
        innings["balls"] = []
        innings_by_key[innings["match_id"], innings["innings_no"]] = innings
        innings_of_match[innings["match_id"]].append(innings)

    ball_by_key = {}
    for ball in balls:
        ball["wickets"] = []
        ball_by_key[ball["match_id"], ball["innings_no"], ball["row_seq"]] = ball
        innings_by_key[ball["match_id"], ball["innings_no"]]["balls"].append(ball)

    wicket_by_key = {}
    for wicket in wickets:
        wicket["fielders"] = []
        ball_key = (wicket["match_id"], wicket["innings_no"], wicket["row_seq"])
        wicket_by_key[*ball_key, wicket["wicket_seq"]] = wicket
        ball_by_key[ball_key]["wickets"].append(wicket)

    for fielder in fielders:
        key = (fielder["match_id"], fielder["innings_no"], fielder["row_seq"], fielder["wicket_seq"])
        wicket_by_key[key]["fielders"].append(fielder)

    return [(match, innings_of_match[match["match_id"]]) for match in matches]


def read_match(connection, match_id):
    """Return (match, innings_list) for one match, or None when it does not exist."""
    found = read_matches(connection, [match_id])
    return found[0] if found else None
