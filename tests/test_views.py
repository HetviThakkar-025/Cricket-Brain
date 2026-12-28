"""Tests for the views, functions and read-only users (D-010, D-014), on the loaded database.

Run after `python -m ingest.apply_views`, with the passwords of both read-only users in .env.
"""

import psycopg
import pytest

from ingest.apply_views import limit_temp_files
from ingest.db import NAMES_READER, READER, choose_sslmode, connect, connect_as_reader, connect_for_names

FIRST_MATCH = 335982


@pytest.fixture
def connection():
    connection = connect()
    connection.read_only = True
    yield connection
    connection.rollback()
    connection.close()


def fetch_row(connection, sql, params=None):
    return connection.execute(sql, params).fetchone()


# --- Functions ------------------------------------------------------------------

@pytest.mark.parametrize("call, expected", [
    ("strike_rate(50, 25)", 200),
    ("economy(30, 22)", 8.18),  # 3.4 overs; dividing by 3.4 would wrongly give 8.82
    ("average(100, 3)", 33.33),
    ("strike_rate(4, 0)", None),
    ("economy(4, 0)", None),
    ("average(100, 0)", None),
])
def test_ratio_functions(connection, call, expected):
    value = fetch_row(connection, f"SELECT stats.{call}")[0]
    assert value == expected or float(value) == expected


@pytest.mark.parametrize("balls, expected", [(22, "3.4"), (24, "4.0"), (5, "0.5"), (0, "0.0")])
def test_overs_text(connection, balls, expected):
    assert fetch_row(connection, "SELECT stats.overs_text(%s)", (balls,))[0] == expected


# --- Joins must not lose or repeat rows --------------------------------------------

@pytest.mark.parametrize("view, base_count", [
    ("matches", "SELECT count(*) FROM matches"),
    ("balls", "SELECT count(*) FROM deliveries WHERE NOT is_super_over"),
    ("super_over_balls", "SELECT count(*) FROM deliveries WHERE is_super_over"),
    ("wickets", "SELECT count(*) FROM wickets JOIN innings USING (match_id, innings_no)"
                " WHERE NOT is_super_over"),
])
def test_view_has_one_row_per_base_row(connection, view, base_count):
    assert fetch_row(connection, f"SELECT count(*) FROM stats.{view}") == fetch_row(connection, base_count)


def test_both_ball_views_have_the_same_columns(connection):
    columns = {}
    for view in ["balls", "super_over_balls"]:
        columns[view] = [c.name for c in connection.execute(f"SELECT * FROM stats.{view} LIMIT 0").description]
    assert columns["balls"] == columns["super_over_balls"]


def test_batting_innings_adds_up_to_balls(connection):
    from_innings = fetch_row(connection,
        "SELECT sum(runs), sum(balls_faced), sum(fours), sum(sixes) FROM stats.batting_innings")
    from_balls = fetch_row(connection,
        "SELECT sum(runs_batter), count(*) FILTER (WHERE counts_as_ball_faced),"
        " count(*) FILTER (WHERE is_four), count(*) FILTER (WHERE is_six) FROM stats.balls")
    assert from_innings == from_balls


def test_batting_innings_has_every_dismissal_once(connection):
    outs = fetch_row(connection, "SELECT count(*) FROM stats.batting_innings WHERE is_out")
    dismissals = fetch_row(connection, "SELECT count(*) FROM stats.wickets WHERE is_dismissal")
    repeated = fetch_row(connection,
        "SELECT count(*) - count(DISTINCT (match_id, innings_no, batter_id)) FROM stats.batting_innings")
    assert outs == dismissals
    assert repeated == (0,)


def test_bowling_innings_adds_up_to_balls_and_wickets(connection):
    from_innings = fetch_row(connection,
        "SELECT sum(legal_balls), sum(runs_conceded), sum(dot_balls), sum(wickets) FROM stats.bowling_innings")
    balls = fetch_row(connection,
        "SELECT count(*) FILTER (WHERE is_legal_ball), sum(runs_charged_to_bowler),"
        " count(*) FILTER (WHERE is_dot_ball) FROM stats.balls")
    wickets = fetch_row(connection, "SELECT count(*) FROM stats.wickets WHERE is_bowler_wicket")
    assert from_innings == balls + wickets


# --- Known answers ----------------------------------------------------------------

def test_sixes_in_death_overs(connection):
    row = fetch_row(connection,
        "SELECT count(*) FROM stats.balls"
        " WHERE batter = 'RK Singh' AND season = 2023 AND phase = 'death' AND is_six")
    assert row == (22,)


def test_mccullum_in_the_first_match(connection):
    """158 not out from 73 balls, a well-known score."""
    row = fetch_row(connection,
        "SELECT runs, balls_faced, is_out FROM stats.batting_innings"
        " WHERE match_id = %s AND batter = 'BB McCullum'", (FIRST_MATCH,))
    assert row == (158, 73, False)


def test_ganguly_bowling_leaves_out_the_run_out(connection):
    row = fetch_row(connection,
        "SELECT wickets FROM stats.bowling_innings WHERE match_id = %s AND bowler = 'SC Ganguly'",
        (FIRST_MATCH,))
    assert row == (2,)


def test_renamed_franchise_is_found_under_one_name(connection):
    """240 matches as Bangalore plus 46 as Bengaluru."""
    row = fetch_row(connection,
        "SELECT count(*) FROM stats.matches WHERE 'Royal Challengers Bengaluru' IN (team1, team2)")
    assert row == (286,)


def test_match_winner_rule(connection):
    rows = connection.execute(
        "SELECT result_type, count(*), count(winner) FROM stats.matches GROUP BY 1 ORDER BY 1"
    ).fetchall()
    assert sorted(rows) == [("D/L", 23, 23), ("no result", 9, 0), ("normal", 1195, 1195), ("tie", 16, 16)]


def test_caught_and_bowled_counts_as_a_catch_for_the_bowler(connection):
    row = fetch_row(connection,
        "SELECT count(*), count(*) FILTER (WHERE fielder = bowler)"
        " FROM stats.fielding WHERE kind = 'caught and bowled'")
    expected = fetch_row(connection, "SELECT count(*) FROM stats.wickets WHERE kind = 'caught and bowled'")
    assert row == expected + expected


# --- The read-only user -----------------------------------------------------------

@pytest.fixture
def reader():
    """The reader's own login, not read-only, so permissions are tested alone."""
    connection = connect_as_reader()
    connection.read_only = False
    yield connection
    connection.rollback()
    connection.close()


@pytest.mark.parametrize("view", ["balls", "super_over_balls", "wickets", "fielding", "matches",
                                  "batting_innings", "bowling_innings"])
def test_reader_can_read_every_view(reader, view):
    assert reader.execute(f"SELECT * FROM stats.{view} LIMIT 1").fetchone() is not None


@pytest.mark.parametrize("sql", [
    "SELECT * FROM public.deliveries",
    "SELECT raw FROM public.source_files",
    "DELETE FROM public.wickets",
    "DROP VIEW stats.balls",
    "CREATE TABLE public.mine (x int)",
    "CREATE TABLE stats.mine (x int)",
    "SELECT * FROM pg_authid",
    "SELECT pg_read_file('postgresql.conf')",
])
def test_reader_is_refused_everything_else(reader, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        reader.execute(sql)


def test_reader_has_no_write_permission_on_any_view(connection):
    """Asked directly, because Postgres refuses to change these views for other reasons too."""
    writable = connection.execute(
        "SELECT relname FROM pg_class WHERE relnamespace = 'stats'::regnamespace"
        " AND has_table_privilege(%s, oid, 'INSERT, UPDATE, DELETE, TRUNCATE')",
        (READER,),
    ).fetchall()
    assert writable == []


def test_reader_login_defaults(connection):
    settings = fetch_row(connection, "SELECT rolconfig FROM pg_roles WHERE rolname = %s", (READER,))[0]
    assert "default_transaction_read_only=on" in settings
    assert "statement_timeout=5s" in settings
    assert "max_parallel_workers_per_gather=0" in settings


def test_reader_has_a_temp_file_limit(connection):
    if choose_sslmode(connection.info.host) == "require":
        pytest.skip("A hosted server does not let us set this; the timeout is the protection there.")
    settings = fetch_row(connection, "SELECT rolconfig FROM pg_roles WHERE rolname = %s", (READER,))[0]
    assert "temp_file_limit=256MB" in settings


def test_refused_temp_file_limit_does_not_stop_the_setup(names_reader):
    with names_reader.cursor() as cursor:
        cursor.execute("SELECT 1")
        assert limit_temp_files(cursor) is False
        assert cursor.execute("SELECT 2").fetchone() == (2,)  # the outer transaction still works


# --- The user for name lookups ----------------------------------------------------

@pytest.fixture
def names_reader():
    """The names user's own login, not read-only, so permissions are tested alone."""
    connection = connect_for_names()
    connection.read_only = False
    yield connection
    connection.rollback()
    connection.close()


@pytest.mark.parametrize("table", ["players", "aliases", "match_players", "franchises"])
def test_names_reader_can_read_the_name_tables(names_reader, table):
    assert names_reader.execute(f"SELECT * FROM public.{table} LIMIT 1").fetchone() is not None


@pytest.mark.parametrize("sql", [
    "SELECT * FROM public.deliveries",
    "SELECT raw FROM public.source_files",
    "SELECT * FROM stats.balls",
    "UPDATE public.players SET name = 'x'",
    "DELETE FROM public.aliases",
    "CREATE TABLE public.mine (x int)",
    "SELECT * FROM pg_authid",
])
def test_names_reader_is_refused_everything_else(names_reader, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        names_reader.execute(sql)


def test_name_lookup_uses_its_own_login():
    connection = connect_for_names()
    try:
        assert fetch_row(connection, "SELECT current_user") == (NAMES_READER,)
        assert fetch_row(connection, "SHOW default_transaction_read_only") == ("on",)
    finally:
        connection.close()
