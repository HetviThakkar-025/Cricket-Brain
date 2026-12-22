"""Checks run on a parsed match before it is loaded (D-007 part 2).

Blocking problems stop the match from loading: data that cannot be right.
Warnings are only reported: data that is unusual but can be real.
Both functions return a list of messages; an empty list means all is well.
"""

EXTRAS_COLUMNS = ["extras_wides", "extras_noballs", "extras_byes", "extras_legbyes", "extras_penalty"]

# Wickets that do not use up one of the ten (proposed "team wicket fallen" rule).
NOT_A_TEAM_WICKET = {"retired hurt"}


def find_blocking_problems(parsed, known_team_names):
    problems = []
    problems.extend(check_run_sums(parsed["deliveries"]))
    problems.extend(check_team_names(parsed, known_team_names))
    return problems


def find_warnings(parsed):
    warnings = []
    warnings.extend(check_legal_balls_per_over(parsed))
    warnings.extend(check_wickets_per_innings(parsed["wickets"]))
    warnings.extend(check_mid_over_powerplay_ends(parsed))
    return warnings


def check_run_sums(delivery_rows):
    """Total runs must equal batter runs plus extras, and the extras must add up."""
    problems = []
    for row in delivery_rows:
        where = f"innings {row['innings_no']} row {row['row_seq']}"
        if row["runs_total"] != row["runs_batter"] + row["runs_extras"]:
            problems.append(f"{where}: runs.total is not batter + extras")
        extras_sum = sum(row[column] or 0 for column in EXTRAS_COLUMNS)
        if extras_sum != row["runs_extras"]:
            problems.append(f"{where}: extras do not add up to runs.extras")
    return problems


def check_team_names(parsed, known_team_names):
    """Every team name must be in the seed file, so it maps to a franchise (D-007 part 5)."""
    match = parsed["match"]
    names = {match["team1_name"], match["team2_name"]}
    names.update(row["team_name"] for row in parsed["match_players"])
    for optional in ["toss_winner_name", "outcome_winner_name", "outcome_eliminator_name"]:
        if match[optional]:
            names.add(match[optional])
    unknown = sorted(name for name in names if name not in known_team_names)
    return [f"Unknown team name (add it to db/seed/teams.csv): {name}" for name in unknown]


def count_rows_and_legal_balls_per_over(delivery_rows):
    """Map (innings_no, over_index) to [row count, legal ball count]."""
    counts = {}
    for row in delivery_rows:
        key = (row["innings_no"], row["over_index"])
        if key not in counts:
            counts[key] = [0, 0]
        counts[key][0] += 1
        if row["extras_wides"] is None and row["extras_noballs"] is None:
            counts[key][1] += 1
    return counts


def check_legal_balls_per_over(parsed):
    """An over should have 6 legal balls, except the last over of an innings
    and innings the file flags as miscounted."""
    warnings = []
    miscounted = {row["innings_no"] for row in parsed["innings"] if row["has_miscounted_overs"]}
    counts = count_rows_and_legal_balls_per_over(parsed["deliveries"])

    last_over = {}
    for innings_no, over_index in counts:
        last_over[innings_no] = max(last_over.get(innings_no, over_index), over_index)

    for (innings_no, over_index), (_, legal_balls) in counts.items():
        if legal_balls == 6 or innings_no in miscounted:
            continue
        if legal_balls < 6 and over_index == last_over[innings_no]:
            continue
        warnings.append(f"innings {innings_no} over index {over_index}: {legal_balls} legal balls")
    return warnings


def check_wickets_per_innings(wicket_rows):
    warnings = []
    per_innings = {}
    for row in wicket_rows:
        if row["kind"] not in NOT_A_TEAM_WICKET:
            per_innings[row["innings_no"]] = per_innings.get(row["innings_no"], 0) + 1
    for innings_no, count in per_innings.items():
        if count > 10:
            warnings.append(f"innings {innings_no}: {count} wickets")
    return warnings


def check_mid_over_powerplay_ends(parsed):
    """Report a powerplay that ends before the last row of its over.

    Real in shortened matches, but it is also how a broken value such as
    5.1 for 5.10 shows up, so a person should look at each new one.
    """
    warnings = []
    counts = count_rows_and_legal_balls_per_over(parsed["deliveries"])
    for innings_no, powerplay in parsed["powerplays"].items():
        if powerplay is None:
            continue
        end_over, end_row = powerplay[1]
        rows_in_over = counts.get((innings_no, end_over), [0, 0])[0]
        if end_row < rows_in_over:
            warnings.append(
                f"innings {innings_no}: powerplay ends at row {end_row} of over index "
                f"{end_over}, which has {rows_in_over} rows"
            )
    return warnings
