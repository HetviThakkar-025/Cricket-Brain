"""Tests for the seed data rules and the real seed files."""

from ingest.seeds import SEED_DIR, build_alias_rows, find_seed_problems, read_csv_rows


def test_valid_seeds_have_no_problems():
    problems = find_seed_problems(
        ["Delhi Capitals"],
        [{"team_name": "Delhi Daredevils", "franchise_name": "Delhi Capitals"}],
        [{"alias": "DD", "franchise_name": "Delhi Capitals"}],
    )
    assert problems == []


def test_duplicate_franchise_is_a_problem():
    problems = find_seed_problems(["Mumbai Indians", "Mumbai Indians"], [], [])
    assert problems == ["Franchise listed twice: Mumbai Indians"]


def test_duplicate_team_is_a_problem():
    team = {"team_name": "Mumbai Indians", "franchise_name": "Mumbai Indians"}
    problems = find_seed_problems(["Mumbai Indians"], [team, team], [])
    assert problems == ["Team listed twice: Mumbai Indians"]


def test_team_with_unknown_franchise_is_a_problem():
    team = {"team_name": "Kings XI Punjab", "franchise_name": "Punjab"}
    problems = find_seed_problems(["Punjab Kings"], [team], [])
    assert problems == ["Team Kings XI Punjab points to unknown franchise Punjab"]


def test_alias_with_unknown_franchise_is_a_problem():
    alias = {"alias": "RCB", "franchise_name": "Royal Challengers"}
    problems = find_seed_problems(["Royal Challengers Bengaluru"], [], [alias])
    assert problems == ["Alias RCB points to unknown franchise Royal Challengers"]


def test_old_team_names_become_franchise_aliases():
    teams = [{"team_name": "Kings XI Punjab", "franchise_name": "Punjab Kings"}]
    abbreviations = [{"alias": "KXIP", "franchise_name": "Punjab Kings"}]
    assert build_alias_rows(teams, abbreviations) == [
        ("Kings XI Punjab", "Punjab Kings"),
        ("KXIP", "Punjab Kings"),
    ]


def test_real_seed_files_are_valid_and_complete():
    # D-005: 19 team names map to 15 franchises.
    franchise_names = [row["name"] for row in read_csv_rows(SEED_DIR / "franchises.csv")]
    team_rows = read_csv_rows(SEED_DIR / "teams.csv")
    abbreviation_rows = read_csv_rows(SEED_DIR / "franchise_aliases.csv")
    assert find_seed_problems(franchise_names, team_rows, abbreviation_rows) == []
    assert len(franchise_names) == 15
    assert len(team_rows) == 19
