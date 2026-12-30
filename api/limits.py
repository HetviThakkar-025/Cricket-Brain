"""Limit the new questions per visitor and for the whole site each day (D-022).

Every new question uses a free model plan, so one visitor must not use up the day.
"""

import hashlib
import hmac
import ipaddress
from datetime import UTC, datetime

from ingest.db import connect_for_limits
from ingest.settings import LIMITS_KEYS, load_db_settings

QUESTIONS_PER_VISITOR = 10
QUESTIONS_PER_SITE = 40
SITE = "site"

RESET_TEXT = "The count starts again at 5:30 AM India time (midnight UTC)."
VISITOR_MESSAGE = f"You have used today's {QUESTIONS_PER_VISITOR} new questions. {RESET_TEXT}"
SITE_MESSAGE = f"The site has reached its limit of new questions for today. {RESET_TEXT}"

# One statement checks the limit and adds one. With a separate check first, two
# requests at the same moment could both see room for one more.
ADD_ONE_SQL = """
INSERT INTO question_counts (day, counted_for, questions)
VALUES (%s, %s, 1)
ON CONFLICT (day, counted_for) DO UPDATE
SET questions = question_counts.questions + 1
WHERE question_counts.questions < %s
RETURNING questions
"""


class LimitReached(Exception):
    """No new question is allowed today. The text is shown to the visitor."""


def limits_are_on():
    """Limits are switched on by setting LIMITS_PASSWORD and LIMITS_SALT."""
    try:
        load_db_settings(LIMITS_KEYS)
    except SystemExit:
        return False
    return True


def get_visitor_address(request):
    """The visitor's IP address. On Vercel the direct connection comes from Vercel itself.

    Vercel overwrites this header, so a visitor cannot invent another address.
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else ""


def simplify_address(address):
    """One home usually gets a whole /64 block of IPv6 addresses, so count the block as one visitor."""
    try:
        parsed = ipaddress.ip_address(address)
    except ValueError:
        return address
    if parsed.version == 6 and parsed.ipv4_mapped:
        return str(parsed.ipv4_mapped)  # an IPv4 address written in the IPv6 style
    if parsed.version == 6:
        return str(ipaddress.ip_network(f"{parsed}/64", strict=False))
    return str(parsed)


def hash_visitor(address, day, salt):
    """The same visitor gets another hash every day, so days cannot be linked."""
    text = f"{day.isoformat()} {simplify_address(address)}"
    return hmac.new(salt.encode(), text.encode(), hashlib.sha256).hexdigest()


def add_one(connection, day, counted_for, limit):
    """Count one question. Returns False when the limit is already reached."""
    return connection.execute(ADD_ONE_SQL, [day, counted_for, limit]).fetchone() is not None


def count_question(connection, visitor, day):
    """Count one new question for the visitor and the site, or raise LimitReached."""
    # One transaction: when the site is full, the visitor's own count is undone too.
    with connection.transaction():
        if not add_one(connection, day, visitor, QUESTIONS_PER_VISITOR):
            raise LimitReached(VISITOR_MESSAGE)
        if not add_one(connection, day, SITE, QUESTIONS_PER_SITE):
            raise LimitReached(SITE_MESSAGE)
        connection.execute("DELETE FROM question_counts WHERE day < %s", [day])


def count_request(request):
    """Count the question of this web request, or raise LimitReached."""
    salt = load_db_settings(LIMITS_KEYS)["LIMITS_SALT"]
    today = datetime.now(UTC).date()
    visitor = hash_visitor(get_visitor_address(request), today, salt)
    connection = connect_for_limits()
    try:
        count_question(connection, visitor, today)
        connection.commit()
    finally:
        connection.close()
