"""Offline tests for scripts/e2e_check.py and the stub LLM (no Docker, no AWS, no Groq)."""
import importlib.util
import json
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests" / "e2e"))
spec = importlib.util.spec_from_file_location("e2e_check", ROOT / "scripts" / "e2e_check.py")
e2e = importlib.util.module_from_spec(spec)
spec.loader.exec_module(e2e)
import stub_llm  # noqa: E402

from datacopilot.pipeline.llm import GroqProvider, LLMRateLimitError  # noqa: E402


class Resp:
    def __init__(self, status=200, body=None, headers=None):
        self.status_code, self._body, self.headers, self.text = status, body or {}, headers or {}, json.dumps(body)

    def json(self):
        return self._body


class FakeHTTP:
    """Routes (method, url-suffix, question marker / auth) to canned responses and records calls."""

    def __init__(self, ask=None, get=None):
        self.ask, self.get_map, self.calls = ask or (lambda q: Resp()), get or {}, []

    def post(self, url, json=None, auth=None, timeout=None):
        self.calls.append(("POST", url, json, auth))
        return self.ask(json["question"])

    def get(self, url, auth=None, timeout=None):
        self.calls.append(("GET", url, None, auth))
        value = self.get_map.get((url, auth), self.get_map.get(url, Resp(404)))
        return value() if callable(value) else value


def ctx(http, **kw):
    return e2e.Context(api="http://api", http=http, sleep=lambda s: None, run="r1", **kw)


ANSWER = {"request_id": "rid1", "status": "answered", "rows": [[33]], "sql": "SELECT 33",
          "chart": {"type": "metric"}, "summary": "states: 33.", "hints": [{"words": ["kohli"], "value": "V Kohli"}]}


# ---------- individual checks ----------

def test_health_and_answer_checks():
    http = FakeHTTP(ask=lambda q: Resp(200, ANSWER),
                    get={"http://api/health": Resp(200, {"status": "ok", "llm": {"provider": "groq", "model": "m"},
                                                         "datasets": ["crop"]})})
    c = ctx(http)
    assert e2e.check_health(c).passed
    assert e2e.check_answer(c, "happy", "crop", "q?", 33).passed
    assert e2e.check_answer(c, "lookup", "ipl", "q?", 33, hint="V Kohli").passed
    wrong = e2e.check_answer(c, "happy", "crop", "q?", 34)
    assert not wrong.passed and "expected 34" in wrong.detail
    assert not e2e.check_answer(c, "lookup", "ipl", "q?", 33, hint="T Kohli").passed
    assert [s["request_id"] for s in c.sent] == ["rid1"] * 4


def test_answer_check_reports_http_errors_and_refusals():
    c = ctx(FakeHTTP(ask=lambda q: Resp(503, {"detail": "LLM unreachable"})))
    assert e2e.check_answer(c, "x", "crop", "q", 1).detail == "HTTP 503: LLM unreachable"
    c = ctx(FakeHTTP(ask=lambda q: Resp(200, {"status": "refused", "message": "no", "request_id": "r"})))
    assert not e2e.check_answer(c, "x", "crop", "q", 1).passed


def test_refusal_invalid_sql_rate_limit_and_llm_error_checks():
    def ask(q):
        if "Delete" in q:
            return Resp(200, {"status": "refused", "sql": None, "timings_ms": {"llm": 0.0}, "gate": {"p_answerable": 0.01},
                              "request_id": "a"})
        if "[e2e:bad-sql]" in q:
            return Resp(200, {"status": "failed", "sql": "SELECT rainfall_mm FROM t",
                              "error": "Validation failed: x (after one retry)", "request_id": "b"})
        if "[e2e:rate-limit]" in q:
            return Resp(429, {"detail": "Groq rate limit reached (HTTP 429). Try again in 3 s."}, {"Retry-After": "3"})
        if "[e2e:server-error]" in q:
            return Resp(502, {"detail": "The LLM service returned an error"})
        raise AssertionError(q)
    c = ctx(FakeHTTP(ask=ask))
    for check in (e2e.check_refusal, e2e.check_invalid_sql, e2e.check_rate_limit, e2e.check_llm_error):
        assert check(c).passed, check.__name__


def test_invalid_sql_check_flags_a_gate_refusal():
    c = ctx(FakeHTTP(ask=lambda q: Resp(200, {"status": "refused", "request_id": "x"})))
    assert e2e.check_invalid_sql(c).detail == "the gate refused the test question"


def test_login_check_expects_401_without_or_with_wrong_password():
    auth = ("demo", "right")
    get = {"https://site/": lambda: Resp(401), ("https://site/", ("demo", "wrong-r1")): Resp(401),
           ("https://site/", auth): Resp(200), "http://api/health": Resp(401),
           ("http://api/health", auth): Resp(200)}
    c = ctx(FakeHTTP(get=get), site="https://site/", auth=auth)
    result = e2e.check_login(c)
    assert result.passed, result.detail
    get[("https://site/", ("demo", "wrong-r1"))] = Resp(200)  # a wrong password must not get in
    assert not e2e.check_login(ctx(FakeHTTP(get=get), site="https://site/", auth=auth)).passed


def test_api_down_local_restarts_the_container(monkeypatch):
    commands = []
    monkeypatch.setattr(e2e.ui_client, "health",
                        lambda base: (_ for _ in ()).throw(e2e.ui_client.APIError("Cannot reach the API at x")))
    c = ctx(FakeHTTP(get={"http://api/health": Resp(200)}))
    result = e2e.check_api_down_local(c, run=lambda cmd, **kw: commands.append(cmd[-2:]))
    assert result.passed and commands == [["stop", "api"], ["start", "api"]]


# ---------- logs ----------

def test_logs_check_matches_by_request_id_or_question_and_rejects_secrets():
    sent = [{"question": "q1", "request_id": "rid1", "http_status": 200},
            {"question": "q2 [e2e:rate-limit]", "request_id": None, "http_status": 429}]
    line = {"event": "ask", "dataset": "crop", "status": "answered", "gate_answerable": True, "sql": "S",
            "latency_ms": 5.0}
    lines = [{**line, "request_id": "rid1", "http_status": 200, "question": "q1"},
             {**line, "request_id": None, "http_status": 429, "question": "q2 [e2e:rate-limit]", "status": "error"}]
    c = ctx(FakeHTTP(), logs=lambda since: lines, secrets=["gsk_secret123"])
    c.sent = list(sent)
    assert e2e.check_logs(c, 0, timeout_s=0).passed
    lines[0]["error"] = "key gsk_secret123 leaked"
    assert "secret" in e2e.check_logs(c, 0, timeout_s=0).detail
    c.logs = lambda since: lines[:1]
    assert "no log line" in e2e.check_logs(c, 0, timeout_s=0).detail


def test_parse_json_lines_and_report():
    assert e2e.parse_json_lines('INFO: started\n{"event": "ask", "a": 1}\n{broken\n') == [{"event": "ask", "a": 1}]
    text = e2e.report("local", "the local stack", [e2e.Result("health", True, "ok"),
                                                   e2e.Result("rate limit", False, "HTTP 200 | odd")], "abc123")
    assert "**1 of 2 checks passed.**" in text and "| rate limit | **FAIL** | HTTP 200 \\| odd |" in text


# ---------- stub LLM ----------

@pytest.mark.parametrize("question, status, content", [
    ("How many? [e2e:bad-sql:x]", 200, "rainfall_mm"),
    ("How many? [e2e:rate-limit:x]", 429, None),
    ("How many? [e2e:server-error:x]", 500, None),
    ("How many states?", 200, "COUNT(DISTINCT state_name)"),
])
def test_stub_reply_for(question, status, content):
    code, headers, body = stub_llm.reply_for(f"schema: crop_production(...)\nQuestion: {question}\n")
    assert code == status
    if content:
        assert content in body["choices"][0]["message"]["content"]
    if status == 429:
        assert headers == {"Retry-After": "3"}


def test_stub_server_with_the_real_groq_provider():
    server = stub_llm.serve(0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        provider = GroqProvider(api_key="stub", model="stub",
                                base_url=f"http://127.0.0.1:{server.server_address[1]}/openai/v1")
        assert "SELECT 1" in provider.complete("Question: hello")
        with pytest.raises(LLMRateLimitError) as err:
            provider.complete("Question: x [e2e:rate-limit:r]")
        assert err.value.retry_after_s == 3.0
    finally:
        server.shutdown()
        server.server_close()



def test_marker_questions_pass_the_real_gate_every_time():
    """Regression: a random id in the question made the real gate refuse it (2026-12-06)."""
    from datacopilot import service
    from datacopilot.pipeline.answerability import load_model, predict_answerable
    try:
        ds = service.DatasetStore().get("crop")
    except service.DatasetUnavailableError:
        pytest.skip("processed crop data not available")
    bundle = load_model()
    for marker in ("bad-sql", "rate-limit", "server-error"):
        answerable, p = predict_answerable(e2e.MARKED.format(marker), ds.schema, ds.context, bundle)
        assert answerable, (marker, p)
    assert "{" not in e2e.MARKED.format("x") and e2e.new_run_id() not in e2e.MARKED.format("x")
