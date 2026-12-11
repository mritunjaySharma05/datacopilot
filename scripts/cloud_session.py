"""One cloud test session (Module 7): every "cloud" case of docs/testing/test_cases.csv in one run.

Run it while the instance is started, then stop the instance (docs/testing/CLOUD_SESSION.md):

    infra/start.sh && .venv/bin/python scripts/cloud_session.py; infra/stop.sh

Steps (about 30 minutes, almost all of it the paced Groq questions):
  deploy     deployed image tag = git HEAD; GET /api/health (FT-API-01)
  auth       SEC-A-01 login on every path, SEC-A-02 HTTP -> HTTPS
  tls        SEC-A-03 certificate, TLS versions, weak ciphers
  network    SEC-B-01 security group + port probe, SEC-B-02 S3 public access
  e2e        scripts/e2e_check.py --target cloud (token counts in the log line)
  latency    PERF-02: the 30 fixed questions once, paced under the token budget
  load       PERF-04: 1 / 2 / 3 clients x 5 questions; PERF-05 docker stats after each level
  logs       SEC-I-01 secrets / credentials in the session's logs; PERF-06 tokens per question
  resources  PERF-05 CloudWatch CPUUtilization over the session (last: the 5-minute points lag)

Output: data/results/module7_cloud/<UTC time>/ (gitignored): session.json and summary.md. Secrets,
the AWS account id and the bucket name are replaced before anything is printed or written.
"""
import argparse
import json
import re
import socket
import ssl
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

import requests
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import perf_check  # noqa: E402

REGION = "ap-southeast-2"
STEPS = ("deploy", "auth", "tls", "network", "e2e", "latency", "load", "logs", "resources")
SECRET_KEYS = ("GROQ_API_KEY", "BASIC_AUTH_PASSWORD", "DUCKDNS_TOKEN")
PROBE_PORTS = (22, 80, 443, 3000, 5432, 8000, 8080, 8501)
LOG_GROUPS = ("/datacopilot/api", "/datacopilot/ui", "/datacopilot/caddy")
SECRET_PATTERNS = {                      # names only are reported, never the matching text
    "groq_key": re.compile(r"gsk_[A-Za-z0-9]{20,}"),
    "basic_auth_header": re.compile(r"Basic [A-Za-z0-9+/]{12,}={0,2}"),
    "authorization": re.compile(r"authorization", re.IGNORECASE),
    "bcrypt_hash": re.compile(r"\$2[aby]\$\d\d\$[./A-Za-z0-9]{53}"),
    "aws_access_key": re.compile(r"\b(AKIA|ASIA)[A-Z0-9]{16}\b"),
    "password_word": re.compile(r"password", re.IGNORECASE),
}


# ------------------------------------------------------------------ helpers
def redact(text: str, hidden: dict[str, str]) -> str:
    """Replace every hidden value (secret, account id, bucket) with <name>."""
    for name, value in sorted(hidden.items(), key=lambda kv: -len(kv[1] or "")):
        if value:
            text = text.replace(value, f"<{name}>")
    return text


def aws(*args: str, run: Callable = subprocess.run) -> str:
    """Run an AWS CLI command in the project region; return stdout (raises on failure)."""
    out = run(["aws", *args, "--region", REGION, "--output", "json"], capture_output=True, text=True, check=True)
    return out.stdout


def stack_output(name: str, run: Callable = subprocess.run) -> str:
    """One CloudFormation output of the datacopilot stack."""
    data = json.loads(aws("cloudformation", "describe-stacks", "--stack-name", "datacopilot", run=run))
    outputs = data["Stacks"][0].get("Outputs", [])
    return next((o["OutputValue"] for o in outputs if o["OutputKey"] == name), "")


def ssm_run(instance_id: str, command: str, run: Callable = subprocess.run, sleep: Callable = time.sleep,
            tries: int = 30) -> str:
    """Run a shell command on the instance through SSM and return its stdout."""
    sent = json.loads(aws("ssm", "send-command", "--instance-ids", instance_id, "--document-name",
                          "AWS-RunShellScript", "--comment", "datacopilot module7 cloud session",
                          "--parameters", json.dumps({"commands": [command]}), run=run))
    command_id = sent["Command"]["CommandId"]
    for _ in range(tries):
        sleep(2)
        try:
            inv = json.loads(aws("ssm", "get-command-invocation", "--command-id", command_id,
                                 "--instance-id", instance_id, run=run))
        except subprocess.CalledProcessError:
            continue                                  # InvocationDoesNotExist right after sending
        if inv["Status"] not in ("Pending", "InProgress", "Delayed"):
            return inv.get("StandardOutputContent", "")
    return ""


def image_tags(docker_ps: str) -> dict[str, str]:
    """{'api': tag, 'ui': tag} from `docker ps --format '{{.Image}}'` lines (registry part dropped)."""
    tags = {}
    for line in docker_ps.split():
        m = re.search(r"datacopilot/(api|ui):([\w.-]+)$", line.strip())
        if m:
            tags[m.group(1)] = m.group(2)
    return tags


def parse_docker_stats(text: str) -> list[dict]:
    """Rows of `docker stats --no-stream --format '{{json .}}'`: name, CPU %, memory used / limit, mem %."""
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("{"):
            d = json.loads(line)
            rows.append({"name": d.get("Name"), "cpu": d.get("CPUPerc"), "mem": d.get("MemUsage"),
                         "mem_pct": d.get("MemPerc")})
    return rows


# ------------------------------------------------------------------ checks (each returns a dict)
def check_auth(site: str, user: str, password: str, http=requests) -> dict:
    """SEC-A-01: no login and a wrong login get 401 on every path; the right login gets through."""
    paths = [("GET", ""), ("GET", "api/health"), ("POST", "api/ask"), ("GET", "_stcore/health")]
    rows = []
    for method, path in paths:
        url = site.rstrip("/") + "/" + path
        row = {"path": "/" + path, "method": method}
        for label, auth in (("none", None), ("wrong", (user, password + "-wrong")), ("right", (user, password))):
            kwargs = {"json": {"dataset": "crop", "question": ""}} if method == "POST" else {}
            row[label] = http.request(method, url, auth=auth, timeout=30, allow_redirects=False, **kwargs).status_code
        rows.append(row)
    passed = all(r["none"] == 401 and r["wrong"] == 401 and r["right"] not in (401, 403) and r["right"] < 500
                 for r in rows)
    return {"case": "SEC-A-01", "passed": passed, "rows": rows}


def check_health(api: str, auth: tuple[str, str], http=requests) -> dict:
    """FT-API-01: GET /api/health with the login: 200, status ok, datasets and LLM listed."""
    r = http.get(f"{api}/health", auth=auth, timeout=30)
    body = r.json() if r.status_code == 200 else {}
    passed = r.status_code == 200 and body.get("status") == "ok" and bool(body.get("datasets")) and "llm" in body
    return {"case": "FT-API-01", "passed": passed, "http": r.status_code, "datasets": body.get("datasets"),
            "llm": body.get("llm")}


def check_redirect(host: str, http=requests) -> dict:
    """SEC-A-02: plain HTTP redirects to HTTPS."""
    r = http.get(f"http://{host}/", timeout=30, allow_redirects=False)
    location = r.headers.get("Location", "")
    return {"case": "SEC-A-02", "passed": 300 <= r.status_code < 400 and location.startswith(f"https://{host}"),
            "http": r.status_code, "location": location}


def tls_handshake(host: str, version: ssl.TLSVersion | None = None, ciphers: str | None = None,
                  port: int = 443, timeout: float = 10) -> dict:
    """One TLS handshake; `version` pins min = max. Returns ok, protocol, cipher or the error text."""
    ctx = ssl.create_default_context()
    if version is not None or ciphers:
        ctx.set_ciphers(ciphers or "ALL:@SECLEVEL=0")
    if version is not None:
        ctx.minimum_version = ctx.maximum_version = version
    try:
        with socket.create_connection((host, port), timeout=timeout) as raw, \
                ctx.wrap_socket(raw, server_hostname=host) as tls:
            cert = tls.getpeercert()
            issuer = dict(x[0] for x in cert.get("issuer", ()))
            return {"ok": True, "protocol": tls.version(), "cipher": tls.cipher()[0],
                    "issuer": issuer.get("organizationName"), "not_after": cert.get("notAfter")}
    except (ssl.SSLError, OSError) as err:
        return {"ok": False, "error": str(err)[:160]}


def client_side_failure(error: str) -> bool:
    """True if a failed handshake was refused by our own TLS library, so the server was not tested."""
    return any(s in error for s in ("NO_PROTOCOLS_AVAILABLE", "no protocols available", "NO_CIPHER_MATCH",
                                     "No cipher can be selected"))


def check_tls(host: str, handshake: Callable = tls_handshake) -> dict:
    """SEC-A-03: valid Let's Encrypt certificate; TLS 1.2 / 1.3 accepted; TLS 1.0 / 1.1 and weak ciphers refused."""
    default = handshake(host)
    probes = {"TLSv1.3": handshake(host, ssl.TLSVersion.TLSv1_3), "TLSv1.2": handshake(host, ssl.TLSVersion.TLSv1_2),
              "TLSv1.1": handshake(host, ssl.TLSVersion.TLSv1_1), "TLSv1": handshake(host, ssl.TLSVersion.TLSv1),
              "weak ciphers (TLS 1.2)": handshake(host, ssl.TLSVersion.TLSv1_2,
                                                  "RC4:3DES:DES:NULL:EXPORT:aNULL:eNULL:MD5:@SECLEVEL=0")}
    refused = ("TLSv1.1", "TLSv1", "weak ciphers (TLS 1.2)")
    inconclusive = [k for k in refused if not probes[k]["ok"] and client_side_failure(probes[k]["error"])]
    passed = (default["ok"] and (default.get("issuer") or "").startswith("Let's Encrypt")
              and probes["TLSv1.2"]["ok"] and probes["TLSv1.3"]["ok"] and not any(probes[k]["ok"] for k in refused))
    return {"case": "SEC-A-03", "passed": passed, "default": default, "probes": probes,
            "inconclusive": inconclusive}


def probe_ports(ip: str, ports=PROBE_PORTS, timeout: float = 3) -> dict[int, str]:
    """TCP connect to each port: open / closed (refused) / filtered (timeout)."""
    out = {}
    for port in ports:
        try:
            with socket.create_connection((ip, port), timeout=timeout):
                out[port] = "open"
        except ConnectionRefusedError:
            out[port] = "closed"
        except OSError:
            out[port] = "filtered"
    return out


def check_network(instance_id: str, ip: str, run: Callable = subprocess.run, probe: Callable = probe_ports) -> dict:
    """SEC-B-01: inbound rules allow only 80 / 443; nothing else answers from outside."""
    inst = json.loads(aws("ec2", "describe-instances", "--instance-ids", instance_id, run=run))
    groups = [g["GroupId"] for g in inst["Reservations"][0]["Instances"][0]["SecurityGroups"]]
    sgs = json.loads(aws("ec2", "describe-security-groups", "--group-ids", *groups, run=run))
    rules = [{"from": p.get("FromPort"), "to": p.get("ToPort"), "proto": p.get("IpProtocol"),
              "cidrs": [r["CidrIp"] for r in p.get("IpRanges", [])] + [r["CidrIpv6"] for r in p.get("Ipv6Ranges", [])]}
             for sg in sgs["SecurityGroups"] for p in sg.get("IpPermissions", [])]
    ports = probe(ip)
    open_ports = sorted(p for p, s in ports.items() if s == "open")
    passed = sorted((r["from"], r["to"]) for r in rules) == [(80, 80), (443, 443)] and open_ports == [80, 443]
    return {"case": "SEC-B-01", "passed": passed, "inbound_rules": rules, "ports": ports}


def check_s3(bucket: str, run: Callable = subprocess.run, http=requests) -> dict:
    """SEC-B-02: all four public-access-block settings on; anonymous GET and LIST denied."""
    pab = json.loads(aws("s3api", "get-public-access-block", "--bucket", bucket, run=run))
    settings = pab["PublicAccessBlockConfiguration"]
    base = f"https://{bucket}.s3.{REGION}.amazonaws.com"
    anon = {"get_object": http.get(f"{base}/data/crop_production.csv", timeout=30).status_code,
            "list_bucket": http.get(f"{base}/", timeout=30).status_code,
            "get_config": http.get(f"{base}/config/site.env", timeout=30).status_code}
    return {"case": "SEC-B-02", "passed": all(settings.values()) and all(c == 403 for c in anon.values()),
            "public_access_block": settings, "anonymous_http": anon}


APP_PATHS = ("src", "models", "docker")     # what the images are built from (as in infra/deploy.sh)


def same_app(tag: str, head: str, run: Callable = subprocess.run) -> bool:
    """True if nothing the images are built from changed between commit `tag` and `head`."""
    if tag == head:
        return True
    out = run(["git", "diff", "--quiet", tag, head, "--", *APP_PATHS], cwd=ROOT, capture_output=True)
    return out.returncode == 0


def check_deployed(instance_id: str, head: str, ssm: Callable = ssm_run, same: Callable = same_app) -> dict:
    """The running api / ui images are the current app: tag = HEAD, or no change to src / models / docker since."""
    tags = image_tags(ssm(instance_id, "docker ps --format '{{.Image}}'"))
    passed = set(tags) == {"api", "ui"} and len(set(tags.values())) == 1 and same(tags["api"], head)
    return {"case": "deploy", "passed": passed, "head": head, "running": tags}


def docker_stats(instance_id: str, ssm: Callable = ssm_run) -> dict:
    """PERF-05: per-container CPU / memory now, plus the host's memory (`free -m`)."""
    out = ssm(instance_id, "docker stats --no-stream --format '{{json .}}'; echo ===; free -m")
    stats, _, free = out.partition("===")
    return {"containers": parse_docker_stats(stats), "free_m": free.strip()}


def cpu_utilization(instance_id: str, start: datetime, end: datetime, run: Callable = subprocess.run) -> dict:
    """PERF-05: CloudWatch CPUUtilization (basic monitoring: 5-minute points) over the session."""
    data = json.loads(aws("cloudwatch", "get-metric-statistics", "--namespace", "AWS/EC2", "--metric-name",
                          "CPUUtilization", "--dimensions", f"Name=InstanceId,Value={instance_id}",
                          "--start-time", start.isoformat(), "--end-time", end.isoformat(), "--period", "300",
                          "--statistics", "Average", "Maximum", run=run))
    points = sorted(data.get("Datapoints", []), key=lambda p: p["Timestamp"])
    peak = max((p["Maximum"] for p in points), default=None)
    return {"case": "PERF-05", "passed": peak is not None and peak < 80, "peak_max_pct": peak,
            "points": [{"t": p["Timestamp"], "avg": round(p["Average"], 1), "max": round(p["Maximum"], 1)}
                       for p in points]}


def fetch_logs(group: str, since_ms: int, run: Callable = subprocess.run) -> list[str]:
    """All messages of one log group since `since_ms` (follows nextToken)."""
    messages, token = [], None
    while True:
        args = ["logs", "filter-log-events", "--log-group-name", group, "--start-time", str(since_ms)]
        if token:
            args += ["--next-token", token]
        data = json.loads(aws(*args, run=run))
        messages += [e["message"] for e in data.get("events", [])]
        token = data.get("nextToken")
        if not token:
            return messages


def scan_logs(messages_by_group: dict[str, list[str]], secrets: list[str]) -> dict:
    """SEC-I-01: count secret values and credential patterns per log group (never the text itself)."""
    found = {}
    for group, messages in messages_by_group.items():
        text = "\n".join(messages)
        hits = {name: len(p.findall(text)) for name, p in SECRET_PATTERNS.items()}
        hits["secret_values"] = sum(text.count(s) for s in secrets if s)
        found[group] = {"lines": len(messages), **{k: v for k, v in hits.items() if v}}
    passed = all(set(v) == {"lines"} for v in found.values())
    return {"case": "SEC-I-01", "passed": passed, "groups": found}


def ask_lines(messages: list[str]) -> list[dict]:
    """The JSON `ask` lines of the API log."""
    out = []
    for m in messages:
        try:
            d = json.loads(m)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("event") == "ask":
            out.append(d)
    return out


def token_usage(lines: list[dict]) -> dict:
    """PERF-06: tokens per question from the log line (questions that called the LLM)."""
    used = [d["llm_tokens"] for d in lines if d.get("llm_tokens")]
    totals = [u["total"] for u in used]
    return {"case": "PERF-06", "ask_lines": len(lines), "with_tokens": len(used),
            "prompt_mean": round(sum(u["prompt"] for u in used) / len(used)) if used else None,
            "completion_mean": round(sum(u["completion"] for u in used) / len(used)) if used else None,
            "total": perf_check.describe(totals) if totals else None,
            "passed": bool(used)}


# ------------------------------------------------------------------ steps
def run_e2e(out: Path, run: Callable = subprocess.run) -> dict:
    """scripts/e2e_check.py --target cloud, report written next to the session results."""
    code = run([sys.executable, str(ROOT / "scripts" / "e2e_check.py"), "--target", "cloud", "--out", str(out)],
               cwd=ROOT).returncode
    return {"case": "e2e cloud", "passed": code == 0}


def perf_latency(target: "perf_check.Target", pacer: "perf_check.TokenPacer", say: Callable,
                 run: Callable = perf_check.run_latency) -> dict:
    """PERF-02: the 30 fixed questions once; pass if p95 server total < 5 s (HTTP 200 answers only)."""
    recs = run(target, perf_check.perf_questions(), 1, pacer, progress=say)
    latency = perf_check.stage_summary(recs)
    return {"case": "PERF-02", "passed": (latency["total"]["p95"] or float("inf")) < 5000,
            "counts": perf_check.error_counts(recs), "latency": latency, "tokens": perf_check.token_summary(recs),
            "records": recs}


def perf_load(target: "perf_check.Target", pacer: "perf_check.TokenPacer", say: Callable, between: Callable,
              run: Callable = perf_check.run_load) -> dict:
    """PERF-04: 1 / 2 / 3 clients x 5 questions; pass if no 5xx. `between` samples docker stats (PERF-05)."""
    levels = run(target, perf_check.LOAD_QUESTIONS, [1, 2, 3], 5, pacer, progress=say, between=between)
    return {"case": "PERF-04", "passed": all(lv["counts"]["http_5xx"] == 0 for lv in levels), "levels": levels}


def logs_step(since_ms: int, secrets: list[str], fetch: Callable | None = None) -> list[dict]:
    """SEC-I-01 and PERF-06 from the session's CloudWatch logs."""
    fetch = fetch or fetch_logs
    groups = {g: fetch(g, since_ms) for g in LOG_GROUPS}
    return [scan_logs(groups, secrets), token_usage(ask_lines(groups[LOG_GROUPS[0]]))]


# ------------------------------------------------------------------ report
def summary_markdown(results: dict, started: str, head: str) -> str:
    """Short Markdown summary: one row per case, then the main numbers."""
    lines = [f"# Module 7 cloud session {started} UTC (commit `{head}`)", "", "| Step | Case | Result |", "|---|---|---|"]
    for step, value in results.items():
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict) and "case" in item:
                verdict = "pass" if item.get("passed") else ("error" if item.get("error") else "FAIL")
                lines.append(f"| {step} | {item['case']} | {verdict} |")
    lines += ["", "Details: session.json (same folder)."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(description="Module 7 cloud test session (instance must be running).")
    parser.add_argument("--only", help=f"comma-separated steps (default all: {','.join(STEPS)})")
    parser.add_argument("--tokens-per-min", type=int, default=6000)
    args = parser.parse_args(argv)
    steps = args.only.split(",") if args.only else list(STEPS)
    env = dotenv_values(ROOT / ".env")
    host = env.get("SITE_HOSTNAME")
    user, password = env.get("BASIC_AUTH_USER") or "demo", env.get("BASIC_AUTH_PASSWORD")
    if not host or not password:
        print("Set SITE_HOSTNAME and BASIC_AUTH_PASSWORD in .env", file=sys.stderr)
        return 2
    try:
        account = json.loads(aws("sts", "get-caller-identity"))["Account"]
        instance_id, ip, bucket = stack_output("InstanceId"), stack_output("PublicIp"), stack_output("BucketName")
        state = json.loads(aws("ec2", "describe-instances", "--instance-ids", instance_id))[
            "Reservations"][0]["Instances"][0]["State"]["Name"]
    except subprocess.CalledProcessError:
        print("AWS CLI failed: run 'aws login' and try again.", file=sys.stderr)
        return 2
    if state != "running":
        print(f"Instance is {state}: run infra/start.sh first.", file=sys.stderr)
        return 2
    hidden = {k.lower(): env.get(k) for k in SECRET_KEYS} | {"account-id": account, "bucket": bucket}
    secrets = [env.get(k) for k in SECRET_KEYS if env.get(k)]
    head = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT, capture_output=True,
                          text=True).stdout.strip()
    start = datetime.now(timezone.utc)
    stamp = start.strftime("%Y%m%dT%H%M%SZ")
    out_dir = ROOT / "data" / "results" / "module7_cloud" / stamp
    out_dir.mkdir(parents=True, exist_ok=True)
    site, api, auth = f"https://{host}", f"https://{host}/api", (user, password)
    target = perf_check.Target(api, auth)
    pacer = perf_check.TokenPacer(args.tokens_per_min)
    say = lambda text: print(redact(text, hidden), flush=True)  # noqa: E731

    def save() -> None:
        text = redact(json.dumps(results, indent=1, ensure_ascii=False, default=str), hidden)
        (out_dir / "session.json").write_text(text, encoding="utf-8")
        (out_dir / "summary.md").write_text(redact(summary_markdown(results, stamp, head), hidden), encoding="utf-8")

    actions = {
        "deploy": lambda: [check_deployed(instance_id, head), check_health(api, auth)],
        "auth": lambda: [check_auth(site, user, password), check_redirect(host)],
        "tls": lambda: check_tls(host),
        "network": lambda: [check_network(instance_id, ip), check_s3(bucket)],
        "e2e": lambda: run_e2e(out_dir / "integration_cloud.md"),
        "latency": lambda: perf_latency(target, pacer, say),
        "load": lambda: perf_load(target, pacer, say, lambda _: docker_stats(instance_id)),
        "logs": lambda: logs_step(int((start - timedelta(minutes=1)).timestamp() * 1000), secrets),
        "resources": lambda: cpu_utilization(instance_id, start - timedelta(minutes=5), datetime.now(timezone.utc)),
    }
    results: dict = {"started_utc": stamp, "head": head, "paced_wait_s": 0}
    for step in steps:
        t0 = time.time()
        say(f"== {step}")
        try:
            results[step] = actions[step]()
        except Exception as err:  # noqa: BLE001  record and go on: the instance time is the scarce part
            results[step] = {"case": step, "passed": False, "error": f"{type(err).__name__}: {err}"[:300]}
        results["paced_wait_s"] = round(pacer.waited_s, 1)
        for item in results[step] if isinstance(results[step], list) else [results[step]]:
            say(f"   {item.get('case')}: {'pass' if item.get('passed') else 'FAIL'}"
                f"{'  (' + item['error'] + ')' if item.get('error') else ''}  [{time.time() - t0:.0f} s]")
        save()
    say(f"Saved {out_dir}/summary.md and session.json. Now stop the instance: infra/stop.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
