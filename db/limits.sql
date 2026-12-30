-- How many questions were asked today (D-022).
-- Run by: python -m api.setup_limits. Safe to run again: it keeps the counts.

CREATE TABLE IF NOT EXISTS question_counts (
    day          date NOT NULL,         -- in UTC
    counted_for  text NOT NULL,         -- 'site', or the hash of a visitor; never an IP address
    questions    integer NOT NULL,
    PRIMARY KEY (day, counted_for)
);
