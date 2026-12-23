"""Tests for the SQL checker. No database needed."""

import pytest

from ask.check_sql import SqlRejected, check_sql


@pytest.mark.parametrize("sql", [
    "SELECT count(*) FROM balls WHERE batter = 'RK Singh' AND season = 2023 AND is_six",
    "SELECT count(*) FROM stats.balls;",
    "SELECT strike_rate(sum(runs_batter), count(*) FILTER (WHERE counts_as_ball_faced)) FROM balls",
    "SELECT bowler, economy(sum(runs_conceded), sum(legal_balls)) FROM bowling_innings GROUP BY bowler",
    "WITH totals AS (SELECT batter, sum(runs) AS r FROM batting_innings GROUP BY batter)"
    " SELECT batter, rank() OVER (ORDER BY r DESC) FROM totals",
    "SELECT runs_total FROM balls UNION ALL SELECT runs_total FROM super_over_balls",
    "SELECT round(avg(runs), 2)::text FROM batting_innings WHERE season BETWEEN 2020 AND 2023",
    "SELECT CASE WHEN winner IS NULL THEN 'none' ELSE lower(winner) END FROM matches WHERE venue ILIKE '%eden%'",
    # Words that look dangerous inside a plain text value are harmless.
    "SELECT count(*) FROM matches WHERE city = 'drop table; delete'",
])
def test_normal_questions_are_allowed(sql):
    check_sql(sql)


@pytest.mark.parametrize("sql, reason", [
    ("DELETE FROM balls", "Only a SELECT"),
    ("DROP VIEW balls", "Only a SELECT"),
    ("UPDATE matches SET city = 'x'", "Only a SELECT"),
    ("COPY balls TO 'file.csv'", "Only a SELECT"),
    ("SET ROLE postgres", "Only a SELECT"),
    ("EXPLAIN ANALYZE SELECT * FROM balls", "Only a SELECT"),
    ("SELECT 1 FROM balls; DELETE FROM balls", "exactly one"),
    ("", "exactly one"),
    ("this is not sql at all (", "parsed"),
    ("WITH gone AS (DELETE FROM balls RETURNING *) SELECT * FROM gone", "only read"),
    ("SELECT * INTO copied FROM balls", "only read"),
    ("SELECT * FROM balls FOR UPDATE", "only read"),
    ("SELECT * FROM deliveries", "Unknown table"),
    ("SELECT * FROM public.matches", "Unknown table"),
    ("SELECT * FROM pg_authid", "Unknown table"),
    ("SELECT * FROM information_schema.tables", "Unknown table"),
    ("SELECT * FROM balls WHERE batter IN (SELECT usename FROM pg_user)", "Unknown table"),
    ("SELECT * FROM balls UNION SELECT * FROM pg_settings", "Unknown table"),
    ("SELECT * FROM pg_settings, (WITH pg_settings AS (SELECT 1 FROM balls) SELECT * FROM pg_settings) x",
     "Rename"),
    ("SELECT pg_sleep(100) FROM balls", "not allowed"),
    ("SELECT pg_catalog.pg_read_file('postgresql.conf') FROM balls", "not allowed"),
    ("SELECT set_config('statement_timeout', '0', false) FROM balls", "not allowed"),
    ("SELECT query_to_xml('SELECT 1', true, true, '') FROM balls", "not allowed"),
    ("SELECT * FROM balls, generate_series(1, 1000000)", "as tables"),
    ("SELECT 22", "at least one of the views"),
])
def test_everything_else_is_refused(sql, reason):
    with pytest.raises(SqlRejected, match=reason):
        check_sql(sql)


def test_comments_are_dropped():
    assert "secret" not in check_sql("SELECT count(*) /* secret */ FROM balls -- secret")
