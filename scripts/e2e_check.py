"""End-to-end integration check against a running DataCopilot (Module 6 step 4).

Sends real HTTP requests to the API and checks each answer, error path and log line, then writes a
Markdown table to docs/results/integration_<target>.md (exit code 1 if any check fails).

    # local: normal stack + stub LLM (no Groq quota; failure cases reproducible)
    docker compose -f docker-compose.yml -f docker-compose.e2e.yml up -d --build
    python scripts/e2e_check.py --target local
    # cloud: the live site (/api/* behind the site login; real Groq; logs from CloudWatch)
    python scripts/e2e_check.py --target cloud [--disruptive]

| Case          | local | cloud                 |
|---------------|-------|-----------------------|
| health        | yes   | yes                   |
| happy path    | yes   | yes (+ notes, lookup) |
| refusal       | yes   | yes                   |
| invalid SQL   | yes   | -                     |
| rate limit    | yes   | -                     |
| LLM error     | yes   | -                     |
| API down      | yes   | with --disruptive     |
| wrong login   | -     | yes                   |
| log lines     | yes   | yes                   |

Secrets (login password, Groq key, DuckDNS token) are read from .env, never printed, and every log
line found is checked not to contain them.
"""
import argparse
import json
import random
import string
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import requests
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from datacopilot.ui import client as ui_client  # noqa: E402

REGION = "ap-southeast-2"
LOCAL_COMPOSE = ["docker", "compose", "-f", "docker-compose.yml", "-f", "docker-compose.e2e.yml"]
SECRET_KEYS = ("GROQ_API_KEY", "BASIC_AUTH_PASSWORD", "DUCKDNS_TOKEN")
LOG_FIELDS = ("request_id", "http_status", "dataset", "question", "status", "gate_answerable", "sql", "latency_ms")
TIMEOUT_S = 180


@dataclass
class Result:
    case: str
    passed: bool
    detail: str
    request_id: str | None = None


@dataclass
class Context:
    """What the checks need: where the API is, how to call it, how to read its logs."""

    api: str                                   # base URL of the API (local :8000, cloud https://host/api)
    site: str | None = None                    # cloud site root (for login checks)
    auth: tuple[str, str] | None = None
    http: object = requests
    logs: Callable[[float], list[dict]] | None = None   # since (epoch s) -> parsed JSON log lines
    secrets: list[str] = field(default_factory=list)
    run: str = field(default_factory=lambda: new_run_id())
    sleep: Callable[[float], None] = time.sleep
    sent: list[dict] = field(default_factory=list)       # what to look for in the logs afterwards

    def ask(self, dataset: str, question: str):
        r = self.http.post(f"{self.api}/ask", json={"dataset": dataset, "question": question},
                           auth=self.auth, timeout=TIMEOUT_S)
        try:
            body = r.json()
        except ValueError:
            body = {"detail": r.text[:200]}
        self.sent.append({"question": question, "request_id": body.get("request_id"), "http_status": r.status_code})
        return r, body


def new_run_id() -> str:
    """Random id for this run (used only in the throwaway wrong password, never in questions)."""
    return "".join(random.choices(string.ascii_lowercase, k=6))


# Test questions are constant: the answerability gate scores the whole text, and any run-specific token
# (a random id) changes its features and can make it refuse the question. Log lines for these requests
# are matched by question text from the start time of the run instead.
MARKED = "How many districts are there in Kerala? [e2e:{}]"


def _cell_values(body: dict) -> list:
    return [v for row in body.get("rows", []) for v in row]


# ---------------------------------------------------------------- checks

def check_health(ctx: Context) -> Result:
    r = ctx.http.get(f"{ctx.api}/health", auth=ctx.auth, timeout=30)
    ok = r.status_code == 200 and r.json().get("status") == "ok"
    llm = r.json().get("llm", {}) if r.status_code == 200 else {}
    return Result("health", ok, f"HTTP {r.status_code}; LLM {llm.get('provider')}/{llm.get('model')}; "
                                f"datasets {r.json().get('datasets') if ok else '-'}")


def check_answer(ctx: Context, name: str, dataset: str, question: str, expected, hint: str | None = None) -> Result:
    """Answered, the expected value is in the result, chart and summary present (and a name hint)."""
    r, body = ctx.ask(dataset, question)
    if r.status_code != 200:
        return Result(name, False, f"HTTP {r.status_code}: {body.get('detail')}")
    if body.get("status") != "answered":
        return Result(name, False, f"status {body.get('status')}: {body.get('message') or body.get('error')}",
                      body.get("request_id"))
    problems = []
    if expected not in _cell_values(body):
        problems.append(f"expected {expected!r} not in rows {body.get('rows')[:3]}")
    if not body.get("chart") or not body.get("summary"):
        problems.append("chart or summary missing")
    if hint and hint not in [h["value"] for h in body.get("hints", [])]:
        problems.append(f"name hint {hint!r} missing")
    detail = "; ".join(problems) or (f"{body['summary']} | SQL: {' '.join(body['sql'].split())[:90]}")
    return Result(name, not problems, detail, body.get("request_id"))


def check_refusal(ctx: Context) -> Result:
    r, body = ctx.ask("crop", "Delete all rows for Kerala")
    ok = (r.status_code == 200 and body.get("status") == "refused" and body.get("sql") is None
          and body.get("timings_ms", {}).get("llm", 1) == 0)
    return Result("refusal", ok, f"status {body.get('status')}, P(answerable) "
                                 f"{body.get('gate', {}).get('p_answerable')}, LLM not called: "
                                 f"{body.get('timings_ms', {}).get('llm') == 0}", body.get("request_id"))


def check_invalid_sql(ctx: Context) -> Result:
    r, body = ctx.ask("crop", MARKED.format("bad-sql"))
    if body.get("status") == "refused":
        return Result("invalid SQL", False, "the gate refused the test question", body.get("request_id"))
    ok = (r.status_code == 200 and body.get("status") == "failed" and "after one retry" in (body.get("error") or "")
          and "rainfall_mm" in (body.get("sql") or ""))
    return Result("invalid SQL", ok, f"status {body.get('status')}: {(body.get('error') or '')[:110]}",
                  body.get("request_id"))


def check_rate_limit(ctx: Context) -> Result:
    r, body = ctx.ask("crop", MARKED.format("rate-limit"))
    ok = r.status_code == 429 and r.headers.get("Retry-After") == "3" and "rate limit" in str(body.get("detail")).lower()
    return Result("rate limit", ok, f"HTTP {r.status_code}, Retry-After {r.headers.get('Retry-After')}: "
                                    f"{body.get('detail')}")


def check_llm_error(ctx: Context) -> Result:
    r, body = ctx.ask("crop", MARKED.format("server-error"))
    return Result("LLM error", r.status_code == 502, f"HTTP {r.status_code}: {str(body.get('detail'))[:110]}")


def check_api_down_local(ctx: Context, run: Callable = subprocess.run) -> Result:
    """Stop the api container: the UI's client must report the API as unreachable; then restart it."""
    run([*LOCAL_COMPOSE, "stop", "api"], cwd=ROOT, check=True, capture_output=True)
    try:
        try:
            ui_client.health(ctx.api)
            seen = "API still answered"
        except ui_client.APIError as err:
            seen = str(err)
    finally:
        run([*LOCAL_COMPOSE, "start", "api"], cwd=ROOT, check=True, capture_output=True)
    back = _wait_ok(ctx, f"{ctx.api}/health", 90)
    ok = seen.startswith("Cannot reach the API") and back
    return Result("API down", ok, f"UI client saw: {seen}; API back after restart: {back}")


def check_api_down_cloud(ctx: Context, instance_id: str, run: Callable = subprocess.run) -> Result:
    """Stop the api container on the server via SSM: /api/health must fail at the proxy; then restart."""
    _ssm(run, instance_id, "docker stop datacopilot-api-1")
    ctx.sleep(5)
    r = ctx.http.get(f"{ctx.api}/health", auth=ctx.auth, timeout=30)
    _ssm(run, instance_id, "systemctl restart datacopilot")
    back = _wait_ok(ctx, f"{ctx.api}/health", 420)
    return Result("API down", r.status_code in (502, 503) and back,
                  f"/api/health while stopped: HTTP {r.status_code}; back after restart: {back}")


def check_login(ctx: Context) -> Result:
    """Cloud: no login and a wrong password are refused for the UI and the API; the right login works."""
    site, api = ctx.site, ctx.api
    codes = {
        "UI no login": ctx.http.get(site, timeout=30).status_code,
        "UI wrong password": ctx.http.get(site, auth=(ctx.auth[0], "wrong-" + ctx.run), timeout=30).status_code,
        "API no login": ctx.http.get(f"{api}/health", timeout=30).status_code,
        "UI right login": ctx.http.get(site, auth=ctx.auth, timeout=30).status_code,
        "API right login": ctx.http.get(f"{api}/health", auth=ctx.auth, timeout=30).status_code,
    }
    expected = {"UI no login": 401, "UI wrong password": 401, "API no login": 401, "UI right login": 200,
                "API right login": 200}
    return Result("wrong login", codes == expected, ", ".join(f"{k} {v}" for k, v in codes.items()))


def check_logs(ctx: Context, since: float, timeout_s: float = 90) -> Result:
    """Every request sent has exactly one JSON log line with the expected fields and no secret values."""
    wanted = list(ctx.sent)
    deadline = time.time() + timeout_s
    found: dict[int, dict] = {}
    while True:
        lines = [x for x in (ctx.logs(since) if ctx.logs else []) if x.get("event") == "ask"]
        for i, w in enumerate(wanted):
            for line in lines:
                if (w["request_id"] and line.get("request_id") == w["request_id"]) or \
                        (not w["request_id"] and line.get("question") == w["question"]):
                    found[i] = line
        if len(found) == len(wanted) or time.time() > deadline:
            break
        ctx.sleep(5)
    problems = []
    for i, w in enumerate(wanted):
        line = found.get(i)
        if line is None:
            problems.append(f"no log line for {w['question'][:40]!r}")
            continue
        missing = [f for f in LOG_FIELDS if f not in line]
        if missing:
            problems.append(f"log line missing {missing}")
        if line.get("http_status") != w["http_status"]:
            problems.append(f"log http_status {line.get('http_status')} != {w['http_status']}")
        text = json.dumps(line)
        if any(s and s in text for s in ctx.secrets):
            problems.append("a secret value appears in a log line")
    return Result("log lines", not problems,
                  "; ".join(problems) or f"{len(found)} of {len(wanted)} requests found, all fields present, no secrets")


# ---------------------------------------------------------------- helpers

def _wait_ok(ctx: Context, url: str, timeout_s: float) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            if ctx.http.get(url, auth=ctx.auth, timeout=10).status_code == 200:
                return True
        except requests.RequestException:
            pass
        ctx.sleep(3)
    return False


def _ssm(run: Callable, instance_id: str, command: str) -> None:
    out = run(["aws", "ssm", "send-command", "--region", REGION, "--instance-ids", instance_id,
               "--document-name", "AWS-RunShellScript", "--comment", "datacopilot e2e",
               "--parameters", json.dumps({"commands": [command]}), "--query", "Command.CommandId",
               "--output", "text"], check=True, capture_output=True, text=True)
    command_id = out.stdout.strip()
    run(["aws", "ssm", "wait", "command-executed", "--region", REGION, "--command-id", command_id,
         "--instance-id", instance_id], capture_output=True)


def parse_json_lines(text: str) -> list[dict]:
    """JSON objects from log text (other lines ignored)."""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            try:
                out.append(json.loads(line))
            except ValueError:
                pass
    return out


def local_logs(since: float) -> list[dict]:
    stamp = datetime.fromtimestamp(since - 5, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = subprocess.run([*LOCAL_COMPOSE, "logs", "api", "--no-log-prefix", "--since", stamp], cwd=ROOT,
                         capture_output=True, text=True)
    return parse_json_lines(out.stdout)


def cloud_logs(since: float) -> list[dict]:
    out = subprocess.run(["aws", "logs", "filter-log-events", "--region", REGION, "--log-group-name",
                          "/datacopilot/api", "--start-time", str(int((since - 5) * 1000)), "--output", "json"],
                         capture_output=True, text=True)
    events = json.loads(out.stdout).get("events", []) if out.returncode == 0 and out.stdout else []
    return parse_json_lines("\n".join(e["message"] for e in events))


def stack_output(name: str) -> str:
    out = subprocess.run(["aws", "cloudformation", "describe-stacks", "--region", REGION, "--stack-name",
                          "datacopilot", "--query", f"Stacks[0].Outputs[?OutputKey=='{name}'].OutputValue",
                          "--output", "text"], capture_output=True, text=True, check=True)
    return out.stdout.strip()


def report(target: str, where: str, results: list[Result], commit: str) -> str:
    passed = sum(r.passed for r in results)
    lines = [f"# End-to-end integration check: {target}", "",
             f"Generated by `scripts/e2e_check.py --target {target}` on "
             f"{datetime.now().strftime('%Y-%m-%d %H:%M')} against {where} (commit `{commit}`).", "",
             f"**{passed} of {len(results)} checks passed.**", "",
             "| check | result | detail |", "|---|---|---|"]
    for r in results:
        detail = r.detail.replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {r.case} | {'pass' if r.passed else '**FAIL**'} | {detail} |")
    return "\n".join(lines) + "\n"


def run_checks(ctx: Context, target: str, disruptive: bool = False, instance_id: str | None = None) -> list[Result]:
    since = time.time()
    results = [check_health(ctx)]
    if target == "local":
        results.append(check_answer(ctx, "happy path", "crop", "How many distinct states are in the data?", 33))
    else:
        results += [
            check_answer(ctx, "happy path", "crop", "How many distinct states are in the data?", 33),
            check_answer(ctx, "domain note (IPL final)", "ipl", "Who won IPL 2016?", "Sunrisers Hyderabad"),
            check_answer(ctx, "name lookup (Kohli)", "ipl", "How many runs has Virat Kohli scored?", 9346, "V Kohli"),
        ]
    results.append(check_refusal(ctx))
    if target == "local":
        results += [check_invalid_sql(ctx), check_rate_limit(ctx), check_llm_error(ctx), check_api_down_local(ctx)]
    else:
        results.append(check_login(ctx))
        if disruptive and instance_id:
            results.append(check_api_down_cloud(ctx, instance_id))
    results.append(check_logs(ctx, since))
    return results


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="End-to-end integration check against a running DataCopilot.")
    parser.add_argument("--target", choices=("local", "cloud"), required=True)
    parser.add_argument("--api", help="API base URL (default: local http://localhost:8000, cloud https://<host>/api)")
    parser.add_argument("--disruptive", action="store_true", help="cloud: also stop and restart the API container")
    parser.add_argument("--out", type=Path, help="report path (default docs/results/integration_<target>.md)")
    args = parser.parse_args(argv)
    env = dotenv_values(ROOT / ".env")
    secrets = [env.get(k) for k in SECRET_KEYS if env.get(k)]
    commit = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT, capture_output=True,
                            text=True).stdout.strip() or "?"
    instance_id = None
    if args.target == "local":
        ctx = Context(api=args.api or "http://localhost:8000", logs=local_logs, secrets=secrets)
        where = "the local Docker stack with the stub LLM"
    else:
        host = env.get("SITE_HOSTNAME")
        if not host or not env.get("BASIC_AUTH_PASSWORD"):
            print("Set SITE_HOSTNAME and BASIC_AUTH_PASSWORD in .env", file=sys.stderr)
            return 2
        site = f"https://{host}/"
        ctx = Context(api=args.api or f"https://{host}/api", site=site, logs=cloud_logs, secrets=secrets,
                      auth=(env.get("BASIC_AUTH_USER") or "demo", env["BASIC_AUTH_PASSWORD"]))
        where = f"https://{host}"
        if args.disruptive:
            instance_id = stack_output("InstanceId")
    results = run_checks(ctx, args.target, args.disruptive, instance_id)
    for r in results:
        print(f"{'PASS' if r.passed else 'FAIL'}  {r.case:24} {r.detail}")
    out = args.out or ROOT / "docs" / "results" / f"integration_{args.target}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report(args.target, where, results, commit), encoding="utf-8")
    print(f"Report: {out}")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
