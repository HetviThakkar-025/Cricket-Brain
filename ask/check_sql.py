"""Decide whether SQL written by the language model may run (D-010).

We parse the SQL into a tree and allow only what we know, instead of searching
the text for bad words. Anything not on a list below is refused.

This is one of several barriers. The cricket_reader user and the read-only
transaction still protect the database if a rule here has a gap.
"""

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

ALLOWED_VIEWS = {
    "balls", "super_over_balls", "wickets", "fielding", "matches", "batting_innings", "bowling_innings",
}

# Our own functions. sqlglot does not know them, so it reports them by name.
OUR_FUNCTIONS = {"strike_rate", "economy", "average", "overs_text"}

# Built-in functions, by the name sqlglot gives them. It also counts AND, OR,
# CASE and CAST as functions, so they are listed too.
ALLOWED_BUILT_INS = {
    # logic
    "AND", "OR", "XOR", "CASE", "IF", "CAST", "COALESCE", "NULLIF", "EXISTS", "GREATEST", "LEAST",
    # totals
    "COUNT", "SUM", "AVG", "MIN", "MAX", "STDDEV", "LOGICAL_OR", "LOGICAL_AND",
    "GROUP_CONCAT", "ARRAY_AGG", "PERCENTILE_CONT",
    # numbers
    "ROUND", "ABS", "FLOOR", "CEIL",
    # text
    "LOWER", "UPPER", "CONCAT", "LENGTH", "TRIM", "SUBSTRING",
    # dates
    "EXTRACT", "TIMESTAMP_TRUNC",
    # ranking and running totals
    "RANK", "DENSE_RANK", "ROW_NUMBER", "LAG", "LEAD", "FIRST_VALUE", "LAST_VALUE",
}

# Things that change data or take locks. They can hide inside a WITH clause.
FORBIDDEN_PARTS = (exp.DML, exp.DDL, exp.Command, exp.Into, exp.Lock)


class SqlRejected(Exception):
    """The SQL broke a rule. The message is sent to the model, so it says what to change."""


def check_sql(sql_text):
    """Return the SQL to run, or raise SqlRejected.

    The returned text is written out from the checked tree, so what runs is
    exactly what was checked. Comments are dropped on the way.
    """
    tree = parse_single_select(sql_text)
    check_no_forbidden_parts(tree)
    check_tables(tree)
    check_functions(tree)
    return tree.sql(dialect="postgres", pretty=True, comments=False)


def parse_single_select(sql_text):
    try:
        statements = sqlglot.parse(sql_text, read="postgres")
    except (SqlglotError, RecursionError):
        raise SqlRejected("The SQL could not be parsed as PostgreSQL.")

    if len(statements) != 1 or statements[0] is None:
        raise SqlRejected("Write exactly one SQL statement.")
    tree = statements[0]
    # UNION joins two SELECTs, for example normal balls plus super-over balls.
    if not isinstance(tree, (exp.Select, exp.SetOperation)):
        raise SqlRejected("Only a SELECT query is allowed.")
    return tree


def check_no_forbidden_parts(tree):
    for part in tree.find_all(*FORBIDDEN_PARTS):
        # A SELECT or UNION can itself be classed as one of these; those are fine.
        if not isinstance(part, exp.Query):
            raise SqlRejected("The query may only read data: no changes, SELECT INTO or FOR UPDATE.")


def check_tables(tree):
    """Every table must be one of our views or a WITH query defined in this SQL."""
    with_names = {cte.alias for cte in tree.find_all(exp.CTE)}
    for name in with_names:
        # Otherwise a WITH query named pg_settings could hide a use of the real one.
        if name.lower().startswith("pg_"):
            raise SqlRejected(f"Rename the WITH query '{name}'.")

    used_views = set()
    for table in tree.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            raise SqlRejected("Functions cannot be used as tables.")
        schema_is_ours = table.catalog == "" and table.db in ("", "stats")
        if schema_is_ours and table.name in ALLOWED_VIEWS:
            used_views.add(table.name)
        elif table.catalog == "" and table.db == "" and table.name in with_names:
            continue
        else:
            raise SqlRejected(
                f"Unknown table '{table.sql()}'. Use only: {', '.join(sorted(ALLOWED_VIEWS))}."
            )

    if not used_views:
        # Without this, 'SELECT 22' would pass off an invented number as data.
        raise SqlRejected("The query must read from at least one of the views.")


def check_functions(tree):
    for function in tree.find_all(exp.Func):
        if isinstance(function, exp.Anonymous):
            name = function.name
            allowed = name.lower() in OUR_FUNCTIONS
        else:
            name = function.sql_name()
            allowed = name in ALLOWED_BUILT_INS
        if not allowed:
            raise SqlRejected(f"The function '{name}' is not allowed.")
