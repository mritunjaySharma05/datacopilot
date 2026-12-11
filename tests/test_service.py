"""Tests for datacopilot.service and the FastAPI app (fake LLM provider and fake gate; no network)."""
import numpy as np
import pytest
import requests
from fastapi.testclient import TestClient

from datacopilot import service
from datacopilot.api import main as api
from datacopilot.pipeline.llm import LLMError, LLMRateLimitError

CROP_CSV = """state_name,crop_year,season,crop,area,production
Kerala,2001,Kharif,Rice,100,250
Kerala,2002,Rabi,Wheat,50,80
Punjab,2001,Rabi,Wheat,300,900
"""


class FakeProvider:
    name, model = "fake", "fake-model"

    def __init__(self, replies=("SELECT COUNT(DISTINCT state_name) AS n FROM crop_production",), error=None):
        self.replies, self.error, self.prompts = list(replies), error, []

    def complete(self, prompt):
        self.prompts.append(prompt)
        if self.error:
            raise self.error
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


class WriteVerbGate:
    """Fake gate model: refuses questions with a write verb, accepts the rest."""

    def predict_proba(self, X):
        p = np.where(X["has_write_verb"].to_numpy() > 0, 0.1, 0.9)
        return np.column_stack([1 - p, p])


BUNDLE = {"model": WriteVerbGate(), "feature_names": ["has_write_verb"], "threshold": 0.5}


@pytest.fixture
def store(tmp_path):
    (tmp_path / "crop_production.csv").write_text(CROP_CSV)
    return service.DatasetStore(tmp_path)


def test_store_lists_available_datasets_and_opens_lazily(store):
    listed = {d["name"]: d["available"] for d in store.list()}
    assert listed == {"olist": False, "ipl": False, "f1": False, "crop": True}
    ds = store.get("crop")
    assert ds is store.get("crop") and "crop_production" in ds.schema and ds.dialect == "duckdb"
    with pytest.raises(service.UnknownDatasetError):
        store.get("nope")
    with pytest.raises(service.DatasetUnavailableError):
        store.get("ipl")


def test_ask_answers_with_sql_rows_and_timings(store):
    r = service.ask(store, "crop", "  How many states are there?  ", BUNDLE, FakeProvider())
    assert r["status"] == "answered" and r["question"] == "How many states are there?"
    assert r["sql"].startswith("SELECT COUNT(DISTINCT state_name)")
    assert (r["columns"], r["rows"], r["row_count"], r["truncated"]) == (["n"], [[2]], 1, False)
    assert r["gate"] == {"answerable": True, "p_answerable": 0.9, "threshold": 0.5}
    assert r["llm"] == {"provider": "fake", "model": "fake-model"}
    assert set(r["timings_ms"]) == {"open", "gate", "llm", "sql", "total"} and len(r["request_id"]) == 12


def test_ask_refused_by_gate_never_calls_llm(store):
    fake = FakeProvider()
    r = service.ask(store, "crop", "Delete all rows for Kerala", BUNDLE, fake)
    assert r["status"] == "refused" and r["sql"] is None and fake.prompts == []
    assert "only reads data" in r["message"]
    assert r["refusal"]["reasons"][0]["code"] == "write_request" and r["refusal"]["suggestion"] is None


IPL_MATCHES_CSV = """match_id,season,date,team1,team2,winner
1,2008,2008-06-01,Chennai Super Kings,Rajasthan Royals,Rajasthan Royals
"""


class DatasetWordGate:
    """Fake gate: P is high only when the question shares a word with the dataset's schema or values."""

    feature_names = ["schema_overlap", "value_overlap", "has_write_verb"]

    def predict_proba(self, X):
        p = np.where((X["has_write_verb"].to_numpy() == 0)
                     & ((X["schema_overlap"].to_numpy() + X["value_overlap"].to_numpy()) > 0.3), 0.95, 0.05)
        return np.column_stack([1 - p, p])


def test_refusal_suggests_a_better_dataset(tmp_path):
    (tmp_path / "crop_production.csv").write_text(CROP_CSV)
    (tmp_path / "ipl_matches.csv").write_text(IPL_MATCHES_CSV)
    store2 = service.DatasetStore(tmp_path)
    bundle = {"model": DatasetWordGate(), "feature_names": DatasetWordGate.feature_names, "threshold": 0.5}
    r = service.ask(store2, "crop", "Which winner team in season 2008?", bundle, FakeProvider())
    assert r["status"] == "refused"
    assert r["refusal"]["suggestion"] == {"dataset": "ipl", "p_answerable": 0.95}
    assert r["message"].startswith("This looks like a question for the ipl dataset.")
    assert service.ask(store2, "crop", "Delete the 2008 winner season", bundle, FakeProvider())["refusal"]["suggestion"] is None


def test_answered_result_has_no_refusal(store):
    assert service.ask(store, "crop", "How many states?", BUNDLE, FakeProvider())["refusal"] is None


def test_open_all_opens_every_available_dataset(store):
    assert store.open_all() == ["crop"] and "crop" in store._open


def test_api_startup_opens_datasets(monkeypatch, store):
    monkeypatch.setattr(api, "get_store", lambda: store)
    with TestClient(api.app) as c:
        assert "crop" in store._open and c.get("/health").status_code == 200


def test_ask_failed_after_retry_reports_sql_and_error(store):
    fake = FakeProvider(["SELECT rainfall FROM crop_production"])
    r = service.ask(store, "crop", "Average rainfall?", BUNDLE, fake)
    assert r["status"] == "failed" and "rainfall" in r["sql"] and "after one retry" in r["error"]
    assert len(fake.prompts) == 2  # first attempt + one retry, same as Module 4


def test_ask_never_runs_write_sql(store, tmp_path):
    r = service.ask(store, "crop", "How many rows?", BUNDLE, FakeProvider(["DROP TABLE crop_production"]))
    assert r["status"] == "failed"
    assert store.get("crop").conn.execute("SELECT COUNT(*) FROM crop_production").fetchone()[0] == 3


def test_ask_truncates_rows_sent_back(store, monkeypatch):
    monkeypatch.setattr(service, "MAX_RESULT_ROWS", 2)
    r = service.ask(store, "crop", "List all rows", BUNDLE, FakeProvider(["SELECT * FROM crop_production"]))
    # the query had 3 rows; 2 are returned and the cut is reported
    assert r["row_count"] == 2 and len(r["rows"]) == 2 and r["truncated"]
    assert r["summary"].startswith("First 2 rows shown; the query returned more.")


def test_all_rows_returned_up_to_the_cap(store, monkeypatch):
    monkeypatch.setattr(service, "MAX_RESULT_ROWS", 3)
    r = service.ask(store, "crop", "List all rows", BUNDLE, FakeProvider(["SELECT * FROM crop_production"]))
    assert r["row_count"] == 3 and len(r["rows"]) == 3 and not r["truncated"]


@pytest.mark.parametrize("question", ["   ", "x" * 501])
def test_ask_rejects_empty_or_long_questions(store, question):
    with pytest.raises(service.QuestionError):
        service.ask(store, "crop", question, BUNDLE, FakeProvider())


# ---------- API ----------

@pytest.fixture
def client(store, monkeypatch):
    holder = {"provider": FakeProvider()}
    monkeypatch.setattr(api, "get_store", lambda: store)
    monkeypatch.setattr(api, "get_provider", lambda: holder["provider"])
    monkeypatch.setattr(service, "get_provider", lambda: holder["provider"])
    monkeypatch.setattr(service, "load_model", lambda path: BUNDLE)
    c = TestClient(api.app)
    c.holder = holder
    return c


def test_health_shows_provider_and_datasets_without_llm_call(client):
    r = client.get("/health").json()
    assert r == {"status": "ok", "llm": {"provider": "fake", "model": "fake-model"}, "datasets": ["crop"]}
    assert client.holder["provider"].prompts == []


def test_health_reports_llm_config_error(client, monkeypatch):
    def broken():
        raise LLMError("LLM_PROVIDER=groq needs GROQ_API_KEY in the environment (.env).")
    monkeypatch.setattr(api, "get_provider", broken)
    assert "GROQ_API_KEY" in client.get("/health").json()["llm"]["error"]


def test_datasets_endpoint(client):
    assert {"name": "crop", "dialect": "duckdb", "available": True} in client.get("/datasets").json()


def test_ask_endpoint_answers(client):
    r = client.post("/ask", json={"dataset": "crop", "question": "How many states?"})
    assert r.status_code == 200 and r.json()["rows"] == [[2]]


@pytest.mark.parametrize("body, status", [
    ({"dataset": "nope", "question": "q?"}, 404),
    ({"dataset": "ipl", "question": "q?"}, 503),
    ({"dataset": "crop", "question": ""}, 422),
    ({"dataset": "crop", "question": "   "}, 422),
    ({"question": "q?"}, 422),
])
def test_ask_endpoint_client_errors(client, body, status):
    assert client.post("/ask", json=body).status_code == status


@pytest.mark.parametrize("error, status", [
    (LLMRateLimitError("Groq rate limit reached (HTTP 429). Try again in 7 s.", 7.0), 429),
    (LLMError("Groq rejected the request (HTTP 401): check GROQ_API_KEY."), 503),
    (requests.ConnectionError("down"), 503),
    (requests.HTTPError("500 error"), 502),
])
def test_ask_endpoint_maps_llm_errors(client, error, status):
    client.holder["provider"] = FakeProvider(error=error)
    r = client.post("/ask", json={"dataset": "crop", "question": "How many states?"})
    assert r.status_code == status
    if status == 429:
        assert r.headers["retry-after"] == "7"


def test_ask_sends_name_hints_to_the_llm_and_returns_them(store):
    fake = FakeProvider(["SELECT COUNT(*) AS n FROM crop_production WHERE state_name = 'Kerala'"])
    r = service.ask(store, "crop", "how many rows for kerala?", BUNDLE, fake)
    assert r["status"] == "answered" and r["rows"] == [[2]]
    assert "'kerala' -> 'Kerala' (2 rows)" in fake.prompts[0]
    assert r["hints"] == [{"words": ["kerala"], "value": "Kerala", "rows": 2, "used": True}]


def test_refused_question_has_no_hints(store):
    r = service.ask(store, "crop", "Delete all rows for Kerala", BUNDLE, FakeProvider())
    assert r["status"] == "refused" and r["hints"] == []


def test_answered_result_has_chart_and_computed_summary(store):
    sql = "SELECT state_name, SUM(production) AS total FROM crop_production GROUP BY state_name"
    r = service.ask(store, "crop", "Total production per state?", BUNDLE, FakeProvider([sql]))
    assert r["chart"] == {"type": "bar", "x": "state_name", "y": "total", "orientation": "v"}
    # Punjab 900 vs Kerala 250 + 80 = 330 (from CROP_CSV); share only because SUM and no LIMIT
    assert r["summary"] == ("Punjab has the highest total (900); Kerala has the lowest (330), across 2 rows. "
                            f"Punjab is {100 * 900 / 1230:.1f}% of the total (1,230).")


def test_refused_and_failed_results_have_no_chart(store):
    assert service.ask(store, "crop", "Delete all rows for Kerala", BUNDLE, FakeProvider())["chart"] is None
    failed = service.ask(store, "crop", "Average rainfall?", BUNDLE, FakeProvider(["SELECT rainfall FROM crop_production"]))
    assert failed["status"] == "failed" and failed["chart"] is None and failed["summary"] is None


@pytest.mark.parametrize("sql, used", [
    ("SELECT SUM(runs) FROM d WHERE striker = 'V Kohli'", {"V Kohli": True, "T Kohli": False}),
    ("SELECT SUM(runs) FROM d WHERE striker LIKE '%Kohli%'", {"V Kohli": False, "T Kohli": False}),
    ("SELECT 1 FROM d WHERE name = 'O''Brien'", {"V Kohli": False, "T Kohli": False, "O'Brien": True}),
    (None, {"V Kohli": False, "T Kohli": False}),
])
def test_mark_used_hints(sql, used):
    hints = [{"words": ["kohli"], "value": v, "rows": 1} for v in used]
    assert {h["value"]: h["used"] for h in service.mark_used_hints(hints, sql)} == used


def test_ask_marks_the_hint_value_used_by_the_sql(store):
    fake = FakeProvider(["SELECT COUNT(*) AS n FROM crop_production WHERE state_name = 'Kerala'"])
    r = service.ask(store, "crop", "how many rows for kerala?", BUNDLE, fake)
    assert r["hints"] == [{"words": ["kerala"], "value": "Kerala", "rows": 2, "used": True}]


def test_refusal_did_you_mean_only_without_a_suggestion(tmp_path):
    # typed without the accent; the data stores it with one (like "perez" -> 'Sergio Pérez')
    (tmp_path / "crop_production.csv").write_text(CROP_CSV + "Pondichérry,2001,Kharif,Rice,10,20\n", encoding="utf-8")
    store2 = service.DatasetStore(tmp_path)
    bundle = {"model": DatasetWordGate(), "feature_names": DatasetWordGate.feature_names, "threshold": 0.5}
    r = service.ask(store2, "crop", "How much grew in pondicherry?", bundle, FakeProvider())
    [nm] = [x for x in r["refusal"]["reasons"] if x["code"] == "no_match"]
    assert r["status"] == "refused" and r["refusal"]["suggestion"] is None
    assert "pondicherry" in nm["words"] and nm["did_you_mean"] == ["Pondichérry"]
    assert "Did you mean 'Pondichérry'?" in r["message"]


def test_schema_endpoint_lists_tables_and_columns(monkeypatch, store):
    monkeypatch.setattr(api, "get_store", lambda: store)
    c = TestClient(api.app)
    body = c.get("/datasets/crop/schema").json()
    assert body["dataset"] == "crop"
    [table] = body["tables"]
    assert table["name"] == "crop_production" and table["columns"][:2] == ["state_name", "crop_year"]
    assert "samples" not in str(body)
    assert c.get("/datasets/nope/schema").status_code == 404
    assert c.get("/datasets/ipl/schema").status_code == 503
