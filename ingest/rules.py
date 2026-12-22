"""Cricket rules that need more than one delivery row, computed in Python at load time (D-006).

Rules that need only the row itself (legal ball, six, four, dot ball...) are
Postgres generated columns in db/schema.sql, not here.
"""

# Death overs start at this 0-based over index, so index 15 is the 16th over (D-006).
DEATH_OVER_START = 15

# Wicket kinds credited to the bowler. Run outs, retired hurt, retired out and
# obstructing the field are not (confirmed 2026-12-22).
BOWLER_WICKET_KINDS = {"caught", "bowled", "lbw", "caught and bowled", "stumped", "hit wicket"}

# Powerplay ends that the files store wrongly. Both are 20-over innings whose
# over 5 has 10 rows, but the file says 5.1: row 10 was written as 5.10 and lost
# its trailing zero. Key: (match_id, innings_no). Value: (over index, row in over).
POWERPLAY_END_FIXES = {
    (1529271, 1): (5, 10),
    (829737, 2): (5, 10),
}


def is_legal_delivery(extras):
    """A legal ball has no wide and no no-ball. Penalty-only rows are legal."""
    return "wides" not in extras and "noballs" not in extras


def is_bowler_wicket(kind):
    return kind in BOWLER_WICKET_KINDS


def parse_powerplay_bound(value):
    """Turn a powerplay bound such as 5.7 into (5, 7).

    The number after the dot is the row number inside the over, counting
    wides and no-balls, not the legal ball number (verified on all files).
    """
    over_text, row_text = str(value).split(".")
    return int(over_text), int(row_text)


def powerplay_range(match_id, innings_no, powerplays):
    """Return (start, end) positions of the innings' powerplay, or None if it has none.

    Each position is (over index, row number in the over). Every regular
    innings has exactly one powerplay (verified), so only the first is used.
    """
    if not powerplays:
        return None
    start = parse_powerplay_bound(powerplays[0]["from"])
    end = parse_powerplay_bound(powerplays[0]["to"])
    end = POWERPLAY_END_FIXES.get((match_id, innings_no), end)
    return start, end


def phase_for(position, powerplay, is_super_over):
    """Return 'powerplay', 'middle', 'death', or None for a super-over ball.

    position is (over index, row number in the over). Python compares tuples
    item by item, so (5, 7) comes after (5, 6) and before (6, 1).
    """
    if is_super_over:
        return None
    if powerplay is not None:
        start, end = powerplay
        if start <= position <= end:
            return "powerplay"
    over_index = position[0]
    if over_index < DEATH_OVER_START:
        return "middle"
    return "death"


def free_hit_flags(extras_in_order):
    """For one innings' deliveries in order, mark the first legal ball after a no-ball.

    A wide between the no-ball and the next legal ball does not use up the free
    hit, and the free hit carries into the next over.
    """
    flags = []
    free_hit_owed = False
    for extras in extras_in_order:
        legal = is_legal_delivery(extras)
        flags.append(legal and free_hit_owed)
        if "noballs" in extras:
            free_hit_owed = True
        elif legal:
            free_hit_owed = False
    return flags
