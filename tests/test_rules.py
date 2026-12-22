"""Tests for the context rules in ingest/rules.py, with plain inputs."""

from ingest import rules

NO_EXTRAS = {}
NO_BALL = {"noballs": 1}
WIDE = {"wides": 1}
BYE = {"byes": 1}

# A normal six-over powerplay ending at row 6 of over index 5.
FULL_POWERPLAY = ((0, 1), (5, 6))


# --- legal ball and bowler wicket -------------------------------------------

def test_wides_and_no_balls_are_not_legal():
    assert rules.is_legal_delivery(WIDE) is False
    assert rules.is_legal_delivery(NO_BALL) is False


def test_byes_and_penalty_only_rows_are_legal():
    assert rules.is_legal_delivery(BYE) is True
    assert rules.is_legal_delivery({"penalty": 5}) is True


def test_bowler_gets_caught_but_not_run_out():
    assert rules.is_bowler_wicket("caught") is True
    assert rules.is_bowler_wicket("hit wicket") is True
    assert rules.is_bowler_wicket("run out") is False
    assert rules.is_bowler_wicket("retired hurt") is False


# --- free hit ---------------------------------------------------------------

def test_ball_after_no_ball_is_free_hit():
    assert rules.free_hit_flags([NO_BALL, NO_EXTRAS, NO_EXTRAS]) == [False, True, False]


def test_wide_does_not_use_up_free_hit():
    assert rules.free_hit_flags([NO_BALL, WIDE, NO_EXTRAS]) == [False, False, True]


def test_no_ball_on_free_hit_gives_another_free_hit():
    assert rules.free_hit_flags([NO_BALL, NO_BALL, NO_EXTRAS]) == [False, False, True]


def test_bye_after_no_ball_is_still_the_free_hit():
    assert rules.free_hit_flags([NO_BALL, BYE]) == [False, True]


def test_no_free_hit_without_no_ball():
    assert rules.free_hit_flags([NO_EXTRAS, WIDE, NO_EXTRAS]) == [False, False, False]


# --- powerplay bounds -------------------------------------------------------

def test_bound_after_dot_is_row_number():
    assert rules.parse_powerplay_bound(5.7) == (5, 7)
    assert rules.parse_powerplay_bound(0.1) == (0, 1)


def test_known_broken_end_is_fixed():
    powerplays = [{"from": 0.1, "to": 5.1, "type": "mandatory"}]
    assert rules.powerplay_range(1529271, 1, powerplays) == ((0, 1), (5, 10))


def test_other_innings_keep_the_file_value():
    powerplays = [{"from": 0.1, "to": 3.2, "type": "mandatory"}]
    assert rules.powerplay_range(1527686, 1, powerplays) == ((0, 1), (3, 2))


def test_innings_without_powerplay_gives_none():
    assert rules.powerplay_range(1, 3, []) is None


# --- phase ------------------------------------------------------------------

def test_last_row_of_powerplay_is_powerplay():
    assert rules.phase_for((5, 6), FULL_POWERPLAY, False) == "powerplay"


def test_extra_row_inside_powerplay_over_counts():
    # Over index 5 had 7 rows (one wide) and the file says the powerplay ends at 5.7.
    assert rules.phase_for((5, 7), ((0, 1), (5, 7)), False) == "powerplay"


def test_row_after_mid_over_end_is_middle():
    # Shortened match: powerplay ends at row 2 of over index 3.
    assert rules.phase_for((3, 3), ((0, 1), (3, 2)), False) == "middle"


def test_over_index_14_is_middle_and_15_is_death():
    assert rules.phase_for((14, 6), FULL_POWERPLAY, False) == "middle"
    assert rules.phase_for((15, 1), FULL_POWERPLAY, False) == "death"


def test_super_over_ball_has_no_phase():
    assert rules.phase_for((0, 1), None, True) is None
