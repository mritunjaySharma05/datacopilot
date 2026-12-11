"""Tests for scripts/cloud_session.py (no network, no AWS: fake HTTP, fake CLI runs)."""
import importlib.util
import json
import ssl
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("cloud_session", SCRIPTS / "cloud_session.py")
cs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cs)


class Resp:
    def __init__(self, code, body=None, headers=None):
        self.status_code, self._body, self.headers = code, body, headers or {}

    def json(self):
        return self._body


class FakeRun:
    """Answers `aws ...` calls by the first matching words."""

    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def __call__(self, cmd, **kwargs):
        self.calls.append(cmd)
        for key, value in self.answers.items():
            if all(k in cmd for k in key.split()):
                if isinstance(value, Exception):
                    raise value
                return subprocess.CompletedProcess(cmd, 0, json.dumps(value), "")
        raise AssertionError(f"unexpected command {cmd}")


def test_redact_replaces_longest_first_and_skips_empty():
    hidden = {"account-id": "ACCT-EXAMPLE", "bucket": "datacopilot-ACCT-EXAMPLE-apse2", "groq_api_key": None}
    text = "s3://datacopilot-ACCT-EXAMPLE-apse2/x and ACCT-EXAMPLE"
    assert cs.redact(text, hidden) == "s3://<bucket>/x and <account-id>"


def test_image_tags_and_docker_stats_parsing():
    ps = "1.dkr.ecr.x.amazonaws.com/datacopilot/api:abc123\n1.dkr.ecr.x/datacopilot/ui:abc123\ncaddy:2.11.9\n"
    assert cs.image_tags(ps) == {"api": "abc123", "ui": "abc123"}
    stats = '{"Name":"datacopilot-api-1","CPUPerc":"1.5%","MemUsage":"300MiB / 1.9GiB","MemPerc":"15%"}\nnoise\n'
    assert cs.parse_docker_stats(stats) == [{"name": "datacopilot-api-1", "cpu": "1.5%",
                                            "mem": "300MiB / 1.9GiB", "mem_pct": "15%"}]


class AuthHTTP:
    def __init__(self, leak_path=None):
        self.leak_path, self.calls = leak_path, []

    def request(self, method, url, auth=None, **kwargs):
        self.calls.append((method, url, auth))
        if auth == ("demo", "pw") or (self.leak_path and url.endswith(self.leak_path)):
            return Resp(422 if method == "POST" else 200)
        return Resp(401)


def test_check_auth_needs_401_without_and_with_wrong_login():
    ok = cs.check_auth("https://h", "demo", "pw", http=AuthHTTP())
    assert ok["passed"] and {r["path"] for r in ok["rows"]} == {"/", "/api/health", "/api/ask", "/_stcore/health"}
    assert next(r for r in ok["rows"] if r["path"] == "/api/ask")["right"] == 422     # no Groq call
    leak = cs.check_auth("https://h", "demo", "pw", http=AuthHTTP(leak_path="_stcore/health"))
    assert not leak["passed"]


def test_check_health_and_redirect():
    class H:
        def __init__(self, r):
            self.r = r

        def get(self, *a, **k):
            return self.r
    body = {"status": "ok", "datasets": ["crop"], "llm": {"provider": "groq"}}
    assert cs.check_health("https://h/api", ("u", "p"), http=H(Resp(200, body)))["passed"]
    assert not cs.check_health("https://h/api", ("u", "p"), http=H(Resp(401)))["passed"]
    assert cs.check_redirect("h.org", http=H(Resp(308, headers={"Location": "https://h.org/"})))["passed"]
    assert not cs.check_redirect("h.org", http=H(Resp(200)))["passed"]


def test_check_tls_rules():
    good = {"ok": True, "protocol": "TLSv1.3", "issuer": "Let's Encrypt"}
    refused = {"ok": False, "error": "[SSL: TLSV1_ALERT_PROTOCOL_VERSION] tlsv1 alert protocol version"}

    def hs(answers):
        def handshake(host, version=None, ciphers=None):
            if ciphers and "RC4" in ciphers:
                return answers.get("weak", refused)
            return answers.get(version, good) if version else good
        return handshake
    assert cs.check_tls("h", hs({ssl.TLSVersion.TLSv1: refused, ssl.TLSVersion.TLSv1_1: refused}))["passed"]
    old = cs.check_tls("h", hs({ssl.TLSVersion.TLSv1: good, ssl.TLSVersion.TLSv1_1: refused}))
    assert not old["passed"]
    local = {"ok": False, "error": "[SSL: NO_PROTOCOLS_AVAILABLE] no protocols available"}
    r = cs.check_tls("h", hs({ssl.TLSVersion.TLSv1: local, ssl.TLSVersion.TLSv1_1: refused}))
    assert r["inconclusive"] == ["TLSv1"]
    assert cs.client_side_failure(local["error"]) and not cs.client_side_failure(refused["error"])


def test_check_network_only_80_and_443():
    run = FakeRun({
        "describe-instances": {"Reservations": [{"Instances": [{"SecurityGroups": [{"GroupId": "sg-1"}]}]}]},
        "describe-security-groups": {"SecurityGroups": [{"IpPermissions": [
            {"FromPort": 443, "ToPort": 443, "IpProtocol": "tcp", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]},
            {"FromPort": 80, "ToPort": 80, "IpProtocol": "tcp", "IpRanges": [{"CidrIp": "0.0.0.0/0"}]}]}]}})
    ports = {22: "filtered", 80: "open", 443: "open", 8000: "filtered"}
    r = cs.check_network("i-1", "1.2.3.4", run=run, probe=lambda ip: ports)
    assert r["passed"] and r["inbound_rules"][0]["cidrs"] == ["0.0.0.0/0"]
    assert all(c[-4:] == ["--region", cs.REGION, "--output", "json"] for c in run.calls)
    assert not cs.check_network("i-1", "1.2.3.4", run=run, probe=lambda ip: {**ports, 22: "open"})["passed"]


def test_check_s3_needs_all_blocks_and_403():
    settings = {k: True for k in ("BlockPublicAcls", "IgnorePublicAcls", "BlockPublicPolicy", "RestrictPublicBuckets")}
    run = FakeRun({"get-public-access-block": {"PublicAccessBlockConfiguration": settings}})

    class H:
        def __init__(self, code):
            self.code = code

        def get(self, url, timeout=None):
            return Resp(self.code)
    assert cs.check_s3("b", run=run, http=H(403))["passed"]
    assert not cs.check_s3("b", run=run, http=H(200))["passed"]


def test_check_deployed_compares_tags_with_head():
    ssm = lambda iid, cmd: "reg/datacopilot/api:abc\nreg/datacopilot/ui:abc\ncaddy:2"  # noqa: E731
    assert cs.check_deployed("i-1", "abc", ssm=ssm)["passed"]
    assert not cs.check_deployed("i-1", "def", ssm=ssm, same=lambda tag, head: False)["passed"]
    assert cs.check_deployed("i-1", "def", ssm=ssm, same=lambda tag, head: True)["passed"]   # test-only commits since
    assert not cs.check_deployed("i-1", "abc", ssm=lambda i, c: "reg/datacopilot/api:abc")["passed"]
    mixed = lambda iid, cmd: "reg/datacopilot/api:abc\nreg/datacopilot/ui:old"  # noqa: E731
    assert not cs.check_deployed("i-1", "abc", ssm=mixed)["passed"]


def test_same_app_uses_git_diff_on_app_paths():
    calls = []

    def run(cmd, **kwargs):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0 if cmd[3] == "cf79ce7e343b" else 1)
    assert cs.same_app("x", "x", run=run) and calls == []
    assert cs.same_app("cf79ce7e343b", "a2017a89f8a2", run=run)
    assert calls[0] == ["git", "diff", "--quiet", "cf79ce7e343b", "a2017a89f8a2", "--", "src", "models", "docker"]
    assert not cs.same_app("other", "a2017a89f8a2", run=run)


def test_same_app_on_this_repo_test_only_commit():
    have = subprocess.run(["git", "cat-file", "-e", "cf79ce7e343b^{commit}"], cwd=SCRIPTS.parent).returncode == 0
    if not have:
        pytest.skip("shallow clone: commit cf79ce7 not available")
    assert cs.same_app("cf79ce7e343b", "a2017a89f8a2")      # a2017a8 changed only a test file


def test_ssm_run_waits_for_the_invocation():
    states = iter(["InProgress", "Success"])

    def run(cmd, **kwargs):
        if "send-command" in cmd:
            return subprocess.CompletedProcess(cmd, 0, json.dumps({"Command": {"CommandId": "c1"}}), "")
        return subprocess.CompletedProcess(cmd, 0, json.dumps({"Status": next(states),
                                                               "StandardOutputContent": "hello"}), "")
    assert cs.ssm_run("i-1", "echo hello", run=run, sleep=lambda s: None) == "hello"


def test_cpu_utilization_peak_under_80():
    run = FakeRun({"get-metric-statistics": {"Datapoints": [
        {"Timestamp": "2026-12-09T10:05:00Z", "Average": 12.0, "Maximum": 40.0},
        {"Timestamp": "2026-12-09T10:00:00Z", "Average": 3.0, "Maximum": 5.0}]}})
    t = datetime(2026, 12, 9, tzinfo=timezone.utc)
    r = cs.cpu_utilization("i-1", t, t, run=run)
    assert r["passed"] and r["peak_max_pct"] == 40.0 and r["points"][0]["t"].startswith("2026-12-09T10:00")
    empty = cs.cpu_utilization("i-1", t, t, run=FakeRun({"get-metric-statistics": {"Datapoints": []}}))
    assert not empty["passed"]


def test_fetch_logs_follows_next_token():
    pages = iter([{"events": [{"message": "a"}], "nextToken": "t"}, {"events": [{"message": "b"}]}])

    def run(cmd, **kwargs):
        return subprocess.CompletedProcess(cmd, 0, json.dumps(next(pages)), "")
    assert cs.fetch_logs("/g", 0, run=run) == ["a", "b"]


def test_scan_logs_reports_counts_not_text():
    secret = "super-secret-password-1"
    clean = {"/datacopilot/api": ['{"event": "ask", "question": "How many?"}'], "/datacopilot/ui": []}
    assert cs.scan_logs(clean, [secret])["passed"]
    dirty = {"/datacopilot/api": [f"oops {secret}", "key gsk_" + "a" * 40, "Authorization: Basic ZGVtbzpwYXNzd29yZA=="]}
    r = cs.scan_logs(dirty, [secret])
    hits = r["groups"]["/datacopilot/api"]
    assert not r["passed"] and hits["secret_values"] == 1 and hits["groq_key"] == 1
    assert hits["basic_auth_header"] == 1 and secret not in json.dumps(r)


def test_ask_lines_and_token_usage():
    lines = cs.ask_lines(['{"event": "ask", "llm_tokens": {"prompt": 1000, "completion": 500, "total": 1500}}',
                          '{"event": "ask", "llm_tokens": null}', '{"event": "startup"}', "plain text"])
    assert len(lines) == 2
    u = cs.token_usage(lines)
    assert u["passed"] and (u["with_tokens"], u["prompt_mean"], u["completion_mean"]) == (1, 1000, 500)
    assert u["total"]["p50"] == 1500.0
    assert not cs.token_usage([])["passed"]


def test_steps_wrap_their_parts():
    assert cs.run_e2e(Path("x.md"), run=lambda cmd, cwd=None: subprocess.CompletedProcess(cmd, 0))["passed"]
    rec = {"http_status": 200, "status": "answered", "timings_ms": {"total": 4000.0}, "client_ms": 4100.0,
           "tokens": 1500}
    lat = cs.perf_latency(None, None, print, run=lambda *a, **k: [rec, {**rec, "timings_ms": {"total": 9000.0}}])
    assert lat["case"] == "PERF-02" and not lat["passed"]                  # p95 above 5 s
    level = {"counts": {"http_5xx": 0}}
    assert cs.perf_load(None, None, print, None, run=lambda *a, **k: [level, level])["passed"]
    out = cs.logs_step(0, ["s"], fetch=lambda g, since: ['{"event": "ask", "llm_tokens": null}'])
    assert [r["case"] for r in out] == ["SEC-I-01", "PERF-06"]


def test_summary_markdown_lists_every_case():
    results = {"started_utc": "x", "auth": [{"case": "SEC-A-01", "passed": True}, {"case": "SEC-A-02", "passed": False}],
               "tls": {"case": "SEC-A-03", "passed": False, "error": "boom"}}
    md = cs.summary_markdown(results, "x", "abc")
    assert "| auth | SEC-A-01 | pass |" in md and "| auth | SEC-A-02 | FAIL |" in md and "| tls | SEC-A-03 | error |" in md
