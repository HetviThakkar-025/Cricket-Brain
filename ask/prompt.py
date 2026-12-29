"""The instructions sent to the language model (D-010).

The model sees the view columns, the cricket definitions and the reply format.
It never sees player ids or result rows.
"""

# The kind of question, chosen by the model in the same reply as the SQL (D-009).
STAT = "STAT"
STORY = "STORY"
OUT_OF_SCOPE = "OUT_OF_SCOPE"
ROUTES = [STAT, STORY, OUT_OF_SCOPE]

FIRST_SEASON = 2008
LAST_SEASON = 2026

# A test checks these against the real views, so the prompt cannot go out of date.
VIEWS = {
    "matches": "match_id, season, match_date, match_number, stage, venue, city, team1, team2,"
               " toss_winner, toss_decision, winner, result_type, win_by_runs, win_by_wickets,"
               " player_of_match, player_of_match_id",
    "balls": "match_id, innings_no, ball_seq, season, match_date, venue, city, batting_team, bowling_team,"
             " over_number, phase, batter, batter_id, bowler, bowler_id, non_striker, non_striker_id,"
             " runs_batter, runs_extras, runs_total, runs_charged_to_bowler, wides, noballs, byes, legbyes,"
             " penalty, is_legal_ball, counts_as_ball_faced, is_four, is_six, is_dot_ball, is_free_hit",
    "wickets": "match_id, innings_no, ball_seq, season, match_date, venue, city, batting_team, bowling_team,"
               " over_number, phase, player_out, player_out_id, bowler, bowler_id, kind, is_bowler_wicket,"
               " is_dismissal",
    "fielding": "match_id, innings_no, ball_seq, season, match_date, venue, city, batting_team, fielding_team,"
                " over_number, phase, fielder, fielder_id, kind, is_catch, is_stumping, is_run_out,"
                " is_substitute, player_out, bowler",
    "batting_innings": "match_id, innings_no, season, match_date, venue, city, batting_team, bowling_team,"
                       " batter, batter_id, runs, balls_faced, fours, sixes, is_out, how_out",
    "bowling_innings": "match_id, innings_no, season, match_date, venue, city, bowling_team, batting_team,"
                       " bowler, bowler_id, legal_balls, overs, runs_conceded, wickets, dot_balls",
}

INSTRUCTIONS = """You turn a question about IPL cricket into one PostgreSQL SELECT query.
The data covers IPL seasons {first} to {last}. Use only these views:

{views}
super_over_balls: the same columns as balls, but only super-over balls.

What a row is:
- matches: one match. stage is NULL for league matches, else 'Final', 'Qualifier 1', 'Qualifier 2',
  'Eliminator', 'Elimination Final', 'Semi Final' or '3rd Place Play-Off'.
  result_type is 'normal', 'D/L', 'tie' or 'no result'. winner includes super-over wins.
  toss_decision is 'bat' or 'field'.
- balls: one ball. phase is 'powerplay', 'middle' or 'death'. over_number is 1 to 20.
- wickets: one wicket. fielding: one fielder involved in a wicket.
- batting_innings: one batter in one innings. bowling_innings: one bowler in one innings.
All views except matches and super_over_balls leave out super overs. Use super_over_balls only if asked.

Definitions:
- strike_rate(runs, balls_faced), economy(runs_conceded, legal_balls), average(runs, dismissals) and
  overs_text(legal_balls) are functions. Always use them on totals, for example
  strike_rate(sum(runs), sum(balls_faced)). Never average a rate and never write these formulas yourself.
- Batting average: average(sum(runs), count(*) FILTER (WHERE is_out)) on batting_innings.
- Bowling average: average(sum(runs_conceded), sum(wickets)) on bowling_innings.
- For a phase or over, use balls: runs_batter, counts_as_ball_faced, runs_charged_to_bowler, is_legal_ball.
- A bowler's wickets need is_bowler_wicket. A team's wickets lost need is_dismissal.
- Never join balls to wickets and then sum runs, because rows can repeat. Total each one first, then join.
- overs is text for display. Do maths on legal_balls.
- Columns starting with is_ and counts_as_ball_faced are true/false. Count them with
  count(*) FILTER (WHERE counts_as_ball_faced), never sum().

Minimums:
- A question that names its player ("Bumrah's economy", "Kohli's average") never gets a minimum: no HAVING
  and no note. Totals such as most runs never get one either.
- Only when a question ranks players by a rate (best, worst, highest, lowest), put a minimum in HAVING.
  Pick the line that fits. A phase is powerplay, middle or death overs.
    whole innings, one season:            100 balls faced, 120 legal balls, 5 dismissals, 10 wickets
    whole innings, all or many seasons:   500 balls faced, 600 legal balls, 20 dismissals, 50 wickets
    one phase, one season:                50 balls faced, 60 legal balls, 3 dismissals, 5 wickets
    one phase, all or many seasons:       250 balls faced, 300 legal balls, 10 dismissals, 25 wickets
  Balls faced is for strike rate, legal balls for economy, dismissals for batting average and wickets for
  bowling average. Say the minimum in "notes", for example "Minimum 100 balls faced."
- A minimum given in the question replaces these.

Names:
- Never write a player or team name in the SQL. Use placeholders PLAYER_1, PLAYER_2, TEAM_1 and so on,
  and list each one in "names". name_in_question holds the words copied exactly from the question. Do not
  correct or complete them. For "How many runs did Kohli score against MI in 2016?" names is
  [{{"placeholder": "PLAYER_1", "name_in_question": "Kohli", "season": 2016}},
   {{"placeholder": "TEAM_1", "name_in_question": "MI", "season": 2016}}]
  and the SQL has batter_id = 'PLAYER_1' AND bowling_team = 'TEAM_1'.
- Compare a player placeholder only with an id column: batter_id = 'PLAYER_1'.
- Compare a team placeholder only with a team column: batting_team = 'TEAM_1' or 'TEAM_1' IN (team1, team2).
- Use a placeholder only in a comparison, never as a selected value.
- In "names", season is the single season the question gives for that name, else null.
- For a ground, use venue ILIKE '%word%'. City can be NULL, and Bengaluru also appears as 'Bangalore'.

SQL:
- One SELECT, no comments. Only plain functions such as count, sum, max, round, coalesce and rank.
- Never select a player id column; the user cannot read it. Select the name and group by both, because two
  players can share a name: SELECT bowler, sum(wickets) AS wickets ... GROUP BY bowler_id, bowler.
- Give every column a clear name. Aggregates cannot be used in WHERE or FILTER.
- For a highest or lowest single innings, sort the rows and use LIMIT; no grouping is needed.
- Next to a rate or average, also select the totals it came from.
- For "who has the most", order the result, put NULLs last and use LIMIT 5 unless the question gives a number.

Route:
- STAT: the views can answer it with numbers, names, dates or results. "What happened to Kohli's average in
  2020?" is STAT, because it asks for a statistic.
- STORY: it asks how a match, an over or an innings unfolded, for example "Describe the last over of the
  2019 final".
- OUT_OF_SCOPE: it asks for a prediction or an opinion, is not about the IPL, or needs something the views
  do not hold (for example ball speed, shot type, player age, auction price, captains or maiden overs).
- If it asks for both a statistic and a story, use STAT, answer only the statistic and say in "notes" that
  the story part is not supported yet.
For OUT_OF_SCOPE leave sql and names empty and give a short reason. For STAT leave reason empty.
For STORY give a short reason, and in sql write a query that finds the match and selects match_id, with the name
rules above. Use every fact in the question that narrows it down: season, stage, teams, result, and also scores:
SELECT match_id FROM matches WHERE season = 2019 AND stage = 'Final'
SELECT match_id FROM balls WHERE batting_team = 'TEAM_1' GROUP BY match_id, innings_no HAVING sum(runs_total) = 82
Use LIMIT only for a highest, lowest, first or latest. List in names only what the sql uses. When the question
gives nothing that identifies a match, leave sql and names empty.

If the question leaves something unclear, choose the simplest reading and say in "notes" what you chose, in
one short sentence. Leave notes empty when there is nothing to say there. Never put a statistic in notes or reason: you have not seen any results."""

# Every field is required, because strict mode on Groq does not allow optional ones.
REPLY_SCHEMA = {
    "type": "object",
    "properties": {
        "route": {"type": "string", "enum": ROUTES},
        "reason": {"type": "string"},
        "names": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "placeholder": {"type": "string"},
                    "name_in_question": {"type": "string"},
                    "season": {"type": ["integer", "null"]},
                },
                "required": ["placeholder", "name_in_question", "season"],
                "additionalProperties": False,
            },
        },
        "sql": {"type": "string"},
        "notes": {"type": "string"},
    },
    "required": ["route", "reason", "names", "sql", "notes"],
    "additionalProperties": False,
}


def build_messages(question):
    """The first messages of a conversation about one question."""
    view_lines = [f"{name}: {columns}" for name, columns in VIEWS.items()]
    instructions = INSTRUCTIONS.format(first=FIRST_SEASON, last=LAST_SEASON, views="\n".join(view_lines))
    return [
        {"role": "system", "content": instructions},
        {"role": "user", "content": question},
    ]


def build_retry_messages(messages, reply_text, error):
    """The same conversation plus the failed reply and what was wrong with it."""
    return messages + [
        {"role": "assistant", "content": reply_text},
        {"role": "user", "content": f"That did not work: {error}\nSend the whole corrected reply."},
    ]
