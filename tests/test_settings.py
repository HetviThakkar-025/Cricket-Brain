"""Tests for reading the .env file."""

from ingest.settings import parse_env_text


def test_reads_key_value_pairs():
    values = parse_env_text("PGHOST=localhost\nPGPORT=5432")
    assert values == {"PGHOST": "localhost", "PGPORT": "5432"}


def test_skips_comments_and_blank_lines():
    values = parse_env_text("# database\n\nPGUSER=postgres\n")
    assert values == {"PGUSER": "postgres"}


def test_removes_quotes_around_value():
    values = parse_env_text('PGPASSWORD="pa ss"\nPGDATABASE=\'cricket_brain\'')
    assert values == {"PGPASSWORD": "pa ss", "PGDATABASE": "cricket_brain"}


def test_keeps_equals_signs_inside_value():
    # Passwords can contain '=', so only the first '=' splits the line.
    values = parse_env_text("PGPASSWORD=a=b=c")
    assert values == {"PGPASSWORD": "a=b=c"}


def test_ignores_lines_without_equals():
    values = parse_env_text("not a setting\nPGHOST=localhost")
    assert values == {"PGHOST": "localhost"}
