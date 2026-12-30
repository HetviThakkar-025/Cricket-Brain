"""Tests for the web API with a fake model: no key and no quota needed.

The SQL runs on the loaded database.
"""

import asyncio
import json
import re

import psycopg
import pytest
from fastapi.testclient import TestClient

from api import app as api
from api.cache import AnswerCache
from ask.model import ModelFailed
from stories.flow import StoryResult

INNINGS_SQL = "SELECT count(*) AS innings FROM batting_innings WHERE batter_id = 'PLAYER_1'"


@pytest.fixture(scope="module")
def client():
    # "with" runs the startup step that loads the names.
    with TestClient(api.app) as test_client:
        yield test_client


@pytest.fixture(autouse=True)
def empty_cache(client, monkeypatch):
    api.app.state.answers = AnswerCache(10)
    monkeypatch.setattr(api, "waiting_replies", AnswerCache(10))


@pytest.fixture(autouse=True)
def stories_and_limits_off(client):
    """The same start for every test, whatever this computer's settings are."""
    api.app.state.stories_on = False  # monkeypatch cannot restore values of app.state
    api.app.state.limits_on = False


def use_model(monkeypatch, sql="", typed=None, route="STAT", notes="", error=None):
    """Make every question get this one reply, or this error. Returns the list of calls."""
    names = []
    if typed:
        names = [{"placeholder": "PLAYER_1", "name_in_question": typed, "season": None}]
    text = json.dumps({"route": route, "reason": "", "names": names, "sql": sql, "notes": notes})
    calls = []

    def fake_model(messages):
        calls.append(messages)
        if error:
            raise error
        return text, "fake"

    monkeypatch.setattr(api, "make_asker", lambda: fake_model)
    return calls


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_page_and_its_files_are_served(client):
    page = client.get("/")
    assert page.headers["content-type"].startswith("text/html")
    files = set(re.findall(r'"(/static/[^"]+)"', page.text))
    assert files == {"/static/style.css", "/static/app.js", "/static/ball.svg"}
    for file in files:
        assert client.get(file).status_code == 200


def test_page_credits_cricsheet_with_its_licence(client):
    page = client.get("/").text
    assert 'href="https://cricsheet.org"' in page
    assert 'href="https://opendatacommons.org/licenses/by/1-0/"' in page


def test_page_and_api_agree_on_the_question_length(client):
    assert f'maxlength="{api.MAX_QUESTION_LENGTH}"' in client.get("/").text


def test_answer_has_the_evidence(client, monkeypatch):
    use_model(monkeypatch, INNINGS_SQL, "Kohli", notes="All seasons.")
    response = client.post("/ask", json={"question": "How many innings for Kohli?"})
    reply = response.json()
    assert response.status_code == 200
    assert reply["status"] == "answered"
    assert reply["columns"] == ["innings"]
    assert reply["rows"][0][0] > 200
    assert "batting_innings" in reply["sql"]
    assert reply["notes"] == ["'Kohli' was taken as V Kohli (other players share this name)", "All seasons."]
    assert reply["data_source"] == "Cricsheet"


def test_decimals_and_dates(client, monkeypatch):
    use_model(monkeypatch, "SELECT round(5.25, 2) AS rate, match_date FROM matches WHERE match_id = 335982")
    reply = client.post("/ask", json={"question": "First match?"}).json()
    assert reply["rows"] == [[5.25, "2008-04-18"]]


def test_whole_totals_have_no_decimal_point(client, monkeypatch):
    use_model(monkeypatch, "SELECT sum(runs_total) AS runs FROM balls WHERE match_id = 335982")
    response = client.post("/ask", json={"question": "Runs in the first match?"})
    assert '"rows":[[304]]' in response.text


def test_choice_round_trip(client, monkeypatch):
    use_model(monkeypatch, INNINGS_SQL, "Pandya")
    question = "How many innings for Pandya?"
    first = client.post("/ask", json={"question": question}).json()
    assert first["status"] == "needs_choice"
    assert first["rows"] == []
    options = first["unclear_names"][0]["options"]
    assert [option["name"] for option in options] == ["HH Pandya", "KH Pandya"]
    assert "Krunal Pandya" in options[1]["also_known_as"]

    second = client.post("/ask", json={"question": question, "choices": {"Pandya": options[1]["key"]}}).json()
    assert second["status"] == "answered"
    assert second["notes"] == ["'Pandya' was taken as KH Pandya"]


def pandya_options(client):
    reply = client.post("/ask", json={"question": "How many innings for Pandya?"}).json()
    return reply["unclear_names"][0]["options"]


def test_choice_needs_no_second_model_call(client, monkeypatch):
    calls = use_model(monkeypatch, INNINGS_SQL, "Pandya")
    counts = []
    for option in pandya_options(client):
        body = {"question": "How many innings for Pandya?", "choices": {"Pandya": option["key"]}}
        reply = client.post("/ask", json=body).json()
        assert reply["status"] == "answered"
        assert reply["notes"] == [f"'Pandya' was taken as {option['name']}"]
        counts.append(reply["rows"][0][0])
    assert counts[0] != counts[1]  # each player has their own answer
    assert len(calls) == 1


def test_choice_after_a_restart_asks_the_model_again(client, monkeypatch):
    calls = use_model(monkeypatch, INNINGS_SQL, "Pandya")
    key = pandya_options(client)[0]["key"]
    monkeypatch.setattr(api, "waiting_replies", AnswerCache(10))
    body = {"question": "How many innings for Pandya?", "choices": {"Pandya": key}}
    assert client.post("/ask", json=body).json()["status"] == "answered"
    assert len(calls) == 2


def test_saved_reply_with_bad_sql_is_corrected_by_the_model(client, monkeypatch):
    use_model(monkeypatch, "SELECT oops FROM balls WHERE batter_id = 'PLAYER_1'", "Pandya")
    key = pandya_options(client)[0]["key"]
    calls = use_model(monkeypatch, INNINGS_SQL, "Pandya")
    body = {"question": "How many innings for Pandya?", "choices": {"Pandya": key}}
    reply = client.post("/ask", json=body).json()
    assert reply["status"] == "answered"
    assert reply["attempts"] == 2
    assert len(calls) == 1


def test_repeated_question_needs_no_model(client, monkeypatch):
    calls = use_model(monkeypatch, INNINGS_SQL, "Kohli")
    first = client.post("/ask", json={"question": "How many innings for Kohli?"}).json()
    second = client.post("/ask", json={"question": "how many innings for  kohli?"}).json()
    assert len(calls) == 1
    assert second == first


def test_failed_answer_is_not_saved_and_hides_the_cause(client, monkeypatch):
    calls = use_model(monkeypatch, "DELETE FROM balls")
    for _ in range(2):
        response = client.post("/ask", json={"question": "Delete everything"})
        assert response.json()["status"] == "failed"
        assert "SELECT" not in response.text
    assert len(calls) == 4  # two tries each time


def test_story_with_its_sources(client, monkeypatch):
    use_model(monkeypatch, "SELECT match_id FROM matches WHERE season = 2019 AND stage = 'Final'", route="STORY")
    asked = []

    def tell_story(question, match_ids):
        asked.append(match_ids)
        source = {"chunk_id": "x", "title": "Final", "text": "Over 20: 7 runs."}
        return StoryResult("good", "It cost 7 runs.", [source])

    api.app.state.stories_on = True
    monkeypatch.setattr(api, "make_story_teller", lambda players, on_search_problem: tell_story)
    for _ in range(2):
        reply = client.post("/ask", json={"question": "Describe the 2019 final"}).json()
        assert (reply["status"], reply["story"]) == ("answered", "It cost 7 runs.")
        assert reply["sources"] == [{"title": "Final", "text": "Over 20: 7 runs."}]
        assert "SELECT" in reply["sql"]
        assert reply["rows"] == []  # match ids mean nothing to a visitor
    assert asked == [[1181768]]  # the second reply came from the cache


def test_story_from_a_weaker_search_is_not_saved(client, monkeypatch):
    use_model(monkeypatch, "SELECT match_id FROM matches WHERE season = 2019 AND stage = 'Final'", route="STORY")
    asked = []

    def make_teller(players, on_search_problem):
        def tell_story(question, match_ids):
            asked.append(match_ids)
            on_search_problem("the service is down")
            return StoryResult("good", "It cost 7 runs.", [{"title": "Final", "text": "Over 20: 7 runs."}])
        return tell_story

    api.app.state.stories_on = True
    monkeypatch.setattr(api, "make_story_teller", make_teller)
    for _ in range(2):
        reply = client.post("/ask", json={"question": "Describe the 2019 final"}).json()
        assert reply["status"] == "answered"
    assert len(asked) == 2


def test_story_question_when_switched_off(client, monkeypatch):
    use_model(monkeypatch, route="STORY")
    response = client.post("/ask", json={"question": "Describe the 2019 final"})
    assert response.status_code == 200
    assert response.json()["status"] == "not_supported"


@pytest.mark.parametrize("body", [
    {},
    {"question": "   "},
    {"question": "x" * 301},
    {"question": 5},
    {"question": "ok", "choices": {str(number): "x" for number in range(6)}},
    {"question": "ok", "choices": {"Pandya": "x" * 101}},
])
def test_bad_input_never_reaches_the_model(client, monkeypatch, body):
    calls = use_model(monkeypatch)
    assert client.post("/ask", json=body).status_code == 422
    assert calls == []


def test_longest_question_is_accepted(client, monkeypatch):
    use_model(monkeypatch, route="STORY")
    assert client.post("/ask", json={"question": "x" * 300}).status_code == 200


@pytest.mark.parametrize("error", [
    ModelFailed("groq refused the request: private detail"),
    psycopg.OperationalError("private detail"),
])
def test_service_problem_hides_the_details(client, monkeypatch, error):
    use_model(monkeypatch, error=error)
    response = client.post("/ask", json={"question": "How many sixes?"})
    assert response.status_code == 503
    assert response.json()["status"] == "failed"
    assert "private detail" not in response.text


def test_missing_reader_password_stops_the_server(monkeypatch):
    def no_settings(keys):
        raise SystemExit("Missing database settings: READER_PASSWORD")
    monkeypatch.setattr(api, "load_db_settings", no_settings)

    async def start():
        async with api.prepare(api.app):
            pass

    with pytest.raises(SystemExit, match="READER_PASSWORD"):
        asyncio.run(start())
