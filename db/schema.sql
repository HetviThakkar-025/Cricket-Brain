-- Cricket Brain database schema.
-- Design: D-004 (delivery keys), D-005 (reference tables), D-006 (derived columns), D-007 (loading).
-- Tables are created parents first, so every foreign key points to a table that already exists.

-- ---------------------------------------------------------------------------
-- Reference tables: shared by many matches, never deleted when a match is reloaded (D-007).
-- ---------------------------------------------------------------------------

-- 15 franchises. Generated ids because Cricsheet has no franchise id (D-005).
CREATE TABLE franchises (
    franchise_id  integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          text NOT NULL UNIQUE
);

-- 19 team names as they appeared at match time, each pointing to its franchise (D-005).
CREATE TABLE teams (
    team_id       integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          text NOT NULL UNIQUE,
    franchise_id  integer NOT NULL REFERENCES franchises (franchise_id)
);

-- Keyed by the Cricsheet venue id, so renamed grounds share one row (D-005).
CREATE TABLE venues (
    venue_id  text PRIMARY KEY,
    name      text NOT NULL
);

-- Keyed by the Cricsheet person id, because names collide (V Kohli, T Kohli).
CREATE TABLE players (
    player_id    text PRIMARY KEY,
    name         text NOT NULL,
    unique_name  text,
    cricinfo_id  text
);

-- Every other name a user might type for a player, venue, team or franchise (D-005).
-- entity_id is text because player and venue ids are text and team ids are numbers.
CREATE TABLE aliases (
    alias        text NOT NULL,
    entity_type  text NOT NULL CHECK (entity_type IN ('player', 'venue', 'team', 'franchise')),
    entity_id    text NOT NULL,
    PRIMARY KEY (alias, entity_type, entity_id)
);

-- ---------------------------------------------------------------------------
-- Load log: one row per match file, with the raw JSON kept (D-007 parts 1 and 3).
-- ---------------------------------------------------------------------------

CREATE TABLE source_files (
    match_id      integer PRIMARY KEY,
    file_name     text NOT NULL,
    file_hash     text NOT NULL,          -- SHA-256 of the file bytes; unchanged hash means skip
    revision      integer,
    data_version  text,
    loaded_at     timestamptz NOT NULL DEFAULT now(),
    raw           jsonb NOT NULL          -- keeps review, replacements, powerplays and more
);

-- ---------------------------------------------------------------------------
-- Match tables: replaced as a unit when a file changes. Deleting a match row
-- removes its innings, deliveries, wickets and players through ON DELETE CASCADE.
-- ---------------------------------------------------------------------------

CREATE TABLE matches (
    match_id               integer PRIMARY KEY REFERENCES source_files (match_id),
    season_label           text NOT NULL,     -- exactly as in the file, e.g. '2007/08' for 2008
    season_year            integer NOT NULL,  -- year of the first match date (proposed definition)
    start_date             date NOT NULL,
    end_date               date,              -- only when a match ran over two dates (2 matches)
    event_name             text,
    match_number           integer,
    event_stage            text,
    gender                 text NOT NULL,
    match_type             text NOT NULL,
    team_type              text NOT NULL,
    overs_per_innings      integer,
    balls_per_over         integer NOT NULL,
    venue_id               text NOT NULL REFERENCES venues (venue_id),
    city                   text,
    team1_id               integer NOT NULL REFERENCES teams (team_id),
    team2_id               integer NOT NULL REFERENCES teams (team_id),
    toss_winner_id         integer REFERENCES teams (team_id),
    toss_decision          text,
    -- Outcome fields are stored as the file gives them; the match winner rule belongs in a view.
    outcome_winner_id      integer REFERENCES teams (team_id),
    outcome_eliminator_id  integer REFERENCES teams (team_id),
    outcome_result         text,              -- 'tie', 'no result' and so on
    outcome_method         text,              -- 'D/L' and so on
    win_by_runs            integer,
    win_by_wickets         integer,
    player_of_match_id     text REFERENCES players (player_id)
);

-- The squad that played each match, so "matches played" counts players who never faced or bowled.
CREATE TABLE match_players (
    match_id   integer NOT NULL REFERENCES matches (match_id) ON DELETE CASCADE,
    player_id  text NOT NULL REFERENCES players (player_id),
    team_id    integer NOT NULL REFERENCES teams (team_id),
    PRIMARY KEY (match_id, player_id)
);

CREATE TABLE innings (
    match_id                integer NOT NULL REFERENCES matches (match_id) ON DELETE CASCADE,
    innings_no              smallint NOT NULL,     -- 1, 2, ... in file order, super overs included
    batting_team_id         integer NOT NULL REFERENCES teams (team_id),
    bowling_team_id         integer NOT NULL REFERENCES teams (team_id),
    is_super_over           boolean NOT NULL DEFAULT false,
    target_runs             integer,
    target_overs            numeric(4, 1),         -- one innings has a fractional overs target
    has_miscounted_overs    boolean NOT NULL DEFAULT false,
    PRIMARY KEY (match_id, innings_no)
);

-- One row per ball row in the file. The ball label repeats after wides and no-balls,
-- so the key is the row position inside the innings (D-004).
CREATE TABLE deliveries (
    match_id         integer NOT NULL,
    innings_no       smallint NOT NULL,
    row_seq          integer NOT NULL,          -- 1, 2, ... in file order within the innings
    over_index       smallint NOT NULL,         -- 0-based, as in the file
    ball_label       text NOT NULL,             -- actual_delivery, e.g. '11.4'; not unique
    batter_id        text NOT NULL REFERENCES players (player_id),
    bowler_id        text NOT NULL REFERENCES players (player_id),
    non_striker_id   text NOT NULL REFERENCES players (player_id),
    runs_batter      smallint NOT NULL,
    runs_extras      smallint NOT NULL,
    runs_total       smallint NOT NULL,
    non_boundary     boolean,                   -- present on 29 rows only
    extras_wides     smallint,                  -- NULL when the key is absent (D-007 part 3)
    extras_noballs   smallint,
    extras_byes      smallint,
    extras_legbyes   smallint,
    extras_penalty   smallint,

    -- Context rules, computed in Python at load time (D-006).
    is_super_over    boolean NOT NULL,
    is_free_hit      boolean NOT NULL,
    phase            text CHECK (phase IN ('powerplay', 'middle', 'death')),

    -- Row-only rules, computed by Postgres on every insert (D-006).
    -- A generated column cannot use another generated column, so is_dot_ball repeats the legal-ball test.
    is_legal_ball           boolean GENERATED ALWAYS AS
                            (extras_wides IS NULL AND extras_noballs IS NULL) STORED,
    is_six                  boolean GENERATED ALWAYS AS
                            (runs_batter = 6 AND NOT COALESCE(non_boundary, false)) STORED,
    is_four                 boolean GENERATED ALWAYS AS
                            (runs_batter = 4 AND NOT COALESCE(non_boundary, false)) STORED,
    runs_charged_to_bowler  smallint GENERATED ALWAYS AS
                            (runs_batter + COALESCE(extras_wides, 0) + COALESCE(extras_noballs, 0)) STORED,
    counts_as_ball_faced    boolean GENERATED ALWAYS AS
                            (extras_wides IS NULL) STORED,
    is_dot_ball             boolean GENERATED ALWAYS AS
                            (extras_wides IS NULL AND extras_noballs IS NULL AND runs_batter = 0) STORED,

    CONSTRAINT runs_total_check CHECK (runs_total = runs_batter + runs_extras),
    PRIMARY KEY (match_id, innings_no, row_seq),
    FOREIGN KEY (match_id, innings_no) REFERENCES innings (match_id, innings_no) ON DELETE CASCADE
);

-- One row per wicket event. In today's data a ball has at most one, but wicket_seq allows two.
CREATE TABLE wickets (
    match_id          integer NOT NULL,
    innings_no        smallint NOT NULL,
    row_seq           integer NOT NULL,
    wicket_seq        smallint NOT NULL,        -- 1, 2 within the ball
    player_out_id     text NOT NULL REFERENCES players (player_id),
    kind              text NOT NULL,
    is_bowler_wicket  boolean NOT NULL,         -- computed in Python from the kind (D-006)
    PRIMARY KEY (match_id, innings_no, row_seq, wicket_seq),
    FOREIGN KEY (match_id, innings_no, row_seq)
        REFERENCES deliveries (match_id, innings_no, row_seq) ON DELETE CASCADE
);

-- Up to 3 fielders per wicket (verified), so a child table instead of repeated columns.
CREATE TABLE wicket_fielders (
    match_id       integer NOT NULL,
    innings_no     smallint NOT NULL,
    row_seq        integer NOT NULL,
    wicket_seq     smallint NOT NULL,
    fielder_seq    smallint NOT NULL,           -- 1, 2, 3 in file order
    fielder_id     text NOT NULL REFERENCES players (player_id),
    is_substitute  boolean NOT NULL DEFAULT false,
    PRIMARY KEY (match_id, innings_no, row_seq, wicket_seq, fielder_seq),
    FOREIGN KEY (match_id, innings_no, row_seq, wicket_seq)
        REFERENCES wickets (match_id, innings_no, row_seq, wicket_seq) ON DELETE CASCADE
);
