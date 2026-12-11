"""Tests for the Streamlit UI and its API client (HTTP mocked; no server, no LLM)."""
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests
from streamlit.testing.v1 import AppTest

from datacopilot.ui import client

APP = str(Path(__file__).resolve().parents[1] / "src" / "datacopilot" / "ui" / "app.py")
ANSWER = {"request_id": "abc123", "dataset": "crop", "status": "answered", "sql": "SELECT 2 AS n", "columns": ["n"], "rows": [[2]],
          "row_count": 1, "truncated": False, "error": None,
          "gate": {"answerable": True, "p_answerable": 0.9, "threshold": 0.5},
          "timings_ms": {"llm": 1200.0, "total": 1500.0}, "hints": [],
          "chart": {"type": "metric", "x": None, "y": "n", "orientation": None}, "summary": "n: 2."}
BAR = {**ANSWER, "sql": "SELECT state, SUM(p) AS total FROM t GROUP BY state", "columns": ["state", "total"],
       "rows": [["Punjab", 900.0], ["Kerala", 330.0]], "row_count": 2,
       "chart": {"type": "bar", "x": "state", "y": "total", "orientation": "v"},
       "summary": "Punjab has the highest total (900); Kerala has the lowest (330), across 2 rows.",
       "hints": [{"words": ["kerala"], "value": "Kerala", "rows": 2, "used": True},
                 {"words": ["kerala"], "value": "Kerala State", "rows": 1, "used": False}]}


def response(status=200, body=None, reason="OK"):
    r = MagicMock(status_code=status, reason=reason)
    r.json.return_value = body
    return r


# ---------- client ----------

def test_api_url_from_env(monkeypatch):
    monkeypatch.setenv("API_URL", "http://api:8000/")
    assert client.api_url() == "http://api:8000"
    monkeypatch.delenv("API_URL")
    assert client.api_url() == "http://localhost:8000"


def test_datasets_keeps_available_only(monkeypatch):
    monkeypatch.setattr(client.requests, "get", lambda url, timeout: response(
        body=[{"name": "crop", "available": True}, {"name": "ipl", "available": False}]))
    assert client.datasets("http://x") == ["crop"]


def test_ask_posts_dataset_and_question(monkeypatch):
    post = MagicMock(return_value=response(body=ANSWER))
    monkeypatch.setattr(client.requests, "post", post)
    assert client.ask("crop", "q?", "http://x") == ANSWER
    assert post.call_args.args[0] == "http://x/ask"
    assert post.call_args.kwargs["json"] == {"dataset": "crop", "question": "q?"}


@pytest.mark.parametrize("resp, message", [
    (response(429, {"detail": "Groq rate limit reached (HTTP 429). Try again in 7 s."}, "Too Many Requests"),
     "HTTP 429: Groq rate limit reached"),
    (response(422, {"detail": [{"msg": "String should have at least 1 character"}]}), "at least 1 character"),
])
def test_ask_error_details(monkeypatch, resp, message):
    monkeypatch.setattr(client.requests, "post", lambda *a, **k: resp)
    with pytest.raises(client.APIError, match=message):
        client.ask("crop", "q?", "http://x")


def test_unreachable_api(monkeypatch):
    def down(*a, **k):
        raise requests.ConnectionError("refused")
    monkeypatch.setattr(client.requests, "get", down)
    with pytest.raises(client.APIError, match="Cannot reach the API"):
        client.health("http://x")


# ---------- Streamlit app ----------

@pytest.fixture
def fake_api(monkeypatch):
    calls = []
    monkeypatch.setattr(client, "health", lambda base=None: {"status": "ok",
                                                             "llm": {"provider": "fake", "model": "m"}})
    monkeypatch.setattr(client, "datasets", lambda base=None: ["crop", "ipl"])

    def ask(dataset, question, base=None, timeout=None):
        calls.append((dataset, question))
        return ANSWER
    monkeypatch.setattr(client, "ask", ask)
    return calls


def test_app_renders_and_answers(fake_api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert list(at.segmented_control[0].options) == ["crop", "ipl"] and at.segmented_control[0].value == "crop"
    at.text_area[0].input("How many states?").run()
    at.button[0].click().run()
    assert fake_api == [("crop", "How many states?")]
    assert at.code[0].value == "SELECT 2 AS n"
    assert at.dataframe[0].value.iloc[0, 0] == 2


def test_app_shows_api_error(monkeypatch):
    def down(base=None):
        raise client.APIError("Cannot reach the API at http://localhost:8000 (ConnectionError).")
    monkeypatch.setattr(client, "health", down)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert "Cannot reach the API" in at.error[0].value



def test_app_shows_metric_tile_and_summary(fake_api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_area[0].input("How many?").run()
    at.button[0].click().run()
    assert at.metric[0].label == "n" and at.metric[0].value == "2"
    assert not any("n: 2." in m.value for m in at.markdown)       # no repeated summary line
    assert [t.label for t in at.tabs] == ["Table", "SQL"]          # no chart for one value
    assert len(at.tabs[0].dataframe) == 1 and at.tabs[1].code[0].value == "SELECT 2 AS n"
    assert any("P(answerable) = 0.90" in c.value for e in at.expander if e.label == "Details" for c in e.caption)
    assert not at.get("plotly_chart")


def test_app_draws_bar_chart_summary_and_name_hints(monkeypatch):
    monkeypatch.setattr(client, "health", lambda base=None: {"status": "ok", "llm": {"provider": "fake", "model": "m"}})
    monkeypatch.setattr(client, "datasets", lambda base=None: ["crop"])
    monkeypatch.setattr(client, "ask", lambda dataset, question, base=None, timeout=None: BAR)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_area[0].input("Total per state?").run()
    at.button[0].click().run()
    assert not at.exception
    assert len(at.get("plotly_chart")) == 1                        # table shown directly, not collapsed
    assert [t.label for t in at.tabs] == ["Chart", "Table", "SQL"]
    assert len(at.tabs[0].get("plotly_chart")) == 1 and len(at.tabs[1].dataframe) == 1
    assert sorted(e.label for e in at.expander) == ["Details", "Technical details", "Try an example"]
    assert any("Punjab has the highest total (900)" in m.value for m in at.markdown)
    assert any("Names matched in the data: kerala → Kerala (used); also in data: Kerala State" in c.value
               for c in at.caption)



def test_app_offers_csv_download_of_all_rows(fake_api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_area[0].input("How many?").run()
    at.button[0].click().run()
    buttons = at.get("download_button")
    assert len(buttons) == 2 and "Download CSV" in str(buttons[0].proto.label)   # rounded first (D2)
    assert "Exact values" in str(buttons[1].proto.label)


def test_app_no_download_for_refused_question(monkeypatch):
    refused = {**ANSWER, "status": "refused", "rows": [], "columns": [], "sql": None, "chart": None, "summary": None,
               "message": "This question does not look answerable from the crop data (P(answerable) = 0.05)."}
    monkeypatch.setattr(client, "health", lambda base=None: {"status": "ok", "llm": {"provider": "fake", "model": "m"}})
    monkeypatch.setattr(client, "datasets", lambda base=None: ["crop"])
    monkeypatch.setattr(client, "ask", lambda dataset, question, base=None, timeout=None: refused)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_area[0].input("Delete everything").run()
    at.button[0].click().run()
    assert not at.get("download_button") and "not look answerable" in at.info[0].value


def test_app_says_when_the_row_cap_was_hit(monkeypatch):
    capped = {**ANSWER, "rows": [[i] for i in range(1000)], "row_count": 1000, "truncated": True,
              "chart": {"type": "table", "x": None, "y": None, "orientation": None}, "summary": "1000 rows, 1 columns."}
    monkeypatch.setattr(client, "health", lambda base=None: {"status": "ok", "llm": {"provider": "fake", "model": "m"}})
    monkeypatch.setattr(client, "datasets", lambda base=None: ["crop"])
    monkeypatch.setattr(client, "ask", lambda dataset, question, base=None, timeout=None: capped)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_area[0].input("List everything").run()
    at.button[0].click().run()
    assert any("stopped at 1,000 rows; there are more" in c.value for c in at.caption)


# ---------- Module 8: descriptions (D), example questions (A), refusal card (C) ----------

def _fake_two_datasets(monkeypatch, replies):
    """client fakes with datasets crop and ipl; client.ask returns `replies` in order and records calls."""
    calls = []
    monkeypatch.setattr(client, "health", lambda base=None: {"status": "ok", "llm": {"provider": "fake", "model": "m"}})
    monkeypatch.setattr(client, "datasets", lambda base=None: ["crop", "ipl"])

    def ask(dataset, question, base=None, timeout=None):
        calls.append((dataset, question))
        return replies[min(len(calls), len(replies)) - 1]
    monkeypatch.setattr(client, "ask", ask)
    return calls


def test_dataset_description_follows_the_selected_dataset(monkeypatch):
    _fake_two_datasets(monkeypatch, [ANSWER])
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert any("1997-2015" in c.value for c in at.caption)
    at.segmented_control[0].set_value("ipl").run()
    assert any("2008-2026" in c.value for c in at.caption) and not any("1997-2015" in c.value for c in at.caption)


def test_example_button_fills_the_question_and_ask_uses_it(monkeypatch):
    calls = _fake_two_datasets(monkeypatch, [ANSWER])
    at = AppTest.from_file(APP, default_timeout=30).run()
    example = at.button(key="example_crop_0")
    assert example.label == "Kerala mein kitne districts hain?"
    example.click().run()
    assert at.text_area[0].value == "Kerala mein kitne districts hain?"
    at.button[0].click().run()
    assert calls == [("crop", "Kerala mein kitne districts hain?")]


REFUSED_WITH_SUGGESTION = {
    **ANSWER, "status": "refused", "rows": [], "columns": [], "sql": None, "chart": None, "summary": None,
    "message": "This looks like a question for the ipl dataset. The crop data covers 1997-2015; 2008 is outside that range.",
    "refusal": {"reasons": [{"code": "out_of_range", "text": "...", "words": ["2008"], "did_you_mean": []}],
                "suggestion": {"dataset": "ipl", "p_answerable": 0.93}}}


def test_refusal_card_switches_dataset_and_asks_again(monkeypatch):
    calls = _fake_two_datasets(monkeypatch, [REFUSED_WITH_SUGGESTION, ANSWER])
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_area[0].input("Which team won the IPL in 2008?").run()
    at.button[0].click().run()
    assert "This looks like a question for the ipl dataset" in at.info[0].value
    assert any(c.value.startswith("Why not crop:") for c in at.caption)
    switch = at.button(key="switch_dataset")
    assert switch.label == "Switch to ipl and ask again"
    switch.click().run()
    assert at.segmented_control[0].value == "ipl"
    assert calls == [("crop", "Which team won the IPL in 2008?"), ("ipl", "Which team won the IPL in 2008?")]
    assert at.code[0].value == "SELECT 2 AS n" and not at.info              # the answer replaced the card


def test_refusal_card_without_suggestion_gives_a_tip(monkeypatch):
    refused = {**REFUSED_WITH_SUGGESTION, "message": "DataCopilot only reads data; it can't delete, change or add rows.",
               "refusal": {"reasons": [{"code": "write_request", "text": "x", "words": ["delete"], "did_you_mean": []}],
                           "suggestion": None}}
    _fake_two_datasets(monkeypatch, [refused])
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_area[0].input("Delete all rows").run()
    at.button[0].click().run()
    assert "only reads data" in at.info[0].value
    assert not [b for b in at.button if b.key == "switch_dataset"]
    assert any("rephrase" in c.value for c in at.caption)


def test_changing_dataset_clears_the_old_answer(monkeypatch):
    _fake_two_datasets(monkeypatch, [ANSWER])
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_area[0].input("How many?").run()
    at.button[0].click().run()
    assert at.code
    at.segmented_control[0].set_value("ipl").run()
    assert not at.code and not at.metric


def test_dataset_picker_keeps_a_selection_and_sidebar_has_about(monkeypatch):
    _fake_two_datasets(monkeypatch, [ANSWER])
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.segmented_control[0].set_value(None).run()                 # clicking the selected one again
    assert at.segmented_control[0].value == "crop"
    assert any("LLM writes SQL" in m.value for m in at.sidebar.markdown)
    tech = [e for e in at.sidebar.expander if e.label == "Technical details"]
    assert tech and any("fake / m" in c.value for c in tech[0].caption)
