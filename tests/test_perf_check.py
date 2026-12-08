"""Tests for scripts/perf_check.py (no network: fake HTTP and clocks)."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import requests

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("perf_check", SCRIPTS / "perf_check.py")
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)


def rec(code=200, status="answered", total=1000.0, tokens=2000, client_ms=1100.0):
    return {"dataset": "crop", "question": "q", "http_status": code, "status": status,
            "timings_ms": {"open": 1, "gate": 5, "llm": total - 10, "sql": 4, "total": total} if code == 200 else {},
            "client_ms": client_ms, "tokens": tokens, "llm_calls": 1, "request_id": "r"}


def test_perf_questions_are_30_fixed_and_not_from_test_or_heldout(tmp_path):
    qs = pc.perf_questions()
    assert len(qs) == 30 and len(set(qs)) == 30
    assert {d for d, _ in qs} == {"crop", "olist", "ipl", "f1"}
    root = SCRIPTS.parent / "data" / "questions"
    guarded = set()
    for f in root.glob("*.jsonl"):
        for line in f.read_text(encoding="utf-8").splitlines():
            q = json.loads(line) if line.strip() else {}
            if q.get("split") in ("test", "heldout") or f.name == "human_heldout.jsonl":
                guarded.add(q.get("question", "").strip().lower())
    assert not guarded & {q.strip().lower() for _, q in qs}
    dev = tmp_path / "dev.jsonl"
    dev.write_text("\n".join(json.dumps({"id": f"d{i}", "dataset": ds, "question": f"q{i}"})
                             for i, ds in enumerate(["ipl", "crop", "ipl", "f1"])))
    assert pc.perf_questions(dev, n_ipl=1)[:3] == [("crop", "q1"), ("f1", "q3"), ("ipl", "q0")]


def test_describe_and_percentile():
    assert pc.describe([]) == {"n": 0, "p50": None, "p95": None, "max": None, "mean": None}
    d = pc.describe([100.0, 200.0, 300.0, 400.0])
    assert d["n"] == 4 and d["p50"] == 250.0 and d["max"] == 400.0 and d["p95"] == pytest.approx(385.0)


def test_stage_summary_ignores_429_and_errors_counts_them():
    records = [rec(total=1000), rec(total=3000), rec(status="refused", total=20, tokens=None),
               rec(code=429, status=None), rec(code=503, status=None), rec(code=0, status=None)]
    s = pc.stage_summary(records)
    assert s["total"]["n"] == 3 and s["answered_total"]["n"] == 2 and s["refused_total"]["n"] == 1
    c = pc.error_counts(records)
    assert (c["requests"], c["http_200"], c["http_429"], c["http_5xx"], c["other"]) == (6, 3, 1, 1, 1)
    assert (c["answered"], c["refused"]) == (2, 1)
    t = pc.token_summary(records)
    assert t["questions_with_llm"] == 5 and t["sum"] == 10000


class FakeClock:
    def __init__(self):
        self.now = 0.0
        self.slept = []

    def __call__(self):
        return self.now

    def sleep(self, s):
        self.slept.append(s)
        self.now += s


def test_token_pacer_waits_when_the_minute_budget_is_full():
    clock = FakeClock()
    pacer = pc.TokenPacer(5000, clock=clock, sleep=clock.sleep)
    pacer.acquire()                 # first question always goes (estimate 2500)
    pacer.record(2000)
    pacer.acquire()                 # 2500 + 2000 <= 5000
    pacer.record(2000)
    assert clock.slept == []
    clock.now = 10
    pacer.acquire()                 # window holds 4500; 2000 more would exceed 5000 -> wait for the oldest
    assert clock.slept == [50] and pacer.waited_s == 50
    off = pc.TokenPacer(0, clock=clock, sleep=clock.sleep)
    for _ in range(5):
        off.acquire()
    assert clock.slept == [50]


def test_token_pacer_estimate_ignores_refusals():
    pacer = pc.TokenPacer(6000)
    assert pacer.estimate() == pc.FIRST_TOKEN_GUESS
    for t in (None, 1000, 3000):
        pacer.record(t)
    assert pacer.estimate() == 2000


class FakeResponse:
    def __init__(self, code, body):
        self.status_code, self._body = code, body

    def json(self):
        if self._body is None:
            raise ValueError
        return self._body


class FakeHTTP:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def post(self, url, json=None, auth=None, timeout=None):
        self.calls.append((url, json, auth))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_ask_once_reads_timings_tokens_and_errors():
    body = {"status": "answered", "timings_ms": {"total": 900}, "llm_tokens": {"total": 1800, "calls": 1},
            "request_id": "abc"}
    http = FakeHTTP([FakeResponse(200, body), FakeResponse(502, None), requests.ConnectionError("down")])
    t = pc.Target("https://h/api", ("demo", "pw"))
    ticks = iter([0.0, 1.25, 0, 0, 0, 0])
    r = pc.ask_once(t, "crop", "q", http=http, clock=lambda: next(ticks))
    assert (r["http_status"], r["status"], r["tokens"], r["client_ms"]) == (200, "answered", 1800, 1250.0)
    assert http.calls[0] == ("https://h/api/ask", {"dataset": "crop", "question": "q"}, ("demo", "pw"))
    assert pc.ask_once(t, "crop", "q", http=http)["http_status"] == 502
    assert pc.ask_once(t, "crop", "q", http=http)["http_status"] == 0


def test_run_latency_and_load_use_the_pacer_and_every_question():
    asked = []

    def fake_ask(target, dataset, question):
        asked.append(question)
        return rec(tokens=100)

    pacer = pc.TokenPacer(0)
    qs = [("crop", "a"), ("crop", "b")]
    out = pc.run_latency(pc.Target("x"), qs, 2, pacer, ask=fake_ask, progress=lambda s: None)
    assert asked == ["a", "b", "a", "b"] and [r["rep"] for r in out] == [1, 1, 2, 2]
    asked.clear()
    seen = []
    levels = pc.run_load(pc.Target("x"), qs + [("crop", "c")], [1, 2], 2, pacer, ask=fake_ask,
                         progress=lambda s: None, between=lambda n: seen.append(n) or {"n": n})
    assert [lv["clients"] for lv in levels] == [1, 2] and seen == [1, 2] and levels[1]["during"] == {"n": 2}
    assert levels[1]["counts"]["requests"] == 4 and sorted(asked[2:]) == ["a", "a", "b", "c"]
    assert len(pacer.seen) == 10          # 4 latency + 2 + 4 load


def test_target_from_env():
    assert pc.target_from_env("local", {}).api == "http://localhost:8000"
    t = pc.target_from_env("cloud", {"SITE_HOSTNAME": "h.example", "BASIC_AUTH_PASSWORD": "pw"})
    assert t.api == "https://h.example/api" and t.auth == ("demo", "pw")
    with pytest.raises(SystemExit):
        pc.target_from_env("cloud", {})
