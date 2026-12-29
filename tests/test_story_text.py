"""Rules of the story text (D-008). Plain inputs first, then real matches."""

from datetime import date
from decimal import Decimal

import pytest

from ingest.db import connect
from stories.read_match import read_match
from stories.write_text import (SUPER_OVER, balls_in_target, bowling_team, count_team_wickets, describe_ball, describe_wicket,
                                match_title, needed_text, result_text, score_text, split_into_overs,
                                super_over_names, top_scorers_text, wicket_takers_text, write_chunks)

FINAL_2019 = 1181768
TWO_SUPER_OVERS = 1216517  # Mumbai Indians v Kings XI Punjab, 18 October 2020


def make_ball(**changes):
    ball = {"over_index": 0, "phase": "powerplay", "runs_batter": 0, "runs_extras": 0, "runs_total": 0,
            "wides": 0, "noballs": 0, "byes": 0, "legbyes": 0, "penalty": 0, "is_legal_ball": True,
            "counts_as_ball_faced": True, "is_four": False, "is_six": False,
            "batter_id": "a", "batter": "A", "bowler_id": "z", "bowler": "Z", "wickets": []}
    return {**ball, **changes}


def make_wicket(kind, fielders=(), is_bowler_wicket=True):
    fielders = [{"name": name, "is_substitute": substitute} for name, substitute in fielders]
    return {"kind": kind, "player_out": "A", "is_bowler_wicket": is_bowler_wicket, "fielders": fielders}


def make_match(**changes):
    match = {"season": 2019, "stage": "Final", "match_number": None, "start_date": date(2019, 5, 5),
             "team1": "Reds", "team2": "Blues", "winner": "Reds", "super_over_winner": None,
             "outcome_result": None, "outcome_method": None, "win_by_runs": 1, "win_by_wickets": None}
    return {**match, **changes}


# --- One ball -----------------------------------------------------------------

@pytest.mark.parametrize("changes, expected", [
    ({}, "A no run"),
    ({"runs_batter": 2}, "A 2"),
    ({"runs_batter": 4, "is_four": True}, "A four"),
    ({"runs_batter": 4, "is_four": False}, "A 4"),  # four runs without a boundary
    ({"runs_batter": 6, "is_six": True}, "A six"),
    ({"wides": 1}, "A wide"),
    ({"wides": 5}, "A 5 wides"),
    ({"runs_batter": 1, "noballs": 1}, "A 1 and no-ball"),
    ({"legbyes": 1}, "A leg bye"),
    ({"penalty": 5}, "A 5 penalty runs"),
])
def test_describe_ball(changes, expected):
    assert describe_ball(make_ball(**changes)) == expected


@pytest.mark.parametrize("wicket, expected", [
    (make_wicket("lbw"), "A lbw"),
    (make_wicket("caught", [("K", False)]), "A caught by K"),
    (make_wicket("caught", [("S", True)]), "A caught by S (substitute)"),
    (make_wicket("run out", [("K", False), ("L", False)]), "A run out by K and L"),
    (make_wicket("caught and bowled", [("Z", False)]), "A caught and bowled"),
])
def test_describe_wicket(wicket, expected):
    assert describe_wicket(wicket) == expected


# --- Counting -----------------------------------------------------------------

def test_retired_hurt_is_not_a_team_wicket():
    balls = [make_ball(wickets=[make_wicket("retired hurt", is_bowler_wicket=False)]),
             make_ball(wickets=[make_wicket("run out", is_bowler_wicket=False)])]
    assert count_team_wickets(balls) == 1


def test_run_out_is_not_a_bowler_wicket():
    assert wicket_takers_text([make_ball(wickets=[make_wicket("run out", is_bowler_wicket=False)])], "Blues") == ""


def test_wickets_name_the_bowling_team():
    balls = [make_ball(wickets=[make_wicket("bowled")])]
    assert wicket_takers_text(balls, "Blues", " in these overs") == "Wickets for Blues bowlers in these overs: Z 1."


@pytest.mark.parametrize("batting, bowling", [("Reds", "Blues"), ("Blues", "Reds")])
def test_bowling_team(batting, bowling):
    assert bowling_team(make_match(), {"batting_team": batting}) == bowling


@pytest.mark.parametrize("super_over_innings, expected", [
    ([], {}),
    ([3, 4], {3: "super over", 4: "super over"}),
    ([3, 4, 5, 6], {3: "first super over", 4: "first super over", 5: "second super over", 6: "second super over"}),
])
def test_super_over_names(super_over_innings, expected):
    innings_list = [{"innings_no": number, "is_super_over": number in super_over_innings} for number in range(1, 7)]
    assert super_over_names(innings_list) == expected


def test_shared_top_score_names_everyone():
    balls = [make_ball(runs_batter=4), make_ball(runs_batter=4, batter_id="b", batter="B")]
    assert top_scorers_text(balls) == "Most runs: A 4 (1 ball) and B 4 (1 ball)."


def test_players_with_the_same_name_stay_separate():
    balls = [make_ball(runs_batter=4), make_ball(runs_batter=1, batter_id="b", batter="A")]
    assert top_scorers_text(balls) == "Most runs: A 4 (1 ball)."


def test_overs_keep_a_running_score():
    balls = [make_ball(runs_total=1, wides=1, is_legal_ball=False), make_ball(runs_total=4),
             make_ball(over_index=1, runs_total=2)]
    first, second = split_into_overs(balls)
    assert (first.runs_after, first.legal_balls_after) == (5, 1)
    assert (second.number, second.runs_before, second.runs_after) == (2, 5, 7)


def test_over_with_two_phases_goes_with_its_first_ball():
    overs = split_into_overs([make_ball(phase="powerplay"), make_ball(phase="middle")])
    assert [over.phase for over in overs] == ["powerplay"]


def test_ten_wickets_is_all_out():
    assert score_text(82, 10) == "82 all out"
    assert score_text(82, 9) == "82/9"


# --- The chase ----------------------------------------------------------------

def test_target_overs_use_cricket_notation():
    assert balls_in_target(Decimal("20.0")) == 120
    assert balls_in_target(Decimal("9.4")) == 58


CHASE = {"target_runs": 150, "target_overs": Decimal("20.0")}


@pytest.mark.parametrize("match, innings, runs, legal_balls, expected", [
    (make_match(), CHASE, 141, 114, "9 needed from 6 balls."),
    (make_match(), CHASE, 150, 114, ""),   # target reached
    (make_match(), CHASE, 148, 120, ""),   # no balls left
    (make_match(), {"target_runs": None, "target_overs": None}, 10, 6, ""),
    (make_match(outcome_method="D/L"), CHASE, 141, 114, ""),  # the target may have changed
])
def test_needed_text(match, innings, runs, legal_balls, expected):
    assert needed_text(match, innings, runs, legal_balls) == expected


# --- Titles and results -------------------------------------------------------

def test_title():
    assert match_title(make_match()) == "IPL 2019 Final, Reds v Blues, 5 May 2019"
    assert match_title(make_match(stage=None, match_number=7)).startswith("IPL 2019 match 7, ")


@pytest.mark.parametrize("changes, expected", [
    ({}, "Reds won by 1 run."),
    ({"win_by_runs": None, "win_by_wickets": 5}, "Reds won by 5 wickets."),
    ({"win_by_runs": 9, "outcome_method": "D/L"}, "Reds won by 9 runs (D/L method)."),
    ({"outcome_result": "no result"}, "The match had no result."),
    ({"outcome_result": "tie", "super_over_winner": "Blues"}, "The match was tied. Blues won the super over."),
])
def test_result_text(changes, expected):
    assert result_text(make_match(**changes)) == expected


# --- Real matches -------------------------------------------------------------

@pytest.fixture(scope="module")
def connection():
    connection = connect()
    connection.read_only = True
    yield connection
    connection.close()


def test_final_2019(connection):
    chunks = write_chunks(*read_match(connection, FINAL_2019))
    assert [chunk.phase for chunk in chunks] == [None] + ["powerplay", "middle", "death"] * 2

    assert "Mumbai Indians won by 1 run." in chunks[0].text
    last_over = chunks[-1].text.splitlines()[-1]
    assert last_over == (
        "Over 20 (last over), bowled by SL Malinga: 7 runs and 2 wickets. At the start of this over: "
        "9 needed from 6 balls. Ball by ball: SR Watson 1; RA Jadeja 1; "
        "SR Watson 2; SR Watson 1 (SR Watson run out); SN Thakur 2; SN Thakur no run (SN Thakur lbw). Score 148/7.")


def test_each_innings_names_the_bowling_team(connection):
    summary, *phases = write_chunks(*read_match(connection, FINAL_2019))
    assert phases[0].text.startswith("Mumbai Indians batted and Chennai Super Kings bowled.")
    assert phases[-1].text.startswith("Chennai Super Kings batted and Mumbai Indians bowled.")
    assert "Wickets for Mumbai Indians bowlers in these overs: JJ Bumrah 1 and SL Malinga 1." in phases[-1].text
    assert "Wickets for Chennai Super Kings bowlers: DL Chahar 3" in summary.text
    assert "Wickets for Mumbai Indians bowlers: JJ Bumrah 2" in summary.text


def test_the_bowling_team_agrees_with_the_squads(connection):
    """In every innings of every match, the bowlers are in the squad of the team we name."""
    rows = connection.execute("""
        SELECT DISTINCT t1.name, t2.name, bat.name, squad.name
        FROM deliveries d
        JOIN innings i ON i.match_id = d.match_id AND i.innings_no = d.innings_no
        JOIN matches m ON m.match_id = d.match_id
        JOIN teams t1 ON t1.team_id = m.team1_id
        JOIN teams t2 ON t2.team_id = m.team2_id
        JOIN teams bat ON bat.team_id = i.batting_team_id
        JOIN match_players mp ON mp.match_id = d.match_id AND mp.player_id = d.bowler_id
        JOIN teams squad ON squad.team_id = mp.team_id""").fetchall()
    assert rows
    for team1, team2, batting, squad in rows:
        assert bowling_team({"team1": team1, "team2": team2}, {"batting_team": batting}) == squad


def test_two_super_overs_are_told_in_order(connection):
    summary, *phases = write_chunks(*read_match(connection, TWO_SUPER_OVERS))
    titles = [chunk.title.split(": ")[-1] for chunk in phases if chunk.phase == SUPER_OVER]
    assert titles == ["Kings XI Punjab batting, first super over", "Mumbai Indians batting, first super over",
                      "Mumbai Indians batting, second super over", "Kings XI Punjab batting, second super over"]
    assert "Kings XI Punjab won the second super over." in summary.text
    assert "Mumbai Indians scored 5/1 in the first super over." in summary.text
    assert "Kings XI Punjab scored 15/0 in the second super over." in summary.text


def test_five_sixes_in_a_row_are_counted(connection):
    match_id = connection.execute("SELECT match_id FROM matches WHERE start_date = '2023-04-09'"
                                  " AND win_by_wickets = 3").fetchone()[0]
    chunk = write_chunks(*read_match(connection, match_id))[-1]
    assert chunk.text.splitlines()[-1].endswith("RK Singh hit 5 sixes. Score 207/7.")
    assert "Most runs in these overs: RK Singh" in chunk.text  # not his whole innings


def test_unknown_match(connection):
    assert read_match(connection, 1) is None


@pytest.mark.parametrize("name, condition", [
    ("super over", "outcome_result = 'tie'"),
    ("rain", "outcome_method = 'D/L'"),
    ("no result", "outcome_result = 'no result'"),
])
def test_unusual_matches_are_written(connection, name, condition):
    match_ids = [row[0] for row in connection.execute(f"SELECT match_id FROM matches WHERE {condition}")]
    assert match_ids
    for match_id in match_ids:
        chunks = write_chunks(*read_match(connection, match_id))
        for chunk in chunks:
            assert "None" not in chunk.title + chunk.text, match_id
        if name == "super over":
            assert SUPER_OVER in [chunk.phase for chunk in chunks], match_id


def test_every_ball_lands_in_one_phase_chunk(connection):
    """All overs of the first innings appear once, also when a phase changes inside an over."""
    match_ids = [row[0] for row in connection.execute(
        "SELECT DISTINCT match_id FROM (SELECT match_id FROM deliveries WHERE NOT is_super_over"
        " GROUP BY match_id, innings_no, over_index HAVING count(DISTINCT phase) > 1) AS split_overs")]
    for match_id in match_ids + [FINAL_2019]:
        match, innings_list = read_match(connection, match_id)
        lines = [line for chunk in write_chunks(match, innings_list) for line in chunk.text.splitlines()
                 if line.startswith("Over ")]
        overs = {(ball["innings_no"], ball["over_index"]) for innings in innings_list for ball in innings["balls"]}
        assert len(lines) == len(overs), match_id
