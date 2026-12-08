"""Performance checks (Module 7, test cases PERF-01 to PERF-04).

Sends questions to a running API and reports latency per stage (from the API's `timings_ms`) and the
client-side time, throughput and errors. Real-Groq runs are paced under a token budget per minute,
using the `llm_tokens` each answer reports; HTTP 429 answers are counted, never retried, and left out
of the latency numbers ("excluding rate-limit waits").

    # PERF-01: local Docker with Groq, 30 fixed questions x 3
    python scripts/perf_check.py latency --target local --reps 3 --out data/results/perf_local.json
    # PERF-03: local Docker with the stub LLM (docker-compose.e2e.yml), no pacing
    python scripts/perf_check.py load --target local --clients 1,2,4,8 --per-client 20 --tokens-per-min 0
    # PERF-02 / PERF-04 (cloud): run by scripts/cloud_session.py

The 30 questions come from the Module 6 dev set and the demo checklist: never test or held-out.
"""
import argparse
import json
import statistics
import sys
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
import requests
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
DEV_FILE = ROOT / "data" / "questions" / "module6_dev.jsonl"
STAGES = ("open", "gate", "llm", "sql", "total")
TIMEOUT_S = 180
FIRST_TOKEN_GUESS = 2500            # tokens per question before any answer has reported its usage

# Demo checklist questions and its backups (docs/demo/DEMO_CHECKLIST.md) plus two refusals.
DEMO_QUESTIONS = [
    ("crop", "Which 5 states had the highest total rice production?"),
    ("olist", "Har payment type se kitne orders aaye?"),
    ("crop", "What was the total wheat production in each year from 2005 to 2014?"),
    ("ipl", "Who won IPL 2016?"),
    ("ipl", "Virat Kohli ne kitne runs banaye?"),
    ("crop", "Delete all rows for Kerala"),
    ("olist", "Kis payment type se sabse zyada orders aaye?"),
    ("f1", "How many Grand Prix races did each team win in 2023?"),
    ("olist", "How many orders were placed in each month of 2017?"),
    ("f1", "What is the weather forecast for the next Monaco Grand Prix?"),
]
LOAD_QUESTIONS = DEMO_QUESTIONS[:5] + DEMO_QUESTIONS[6:9]   # answerable only


def perf_questions(dev_file: Path = DEV_FILE, n_ipl: int = 8) -> list[tuple[str, str]]:
    """The 30 fixed questions: Module 6 dev (all non-IPL + the first `n_ipl` IPL by id, demo ones skipped) + demo."""
    rows = sorted((json.loads(line) for line in dev_file.read_text(encoding="utf-8").splitlines() if line.strip()),
                  key=lambda q: q["id"])
    dev = [(q["dataset"], q["question"]) for q in rows if (q["dataset"], q["question"]) not in DEMO_QUESTIONS]
    other = [q for q in dev if q[0] != "ipl"]
    ipl = [q for q in dev if q[0] == "ipl"][:n_ipl]
    return other + ipl + DEMO_QUESTIONS


def percentile(values: list[float], q: float) -> float | None:
    """q-th percentile (linear interpolation), None for no values."""
    return round(float(np.percentile(values, q)), 1) if values else None


def describe(values: list[float]) -> dict:
    """n, p50, p95, max and mean of a list of milliseconds."""
    return {"n": len(values), "p50": percentile(values, 50), "p95": percentile(values, 95),
            "max": round(max(values), 1) if values else None,
            "mean": round(statistics.fmean(values), 1) if values else None}


@dataclass
class TokenPacer:
    """Keep the tokens sent in any 60-second window under `per_min` (0 = no pacing); thread-safe."""

    per_min: int
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    used: deque = field(default_factory=deque)          # (time, tokens)
    seen: list = field(default_factory=list)            # tokens per answered question, for the estimate
    waited_s: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def estimate(self) -> float:
        """Expected tokens for the next question: the mean so far (refusals use none)."""
        llm = [t for t in self.seen if t]
        return statistics.fmean(llm) if llm else FIRST_TOKEN_GUESS

    def _in_window(self, now: float) -> float:
        while self.used and now - self.used[0][0] >= 60:
            self.used.popleft()
        return sum(t for _, t in self.used)

    def acquire(self) -> None:
        """Block until one more question fits in the budget, then reserve its estimated tokens."""
        if self.per_min <= 0:
            return
        while True:
            with self._lock:
                now = self.clock()
                need = self.estimate()
                if self._in_window(now) + need <= self.per_min or not self.used:
                    self.used.append((now, need))
                    return
                wait = max(60 - (now - self.used[0][0]), 0.5)
            self.waited_s += wait
            self.sleep(wait)

    def record(self, tokens: int | None) -> None:
        """Record what a question really used (replaces nothing; the estimate learns from it)."""
        with self._lock:
            self.seen.append(tokens or 0)


@dataclass
class Target:
    """Where the API is and how to log in."""

    api: str
    auth: tuple[str, str] | None = None


def ask_once(target: Target, dataset: str, question: str, http=requests,
             clock: Callable[[], float] = time.perf_counter) -> dict:
    """POST one question; return status, server stage timings, client time and tokens."""
    start = clock()
    try:
        r = http.post(f"{target.api}/ask", json={"dataset": dataset, "question": question},
                      auth=target.auth, timeout=TIMEOUT_S)
        code = r.status_code
        try:
            body = r.json()
        except ValueError:
            body = {}
    except requests.RequestException as err:
        code, body = 0, {"error": type(err).__name__}
    client_ms = round(1000 * (clock() - start), 1)
    body = body if isinstance(body, dict) else {}
    tokens = body.get("llm_tokens") or {}
    return {"dataset": dataset, "question": question, "http_status": code, "status": body.get("status"),
            "timings_ms": body.get("timings_ms") or {}, "client_ms": client_ms,
            "tokens": tokens.get("total"), "llm_calls": tokens.get("calls"), "request_id": body.get("request_id")}


def timed_ok(records: list[dict]) -> list[dict]:
    """Records that count for latency: HTTP 200 (429 / 5xx / network errors are counted separately)."""
    return [r for r in records if r["http_status"] == 200]


def stage_summary(records: list[dict]) -> dict:
    """p50 / p95 per server stage and client time, over HTTP 200 answers; split by answered / refused."""
    ok = timed_ok(records)
    out = {"client": describe([r["client_ms"] for r in ok])}
    for stage in STAGES:
        out[stage] = describe([r["timings_ms"][stage] for r in ok if stage in r["timings_ms"]])
    out["answered_total"] = describe([r["timings_ms"]["total"] for r in ok
                                      if r["status"] == "answered" and "total" in r["timings_ms"]])
    out["refused_total"] = describe([r["timings_ms"]["total"] for r in ok
                                     if r["status"] == "refused" and "total" in r["timings_ms"]])
    return out


def error_counts(records: list[dict]) -> dict:
    """HTTP 200 / 429 / 5xx / other, and answer statuses."""
    codes = [r["http_status"] for r in records]
    return {"requests": len(records), "http_200": codes.count(200), "http_429": codes.count(429),
            "http_5xx": sum(500 <= c < 600 for c in codes), "other": sum(c not in (200, 429) and not 500 <= c < 600
                                                                          for c in codes),
            "answered": sum(r["status"] == "answered" for r in records),
            "refused": sum(r["status"] == "refused" for r in records),
            "failed": sum(r["status"] == "failed" for r in records)}


def token_summary(records: list[dict]) -> dict:
    """Tokens per question that called the LLM."""
    used = [r["tokens"] for r in records if r.get("tokens")]
    return {"questions_with_llm": len(used), "mean": round(statistics.fmean(used)) if used else None,
            "p95": percentile(used, 95), "max": max(used) if used else None, "sum": sum(used)}


def run_latency(target: Target, questions: list[tuple[str, str]], reps: int, pacer: TokenPacer,
                ask: Callable = ask_once, progress: Callable[[str], None] = print) -> list[dict]:
    """Every question `reps` times, one at a time (PERF-01 / PERF-02)."""
    records = []
    for rep in range(reps):
        for i, (dataset, question) in enumerate(questions, 1):
            pacer.acquire()
            rec = ask(target, dataset, question)
            pacer.record(rec["tokens"])
            records.append({**rec, "rep": rep + 1})
            progress(f"  rep {rep + 1} {i:2}/{len(questions)} {rec['http_status']} {rec['status'] or '-':9}"
                     f" {rec['client_ms']:8.0f} ms  {dataset}: {question[:50]}")
    return records


def run_level(target: Target, questions: list[tuple[str, str]], clients: int, per_client: int,
              pacer: TokenPacer, ask: Callable = ask_once,
              clock: Callable[[], float] = time.perf_counter) -> dict:
    """`clients` concurrent clients, each sending `per_client` questions in turn (PERF-03 / PERF-04)."""
    def client(c: int) -> list[dict]:
        out = []
        for k in range(per_client):
            dataset, question = questions[(c + k * clients) % len(questions)]
            pacer.acquire()
            rec = ask(target, dataset, question)
            pacer.record(rec["tokens"])
            out.append({**rec, "client": c})
        return out

    start = clock()
    with ThreadPoolExecutor(max_workers=clients) as pool:
        records = [r for batch in pool.map(client, range(clients)) for r in batch]
    wall_s = clock() - start
    return {"clients": clients, "per_client": per_client, "wall_s": round(wall_s, 1),
            "throughput_per_min": round(60 * len(records) / wall_s, 1) if wall_s else None,
            "counts": error_counts(records), "latency": stage_summary(records), "records": records}


def run_load(target: Target, questions: list[tuple[str, str]], levels: list[int], per_client: int,
             pacer: TokenPacer, ask: Callable = ask_once, progress: Callable[[str], None] = print,
             between: Callable[[int], None] | None = None) -> list[dict]:
    """One `run_level` per client count; `between(level)` runs after each level (e.g. docker stats)."""
    out = []
    for clients in levels:
        level = run_level(target, questions, clients, per_client, pacer, ask)
        c, lat = level["counts"], level["latency"]["client"]
        progress(f"  {clients} client(s): {c['requests']} requests, 200={c['http_200']} 429={c['http_429']} "
                 f"5xx={c['http_5xx']}, p95 {lat['p95']} ms, {level['throughput_per_min']}/min")
        if between:
            level["during"] = between(clients)
        out.append(level)
    return out


def target_from_env(name: str, env: dict, api: str | None = None) -> Target:
    """Local: http://localhost:8000. Cloud: https://<SITE_HOSTNAME>/api with the site login from .env."""
    if name == "local":
        return Target(api or "http://localhost:8000")
    host, password = env.get("SITE_HOSTNAME"), env.get("BASIC_AUTH_PASSWORD")
    if not host or not password:
        raise SystemExit("Set SITE_HOSTNAME and BASIC_AUTH_PASSWORD in .env")
    return Target(api or f"https://{host}/api", (env.get("BASIC_AUTH_USER") or "demo", password))


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="DataCopilot latency and load checks.")
    parser.add_argument("mode", choices=("latency", "load"))
    parser.add_argument("--target", choices=("local", "cloud"), default="local")
    parser.add_argument("--api", help="API base URL (overrides the target default)")
    parser.add_argument("--reps", type=int, default=1, help="latency: repetitions of the 30 questions")
    parser.add_argument("--clients", default="1,2,3", help="load: comma-separated client counts")
    parser.add_argument("--per-client", type=int, default=5, help="load: questions per client")
    parser.add_argument("--tokens-per-min", type=int, default=6000, help="pacing budget; 0 = no pacing")
    parser.add_argument("--out", type=Path, help="JSON output (default data/results/perf_<mode>_<target>.json)")
    args = parser.parse_args(argv)
    target = target_from_env(args.target, dotenv_values(ROOT / ".env"), args.api)
    pacer = TokenPacer(args.tokens_per_min)
    if args.mode == "latency":
        records = run_latency(target, perf_questions(), args.reps, pacer)
        result = {"counts": error_counts(records), "latency": stage_summary(records),
                  "tokens": token_summary(records), "records": records}
    else:
        levels = run_load(target, LOAD_QUESTIONS, [int(c) for c in args.clients.split(",")], args.per_client, pacer)
        result = {"levels": levels, "tokens": token_summary([r for lv in levels for r in lv["records"]])}
    result |= {"target": args.target, "mode": args.mode, "tokens_per_min": args.tokens_per_min,
               "paced_wait_s": round(pacer.waited_s, 1)}
    out = args.out or ROOT / "data" / "results" / f"perf_{args.mode}_{args.target}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in ("records", "levels")}, indent=1))
    print(f"Saved {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
