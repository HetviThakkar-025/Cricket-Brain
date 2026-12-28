"""Send messages to a language model: Groq first, Gemini as backup (D-017).

Both offer an address that understands the openai package, so one function
serves both. The keys are read from .env and never printed.
"""

import os
import time
from dataclasses import dataclass, field

import openai

from ask.prompt import REPLY_SCHEMA
from ingest.settings import ENV_FILE, parse_env_text

# An overloaded service can hang. This is how long the user waits before the next one is tried.
TIMEOUT_SECONDS = 20

# When a rate limit ends this soon, waiting is better than using the backup model.
LONGEST_WAIT_SECONDS = 10


class ModelFailed(Exception):
    """No model gave a reply."""


@dataclass
class Provider:
    name: str
    base_url: str
    model: str
    key_name: str
    extra: dict = field(default_factory=dict)  # settings only this provider needs


PROVIDERS = [
    Provider(
        "groq", "https://api.groq.com/openai/v1",
        "openai/gpt-oss-120b", "GROQ_API_KEY",
        # The default limit may cut a reply short. The free plan allows about 8,000 tokens a minute.
        {"max_completion_tokens": 3000},
    ),
    Provider(
        "gemini", "https://generativelanguage.googleapis.com/v1beta/openai/",
        "gemini-3.5-flash-lite", "GEMINI_API_KEY",
    ),
]

# Problems with the service, not with our request, so the other model may still work.
TEMPORARY_ERRORS = (openai.RateLimitError, openai.APIConnectionError, openai.InternalServerError)


def read_key(key_name):
    """The key from the environment or .env, or None."""
    file_values = {}
    if ENV_FILE.exists():
        file_values = parse_env_text(ENV_FILE.read_text(encoding="utf-8"))
    return os.environ.get(key_name) or file_values.get(key_name)


def call_provider(provider, key, messages):
    """Return the text of one reply."""
    # max_retries=0: the package would otherwise repeat calls and use up the free limit.
    client = openai.OpenAI(api_key=key, base_url=provider.base_url, timeout=TIMEOUT_SECONDS, max_retries=0)
    response = client.chat.completions.create(
        model=provider.model,
        messages=messages,
        # With "low", Groq often broke the rules about minimums.
        reasoning_effort="medium",
        response_format={
            "type": "json_schema",
            "json_schema": {"name": "sql_reply", "strict": True, "schema": REPLY_SCHEMA},
        },
        **provider.extra,
    )
    return response.choices[0].message.content or ""


def seconds_to_wait(error):
    """How long the service asks us to wait, or None when it is too long or not stated."""
    try:
        seconds = float(error.response.headers.get("retry-after", ""))
    except ValueError:
        return None
    if 0 <= seconds <= LONGEST_WAIT_SECONDS:
        return seconds
    return None


def call_with_short_wait(provider, key, messages):
    """Like call_provider, but after a rate limit that ends soon it waits and tries once more."""
    try:
        return call_provider(provider, key, messages)
    except openai.RateLimitError as error:
        seconds = seconds_to_wait(error)
        if seconds is None:
            raise
    time.sleep(seconds)
    return call_provider(provider, key, messages)


def ask_model(messages, only=None):
    """Return (reply text, provider name) from the first provider that answers.

    `only` names one provider, for comparing the two. A temporary error moves on
    to the next provider. Any other error, such as a wrong key, stops here so
    that it is noticed instead of hidden by the backup.
    """
    problems = []
    for provider in PROVIDERS:
        if only and provider.name != only:
            continue
        key = read_key(provider.key_name)
        if not key:
            problems.append(f"{provider.name}: {provider.key_name} is not set")
            continue
        try:
            return call_with_short_wait(provider, key, messages), provider.name
        except TEMPORARY_ERRORS as error:
            problems.append(f"{provider.name}: {type(error).__name__}")
        except openai.OpenAIError as error:
            # Some services repeat part of the request in the message, so hide the key.
            message = str(error).replace(key, "***")
            raise ModelFailed(f"{provider.name} refused the request: {message}")
    raise ModelFailed("No model could answer. " + "; ".join(problems))


def make_asker(only=None):
    """Return a function for one question that stays with the model that answered first.

    Without this, a corrected retry would try the unavailable model again.
    """
    provider_name = only

    def ask(messages):
        nonlocal provider_name
        text, provider_name = ask_model(messages, provider_name)
        return text, provider_name

    return ask
