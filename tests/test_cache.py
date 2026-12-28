"""Tests for the answer cache."""

from api.cache import AnswerCache


def test_returns_what_was_saved():
    cache = AnswerCache(10)
    assert cache.get("Most sixes?", {}) is None
    cache.save("Most sixes?", {}, "reply")
    assert cache.get("Most sixes?", {}) == "reply"


def test_capitals_and_spaces_do_not_matter():
    cache = AnswerCache(10)
    cache.save("Most sixes in 2023?", {}, "reply")
    assert cache.get("  most  SIXES in 2023?", {}) == "reply"
    assert cache.get("Most sixes in 2022?", {}) is None


def test_each_choice_has_its_own_answer():
    cache = AnswerCache(10)
    cache.save("Runs for Pandya?", {"Pandya": "hardik"}, "A")
    assert cache.get("Runs for Pandya?", {"Pandya": "krunal"}) is None
    assert cache.get("Runs for Pandya?", {}) is None
    assert cache.get("Runs for Pandya?", {"Pandya": "hardik"}) == "A"


def test_the_oldest_answer_makes_room():
    cache = AnswerCache(2)
    for question in ("one", "two", "three"):
        cache.save(question, {}, question)
    assert [cache.get(question, {}) for question in ("one", "two", "three")] == [None, "two", "three"]
