"""Read one match from the database, as plain dicts for the text templates."""

from psycopg.rows import dict_row

# Team names are the names at the time of the match, because this is a story of that day.
MATCH_SQL = """
SELECT m.match_id, m.season_year AS season, m.start_date, m.event_stage AS stage, m.match_number,
       v.name AS venue, m.city, t1.name AS team1, t2.name AS team2,
       toss.name AS toss_winner, m.toss_decision,
       winner.name AS winner, eliminator.name AS super_over_winner,
       m.outcome_result, m.outcome_method, m.win_by_runs, m.win_by_wickets,
       p.name AS player_of_match
FROM matches m
JOIN venues v ON v.venue_id = m.venue_id
JOIN teams t1 ON t1.team_id = m.team1_id
JOIN teams t2 ON t2.team_id = m.team2_id
LEFT JOIN teams toss ON toss.team_id = m.toss_winner_id
LEFT JOIN teams winner ON winner.team_id = m.outcome_winner_id
LEFT JOIN teams eliminator ON eliminator.team_id = m.outcome_eliminator_id
LEFT JOIN players p ON p.player_id = m.player_of_match_id
WHERE m.match_id = %s
"""

INNINGS_SQL = """
SELECT i.innings_no, i.is_super_over, i.target_runs, i.target_overs, bat.name AS batting_team
FROM innings i
JOIN teams bat ON bat.team_id = i.batting_team_id
WHERE i.match_id = %s
ORDER BY i.innings_no
"""

BALLS_SQL = """
SELECT d.innings_no, d.row_seq, d.over_index, d.phase, d.runs_batter, d.runs_extras, d.runs_total,
       COALESCE(d.extras_wides, 0) AS wides, COALESCE(d.extras_noballs, 0) AS noballs,
       COALESCE(d.extras_byes, 0) AS byes, COALESCE(d.extras_legbyes, 0) AS legbyes,
       COALESCE(d.extras_penalty, 0) AS penalty,
       d.is_legal_ball, d.counts_as_ball_faced, d.is_four, d.is_six,
       d.batter_id, batter.name AS batter, d.bowler_id, bowler.name AS bowler
FROM deliveries d
JOIN players batter ON batter.player_id = d.batter_id
JOIN players bowler ON bowler.player_id = d.bowler_id
WHERE d.match_id = %s
ORDER BY d.innings_no, d.row_seq
"""

WICKETS_SQL = """
SELECT w.innings_no, w.row_seq, w.wicket_seq, w.kind, w.is_bowler_wicket, p.name AS player_out
FROM wickets w
JOIN players p ON p.player_id = w.player_out_id
WHERE w.match_id = %s
ORDER BY w.innings_no, w.row_seq, w.wicket_seq
"""

FIELDERS_SQL = """
SELECT f.innings_no, f.row_seq, f.wicket_seq, p.name, f.is_substitute
FROM wicket_fielders f
JOIN players p ON p.player_id = f.fielder_id
WHERE f.match_id = %s
ORDER BY f.innings_no, f.row_seq, f.wicket_seq, f.fielder_seq
"""


def read_match(connection, match_id):
    """Return (match, innings_list), or None when there is no such match.

    Each innings has its "balls", each ball its "wickets", each wicket its "fielders".
    """
    cursor = connection.cursor(row_factory=dict_row)
    match = cursor.execute(MATCH_SQL, [match_id]).fetchone()
    if match is None:
        return None
    innings_list = cursor.execute(INNINGS_SQL, [match_id]).fetchall()
    balls = cursor.execute(BALLS_SQL, [match_id]).fetchall()
    wickets = cursor.execute(WICKETS_SQL, [match_id]).fetchall()
    fielders = cursor.execute(FIELDERS_SQL, [match_id]).fetchall()

    innings_by_number = {}
    for innings in innings_list:
        innings["balls"] = []
        innings_by_number[innings["innings_no"]] = innings

    ball_by_key = {}
    for ball in balls:
        ball["wickets"] = []
        ball_by_key[ball["innings_no"], ball["row_seq"]] = ball
        innings_by_number[ball["innings_no"]]["balls"].append(ball)

    wicket_by_key = {}
    for wicket in wickets:
        wicket["fielders"] = []
        wicket_by_key[wicket["innings_no"], wicket["row_seq"], wicket["wicket_seq"]] = wicket
        ball_by_key[wicket["innings_no"], wicket["row_seq"]]["wickets"].append(wicket)

    for fielder in fielders:
        key = (fielder["innings_no"], fielder["row_seq"], fielder["wicket_seq"])
        wicket_by_key[key]["fielders"].append(fielder)

    return match, innings_list
