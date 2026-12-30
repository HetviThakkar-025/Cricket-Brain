"""The file Vercel starts. It looks for `app` in index.py, not in api/app.py."""

from api.app import app
from ingest.settings import LIMITS_KEYS, load_db_settings

# The public site must never run without its question limits (D-022), so a missing
# setting stops it here. On our own computer index.py is not used and limits are optional.
load_db_settings(LIMITS_KEYS)
