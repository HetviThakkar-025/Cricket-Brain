"""Read database settings from the .env file.

The .env file is git-ignored so the password never reaches GitHub.
We read it with a few lines of plain Python instead of adding a library.
"""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
# Another file can be named for one command, to work on the hosted database (D-014).
ENV_FILE = PROJECT_ROOT / os.environ.get("CRICKET_ENV_FILE", ".env")

REQUIRED_KEYS = ["PGHOST", "PGPORT", "PGDATABASE", "PGUSER", "PGPASSWORD"]
READER_KEYS = ["PGHOST", "PGPORT", "PGDATABASE", "READER_PASSWORD"]
NAMES_KEYS = ["PGHOST", "PGPORT", "PGDATABASE", "NAMES_PASSWORD"]
STORIES_KEYS = ["PGHOST", "PGPORT", "PGDATABASE", "STORIES_PASSWORD"]
LIMITS_KEYS = ["PGHOST", "PGPORT", "PGDATABASE", "LIMITS_PASSWORD", "LIMITS_SALT"]


def parse_env_text(text):
    """Turn the lines of a .env file into a dict.

    Blank lines and lines starting with # are skipped. Quotes around a value
    are removed, because people often write PGPASSWORD="secret".
    """
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line == "" or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        values[key] = value
    return values


def read_secret(name):
    """An API key from the environment, the chosen settings file or .env, or None.

    .env comes last because a file such as .env.neon-dev holds only database settings.
    """
    if os.environ.get(name):
        return os.environ[name]
    for path in (ENV_FILE, PROJECT_ROOT / ".env"):
        if path.exists():
            value = parse_env_text(path.read_text(encoding="utf-8")).get(name)
            if value:
                return value
    return None


def load_db_settings(required_keys=REQUIRED_KEYS):
    """Return the connection settings, or stop with a clear message.

    A real environment variable wins over the .env file, so a server can set
    its own values without a file.
    """
    file_values = {}
    if ENV_FILE.exists():
        file_values = parse_env_text(ENV_FILE.read_text(encoding="utf-8"))

    settings = {}
    missing = []
    for key in required_keys:
        value = os.environ.get(key) or file_values.get(key)
        if not value:
            missing.append(key)
        settings[key] = value

    if missing:
        raise SystemExit(
            "Missing database settings: " + ", ".join(missing)
            + ". Copy .env.example to .env and fill them in."
        )
    return settings
