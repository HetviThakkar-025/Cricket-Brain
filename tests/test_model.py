"""Tests for choosing a model. The internet is never used."""

import httpx
import openai
import pytest

from ask import model
from ask.model import ModelFailed, ask_model, make_asker

REQUEST = httpx.Request("POST", "https://example.test")


def status_error(kind, status, message="problem"):
    return kind(message, response=httpx.Response(status, request=REQUEST), body=None)


def use_fake_calls(monkeypatch, outcomes, key="secret-key"):
    """outcomes maps a provider name to a reply text or an error to raise."""
    def fake_call(provider, key, messages):
        outcome = outcomes[provider.name]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
    monkeypatch.setattr(model, "call_provider", fake_call)
    monkeypatch.setattr(model, "read_key", lambda name: key)


def test_groq_is_first(monkeypatch):
    use_fake_calls(monkeypatch, {"gemini": "A", "groq": "B"})
    assert ask_model([]) == ("B", "groq")


@pytest.mark.parametrize("error", [
    status_error(openai.RateLimitError, 429),
    status_error(openai.InternalServerError, 503),
    openai.APITimeoutError(REQUEST),
])
def test_gemini_takes_over_when_groq_is_unavailable(monkeypatch, error):
    use_fake_calls(monkeypatch, {"gemini": "A", "groq": error})
    assert ask_model([]) == ("A", "gemini")


def test_wrong_key_is_reported_and_never_shown(monkeypatch):
    error = status_error(openai.AuthenticationError, 401, "bad key secret-key")
    use_fake_calls(monkeypatch, {"gemini": "A", "groq": error})
    with pytest.raises(ModelFailed, match="groq refused") as caught:
        ask_model([])
    assert "secret-key" not in str(caught.value)


def test_one_model_can_be_forced(monkeypatch):
    use_fake_calls(monkeypatch, {"gemini": "A", "groq": "B"})
    assert ask_model([], only="gemini") == ("A", "gemini")


def test_missing_keys_are_named(monkeypatch):
    use_fake_calls(monkeypatch, {}, key=None)
    with pytest.raises(ModelFailed, match="GROQ_API_KEY is not set.*GEMINI_API_KEY is not set"):
        ask_model([])


def test_a_retry_stays_with_the_model_that_answered(monkeypatch):
    outcomes = {"gemini": "A", "groq": status_error(openai.RateLimitError, 429)}
    use_fake_calls(monkeypatch, outcomes)
    ask = make_asker()
    assert ask([]) == ("A", "gemini")
    outcomes["groq"] = "B"  # Groq is back, but this question stays with Gemini
    assert ask([]) == ("A", "gemini")
