-- What the language model is allowed to see (D-010): seven views and four functions
-- in their own schema, "stats". Everything here can be dropped and rebuilt without
-- reloading any data. Run by: python -m ingest.apply_views

DROP SCHEMA IF EXISTS stats CASCADE;
CREATE SCHEMA stats;

-- ---------------------------------------------------------------------------
-- Functions: each formula is written once. NULLIF turns a zero divisor into
-- NULL, so the result is empty instead of an error.
-- Overs are never passed in, only balls, because 3.4 overs is not the number 3.4.
-- ---------------------------------------------------------------------------

CREATE FUNCTION stats.strike_rate(runs numeric, balls_faced numeric) RETURNS numeric
    LANGUAGE sql IMMUTABLE
    RETURN round(runs * 100 / NULLIF(balls_faced, 0), 2);

CREATE FUNCTION stats.economy(runs_conceded numeric, legal_balls numeric) RETURNS numeric
    LANGUAGE sql IMMUTABLE
    RETURN round(runs_conceded * 6 / NULLIF(legal_balls, 0), 2);

-- Batting average: runs / dismissals. Bowling average: runs conceded / wickets.
CREATE FUNCTION stats.average(runs numeric, dismissals numeric) RETURNS numeric
    LANGUAGE sql IMMUTABLE
    RETURN round(runs / NULLIF(dismissals, 0), 2);

-- Cricket notation for display only: 22 balls is '3.4'.
CREATE FUNCTION stats.overs_text(legal_balls numeric) RETURNS text
    LANGUAGE sql IMMUTABLE
    RETURN div(legal_balls, 6)::text || '.' || mod(legal_balls, 6)::text;

-- ---------------------------------------------------------------------------
-- matches: one row per match. Team columns hold the franchise's current name, so
-- one filter finds every season; the *_name_then columns keep the name at the time.
-- ---------------------------------------------------------------------------

CREATE VIEW stats.matches AS
SELECT
    m.match_id,
    m.season_year                                        AS season,
    m.start_date                                         AS match_date,
    m.match_number,
    m.event_stage                                        AS stage,   -- NULL for league matches
    v.name                                               AS venue,
    m.city,
    f1.name                                              AS team1,
    f2.name                                              AS team2,
    t1.name                                              AS team1_name_then,
    t2.name                                              AS team2_name_then,
    toss_f.name                                          AS toss_winner,
    m.toss_decision,
    win_f.name                                           AS winner,  -- super-over winner for a tie
    CASE
        WHEN m.outcome_result IS NOT NULL THEN m.outcome_result      -- 'tie' or 'no result'
        WHEN m.outcome_method IS NOT NULL THEN m.outcome_method      -- 'D/L'
        ELSE 'normal'
    END                                                  AS result_type,
    m.win_by_runs,
    m.win_by_wickets,
    p.name                                               AS player_of_match,
    m.player_of_match_id
FROM public.matches m
JOIN public.venues v ON v.venue_id = m.venue_id
JOIN public.teams t1 ON t1.team_id = m.team1_id
JOIN public.franchises f1 ON f1.franchise_id = t1.franchise_id
JOIN public.teams t2 ON t2.team_id = m.team2_id
JOIN public.franchises f2 ON f2.franchise_id = t2.franchise_id
LEFT JOIN public.teams toss_t ON toss_t.team_id = m.toss_winner_id
LEFT JOIN public.franchises toss_f ON toss_f.franchise_id = toss_t.franchise_id
LEFT JOIN public.teams win_t ON win_t.team_id = COALESCE(m.outcome_winner_id, m.outcome_eliminator_id)
LEFT JOIN public.franchises win_f ON win_f.franchise_id = win_t.franchise_id
LEFT JOIN public.players p ON p.player_id = m.player_of_match_id;

-- ---------------------------------------------------------------------------
-- balls and super_over_balls: one row per ball, the same columns in both.
-- ---------------------------------------------------------------------------

CREATE VIEW stats.balls AS
SELECT
    d.match_id,
    d.innings_no,
    d.row_seq                                            AS ball_seq,  -- order within the innings
    m.season_year                                        AS season,
    m.start_date                                         AS match_date,
    v.name                                               AS venue,
    m.city,
    bat_f.name                                           AS batting_team,
    bowl_f.name                                          AS bowling_team,
    d.over_index + 1                                     AS over_number,  -- 1 to 20
    d.phase,
    batter.name                                          AS batter,
    d.batter_id,
    bowler.name                                          AS bowler,
    d.bowler_id,
    non_striker.name                                     AS non_striker,
    d.non_striker_id,
    d.runs_batter,
    d.runs_extras,
    d.runs_total,
    d.runs_charged_to_bowler,
    COALESCE(d.extras_wides, 0)                          AS wides,
    COALESCE(d.extras_noballs, 0)                        AS noballs,
    COALESCE(d.extras_byes, 0)                           AS byes,
    COALESCE(d.extras_legbyes, 0)                        AS legbyes,
    COALESCE(d.extras_penalty, 0)                        AS penalty,
    d.is_legal_ball,
    d.counts_as_ball_faced,
    d.is_four,
    d.is_six,
    d.is_dot_ball,
    d.is_free_hit
FROM public.deliveries d
JOIN public.matches m ON m.match_id = d.match_id
JOIN public.venues v ON v.venue_id = m.venue_id
JOIN public.innings i ON i.match_id = d.match_id AND i.innings_no = d.innings_no
JOIN public.teams bat_t ON bat_t.team_id = i.batting_team_id
JOIN public.franchises bat_f ON bat_f.franchise_id = bat_t.franchise_id
JOIN public.teams bowl_t ON bowl_t.team_id = i.bowling_team_id
JOIN public.franchises bowl_f ON bowl_f.franchise_id = bowl_t.franchise_id
JOIN public.players batter ON batter.player_id = d.batter_id
JOIN public.players bowler ON bowler.player_id = d.bowler_id
JOIN public.players non_striker ON non_striker.player_id = d.non_striker_id
WHERE NOT d.is_super_over;

CREATE VIEW stats.super_over_balls AS
SELECT
    d.match_id,
    d.innings_no,
    d.row_seq                                            AS ball_seq,
    m.season_year                                        AS season,
    m.start_date                                         AS match_date,
    v.name                                               AS venue,
    m.city,
    bat_f.name                                           AS batting_team,
    bowl_f.name                                          AS bowling_team,
    d.over_index + 1                                     AS over_number,
    d.phase,                                             -- always NULL here
    batter.name                                          AS batter,
    d.batter_id,
    bowler.name                                          AS bowler,
    d.bowler_id,
    non_striker.name                                     AS non_striker,
    d.non_striker_id,
    d.runs_batter,
    d.runs_extras,
    d.runs_total,
    d.runs_charged_to_bowler,
    COALESCE(d.extras_wides, 0)                          AS wides,
    COALESCE(d.extras_noballs, 0)                        AS noballs,
    COALESCE(d.extras_byes, 0)                           AS byes,
    COALESCE(d.extras_legbyes, 0)                        AS legbyes,
    COALESCE(d.extras_penalty, 0)                        AS penalty,
    d.is_legal_ball,
    d.counts_as_ball_faced,
    d.is_four,
    d.is_six,
    d.is_dot_ball,
    d.is_free_hit
FROM public.deliveries d
JOIN public.matches m ON m.match_id = d.match_id
JOIN public.venues v ON v.venue_id = m.venue_id
JOIN public.innings i ON i.match_id = d.match_id AND i.innings_no = d.innings_no
JOIN public.teams bat_t ON bat_t.team_id = i.batting_team_id
JOIN public.franchises bat_f ON bat_f.franchise_id = bat_t.franchise_id
JOIN public.teams bowl_t ON bowl_t.team_id = i.bowling_team_id
JOIN public.franchises bowl_f ON bowl_f.franchise_id = bowl_t.franchise_id
JOIN public.players batter ON batter.player_id = d.batter_id
JOIN public.players bowler ON bowler.player_id = d.bowler_id
JOIN public.players non_striker ON non_striker.player_id = d.non_striker_id
WHERE d.is_super_over;

-- ---------------------------------------------------------------------------
-- wickets: one row per wicket event, super overs left out (they come from balls).
-- ---------------------------------------------------------------------------

CREATE VIEW stats.wickets AS
SELECT
    b.match_id, b.innings_no, b.ball_seq, b.season, b.match_date, b.venue, b.city,
    b.batting_team, b.bowling_team, b.over_number, b.phase,
    player_out.name                                      AS player_out,
    w.player_out_id,
    b.bowler,
    b.bowler_id,
    w.kind,
    w.is_bowler_wicket,                                  -- false for run outs and similar
    w.kind <> 'retired hurt'                             AS is_dismissal
FROM public.wickets w
JOIN stats.balls b
    ON b.match_id = w.match_id AND b.innings_no = w.innings_no AND b.ball_seq = w.row_seq
JOIN public.players player_out ON player_out.player_id = w.player_out_id;

-- ---------------------------------------------------------------------------
-- fielding: one row per fielder involved in a wicket.
-- The files list no fielder for 'caught and bowled', so the bowler is added here;
-- without that, 410 catches would be missing.
-- ---------------------------------------------------------------------------

CREATE VIEW stats.fielding AS
WITH involved AS (
    SELECT match_id, innings_no, row_seq, wicket_seq, fielder_id, is_substitute
    FROM public.wicket_fielders
    UNION ALL
    SELECT w.match_id, w.innings_no, w.row_seq, w.wicket_seq, d.bowler_id, false
    FROM public.wickets w
    JOIN public.deliveries d
        ON d.match_id = w.match_id AND d.innings_no = w.innings_no AND d.row_seq = w.row_seq
    WHERE w.kind = 'caught and bowled'
)
SELECT
    b.match_id, b.innings_no, b.ball_seq, b.season, b.match_date, b.venue, b.city,
    b.batting_team, b.bowling_team                       AS fielding_team,
    b.over_number, b.phase,
    fielder.name                                         AS fielder,
    involved.fielder_id,
    w.kind,
    w.kind IN ('caught', 'caught and bowled')            AS is_catch,
    w.kind = 'stumped'                                   AS is_stumping,
    w.kind = 'run out'                                   AS is_run_out,  -- up to 3 fielders share one
    involved.is_substitute,
    player_out.name                                      AS player_out,
    b.bowler
FROM involved
JOIN public.wickets w
    ON w.match_id = involved.match_id AND w.innings_no = involved.innings_no
    AND w.row_seq = involved.row_seq AND w.wicket_seq = involved.wicket_seq
JOIN stats.balls b
    ON b.match_id = w.match_id AND b.innings_no = w.innings_no AND b.ball_seq = w.row_seq
JOIN public.players fielder ON fielder.player_id = involved.fielder_id
JOIN public.players player_out ON player_out.player_id = w.player_out_id;

-- ---------------------------------------------------------------------------
-- batting_innings: one row per player who came to the crease in an innings.
-- ---------------------------------------------------------------------------

CREATE VIEW stats.batting_innings AS
WITH at_crease AS (
    -- UNION removes duplicates. A non-striker may be out without facing a ball.
    SELECT match_id, innings_no, batter_id AS player_id FROM public.deliveries WHERE NOT is_super_over
    UNION
    SELECT match_id, innings_no, non_striker_id FROM public.deliveries WHERE NOT is_super_over
),
scores AS (
    SELECT match_id, innings_no, batter_id AS player_id,
           sum(runs_batter)                              AS runs,
           count(*) FILTER (WHERE counts_as_ball_faced)  AS balls_faced,
           count(*) FILTER (WHERE is_four)               AS fours,
           count(*) FILTER (WHERE is_six)                AS sixes
    FROM public.deliveries
    WHERE NOT is_super_over
    GROUP BY match_id, innings_no, batter_id
)
SELECT
    a.match_id,
    a.innings_no,
    m.season_year                                        AS season,
    m.start_date                                         AS match_date,
    v.name                                               AS venue,
    m.city,
    bat_f.name                                           AS batting_team,
    bowl_f.name                                          AS bowling_team,
    p.name                                               AS batter,
    a.player_id                                          AS batter_id,
    COALESCE(s.runs, 0)                                  AS runs,
    COALESCE(s.balls_faced, 0)                           AS balls_faced,
    COALESCE(s.fours, 0)                                 AS fours,
    COALESCE(s.sixes, 0)                                 AS sixes,
    w.kind IS NOT NULL                                   AS is_out,
    w.kind                                               AS how_out   -- NULL when not out
FROM at_crease a
JOIN public.matches m ON m.match_id = a.match_id
JOIN public.venues v ON v.venue_id = m.venue_id
JOIN public.innings i ON i.match_id = a.match_id AND i.innings_no = a.innings_no
JOIN public.teams bat_t ON bat_t.team_id = i.batting_team_id
JOIN public.franchises bat_f ON bat_f.franchise_id = bat_t.franchise_id
JOIN public.teams bowl_t ON bowl_t.team_id = i.bowling_team_id
JOIN public.franchises bowl_f ON bowl_f.franchise_id = bowl_t.franchise_id
JOIN public.players p ON p.player_id = a.player_id
LEFT JOIN scores s
    ON s.match_id = a.match_id AND s.innings_no = a.innings_no AND s.player_id = a.player_id
LEFT JOIN public.wickets w
    ON w.match_id = a.match_id AND w.innings_no = a.innings_no AND w.player_out_id = a.player_id
    AND w.kind <> 'retired hurt';

-- ---------------------------------------------------------------------------
-- bowling_innings: one row per player who bowled in an innings.
-- ---------------------------------------------------------------------------

CREATE VIEW stats.bowling_innings AS
WITH figures AS (
    SELECT match_id, innings_no, bowler_id,
           count(*) FILTER (WHERE is_legal_ball)         AS legal_balls,
           sum(runs_charged_to_bowler)                   AS runs_conceded,
           count(*) FILTER (WHERE is_dot_ball)           AS dot_balls
    FROM public.deliveries
    WHERE NOT is_super_over
    GROUP BY match_id, innings_no, bowler_id
),
bowler_wickets AS (
    SELECT w.match_id, w.innings_no, d.bowler_id, count(*) AS wickets
    FROM public.wickets w
    JOIN public.deliveries d
        ON d.match_id = w.match_id AND d.innings_no = w.innings_no AND d.row_seq = w.row_seq
    WHERE w.is_bowler_wicket
    GROUP BY w.match_id, w.innings_no, d.bowler_id
)
SELECT
    g.match_id,
    g.innings_no,
    m.season_year                                        AS season,
    m.start_date                                         AS match_date,
    v.name                                               AS venue,
    m.city,
    bowl_f.name                                          AS bowling_team,
    bat_f.name                                           AS batting_team,
    p.name                                               AS bowler,
    g.bowler_id,
    g.legal_balls,
    stats.overs_text(g.legal_balls)                      AS overs,     -- display only
    g.runs_conceded,
    COALESCE(bw.wickets, 0)                              AS wickets,
    g.dot_balls
FROM figures g
JOIN public.matches m ON m.match_id = g.match_id
JOIN public.venues v ON v.venue_id = m.venue_id
JOIN public.innings i ON i.match_id = g.match_id AND i.innings_no = g.innings_no
JOIN public.teams bat_t ON bat_t.team_id = i.batting_team_id
JOIN public.franchises bat_f ON bat_f.franchise_id = bat_t.franchise_id
JOIN public.teams bowl_t ON bowl_t.team_id = i.bowling_team_id
JOIN public.franchises bowl_f ON bowl_f.franchise_id = bowl_t.franchise_id
JOIN public.players p ON p.player_id = g.bowler_id
LEFT JOIN bowler_wickets bw
    ON bw.match_id = g.match_id AND bw.innings_no = g.innings_no AND bw.bowler_id = g.bowler_id;
