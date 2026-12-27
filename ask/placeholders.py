"""Replace PLAYER_1 and TEAM_1 in the model's SQL with real ids and names.

The model never sees an id. It writes batter_id = 'PLAYER_1' and says which
words of the question PLAYER_1 stands for; our own lookup does the rest.
"""

import re

from sqlglot import exp

from ask.check_sql import SqlRejected, parse_single_select

PLACEHOLDER = re.compile(r"(PLAYER|TEAM)_\d+")

PLAYER_NAME_COLUMNS = {"batter", "bowler", "non_striker", "player_out", "fielder", "player_of_match"}
TEAM_COLUMNS = {"batting_team", "bowling_team", "fielding_team", "team1", "team2", "toss_winner", "winner"}
COMPARISONS = (exp.EQ, exp.NEQ, exp.In, exp.Like, exp.ILike)


def is_player(placeholder):
    return placeholder.startswith("PLAYER_")


def fill_placeholders(sql_text, values):
    """Return the SQL with each placeholder replaced by its value.

    Raises SqlRejected, with a message for the model, when a placeholder is
    missing or misused. A misused one would not fail in the database: it would
    quietly match no rows.
    """
    tree = parse_single_select(sql_text)
    well_used = check_comparisons(tree)

    used = set()
    for literal in list(tree.find_all(exp.Literal)):
        if not PLACEHOLDER.fullmatch(literal.name):
            continue
        name = literal.name
        if name not in values:
            raise SqlRejected(f"{name} is used in the SQL but is not listed in names.")
        if id(literal) not in well_used:
            raise SqlRejected(f"Compare {name} directly with a player id column or a team column.")
        used.add(name)

    unused = sorted(set(values) - used)
    if unused:
        raise SqlRejected(f"{', '.join(unused)} is listed in names but not used in the SQL as a quoted value.")

    for literal in list(tree.find_all(exp.Literal)):
        if literal.name in used:
            literal.replace(exp.Literal.string(values[literal.name]))
    return tree.sql(dialect="postgres")


def check_comparisons(tree):
    """Check each text compared with a player or team column.

    Returns the ids of the placeholder literals that were compared correctly.
    """
    well_used = set()
    for comparison in tree.find_all(*COMPARISONS):
        # The parts can be on either side: 'TEAM_1' IN (team1, team2).
        parts = [comparison.this, comparison.args.get("expression")] + comparison.expressions
        columns = [part.name for part in parts if isinstance(part, exp.Column)]
        texts = [part for part in parts if isinstance(part, exp.Literal) and part.is_string]
        for column in columns:
            for text in texts:
                check_one_comparison(column, text.name)
                if PLACEHOLDER.fullmatch(text.name):
                    well_used.add(id(text))
    return well_used


def check_one_comparison(column, text):
    is_placeholder = PLACEHOLDER.fullmatch(text) is not None
    if column in PLAYER_NAME_COLUMNS:
        raise SqlRejected(f"Do not compare {column} with text. Compare {column}_id with a PLAYER placeholder.")
    if column in TEAM_COLUMNS:
        if not is_placeholder or is_player(text):
            raise SqlRejected(f"Compare {column} only with a TEAM placeholder.")
    elif column.endswith("_id") and column != "match_id":
        if not is_placeholder or not is_player(text):
            raise SqlRejected(f"Compare {column} only with a PLAYER placeholder.")
    elif is_placeholder:
        raise SqlRejected(f"{text} cannot be compared with {column}.")
