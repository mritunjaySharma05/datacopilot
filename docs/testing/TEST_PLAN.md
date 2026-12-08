# DataCopilot test plan (Module 7)

Version 1, 2026-12-08. Background and decisions: `docs/notes/module7_plan.md`. Test cases with results:
[`test_cases.csv`](test_cases.csv). UAT materials: [`uat/`](uat/). Results go to
`docs/results/module7_testing.md` (functional, performance, security, UAT) and
`docs/results/module7_gate_optimization.md`.

## 1. Objectives

1. Supported questions (English and Hinglish, four datasets) are answered correctly, with a chart,
   summary, table, CSV and the SQL that produced them.
2. Unsupported, harmful or injected requests are refused or made harmless; generated SQL can never
   modify data or reach anything outside the loaded tables.
3. The deployed system stays usable under light load within the Groq free plan (8,000 tokens/min,
   1,000 requests/day).
4. Access, secrets and logs are under control.
5. Real users can complete typical tasks without help.

## 2. Scope

| In scope | Out of scope (Module 2 scope lock) |
|---|---|
| Deployed system: Caddy (HTTPS, login), Streamlit UI, FastAPI, pipeline, 4 datasets (Olist, IPL, F1, crop) | User file upload |
| Local Docker (`docker compose`), stub-LLM e2e setup | PostgreSQL connector |
| `infra/` scripts, CloudFormation template | Per-user accounts, rate limiting per user |
| Answerability gate (functional now; optimization in section 8) | BIRD re-runs |

## 3. Approach and environments

| Environment | Used for | Notes |
|---|---|---|
| Unit / integration (`pytest`, offline) | regression on every change | 616 tests (2026-12-08) |
| Local Docker + stub LLM (`docker-compose.e2e.yml`) | error paths, app capacity without Groq | no tokens used |
| Local Docker + Groq | functional manual cases, latency baseline | test-split questions not used |
| Cloud (live URL) | e2e, latency, small load, security from outside, UAT | instance started per session window, stopped afterwards |

Severity for defects: **high** (wrong answer presented as right, data modification, secret exposure,
access without login), **medium** (feature broken with a workaround, misleading message), **low**
(cosmetic). Each defect gets a row in `test_cases.csv` (status `fail`, defect note) and a fix or a
documented decision.

## 4. Existing automated tests (616) by category

| Category | Files | Tests |
|---|---|---|
| Pipeline units: validator, executor, runner, SQL generator, profiler, LLM providers, value lookup, explainer, numfmt, answerability, features | 11 | 241 |
| API / service (FastAPI via TestClient, request log) | 2 | 40 |
| UI (Streamlit AppTest, charts, table view, CSV export) | 4 | 46 |
| Data and question sets (download, prepare, quality, build / check gold answers) | 9 | 143 |
| Evaluation scripts (eval, compare, train, figures, ask CLI) | 11 | 98 |
| Deployment (infra files and bash scripts, Docker files, e2e check script) | 3 | 48 |

Security-relevant automated tests: read-only validator and executor guards; blocked file / table /
system functions and DuckDB lockdown (added 2026-12-08); DuckDB 60 s and SQLite 60 s query timeouts;
SQLite `mode=ro`; CSV formula neutralisation; log lines without secret values; basic auth on every
Caddy route.

## 5. Test scenarios

| ID prefix | Scenario | Cases |
|---|---|---|
| FT-UI | Use the web UI end to end | dataset choice, input limits, each chart type, table, CSV, hints, SQL, error banners |
| FT-API | Call the API directly | health, datasets, ask, error codes, response shape |
| FT-PL | Pipeline behaviour | English / Hinglish per dataset, retry, empty and truncated results |
| FT-CSV | CSV export | Excel / Numbers, encoding, formula cells, exact values |
| FT-GATE | Answerability gate | one refusal per unanswerable type; known false refusals recorded |
| PERF | Latency, load, resources, cost | stage p50 / p95 local and cloud, concurrency, CPU / memory, cost per question |
| SEC | Security | login, network, secrets, SQL and prompt injection, read-only, resource abuse, dependencies, logs |
| UAT | Real users | 8 tasks, SUS, open feedback |

## 6. Test cases

Kept in [`test_cases.csv`](test_cases.csv) with columns `id, area, title, steps, expected, actual,
status, date, environment, notes`. Status values: `not run`, `pass`, `fail`, `blocked`. `actual` is filled
from what was observed, never copied from `expected`.

## 7. Success criteria

| Area | Criterion |
|---|---|
| Functional | all automated tests pass; every manual case has a recorded result; no open high-severity defect |
| Performance | cloud p95 end to end < 5 s for 1 user, excluding Groq rate-limit waits; 0 server errors (5xx) in the load test; EC2 CPU < 80% |
| Security | no secret in git history, images or logs; every injection and file-access attempt refused or harmless; no high / critical dependency vulnerability left without a decision |
| UAT | at least 3 users; task success >= 70%; SUS mean reported (no target with n < 5) |
| Optimization | fewer gate false refusals on the gate dev set without more unanswerable questions answered; test / held-out measured once and reported whatever the result |

## 8. Performance method (PERF)

- Stage timings come from the API log (`timings_ms`: open, gate, llm, sql, total). Groq token counts
  per request will be added to the same log line (decision 2026-12-08) for the cost table.
- Question set for timing: 30 fixed questions from the Module 6 dev set and the demo checklist (never
  the test or held-out split), 3 repetitions locally, 1 in the cloud.
- App capacity: stub LLM, 1 / 2 / 4 / 8 concurrent clients x 20 requests (isolates our code).
- Real load (cloud): 1 / 2 / 3 clients x 5 questions, paced under ~6,000 tokens/min.
- Resources: CloudWatch `CPUUtilization`; memory with `docker stats` in an SSM session.
- Cost: running cost per hour (EC2, IP, disk) / questions per hour; Groq $0 on the free plan, plus a
  what-if at Groq's paid token price.

## 9. Optimization (gate) rules

New gate dev set `data/questions/module7_gate_dev.jsonl` (~80 questions, split `gate_dev`, written
fresh and approved before use); new training questions only in the train split, with provenance. Test
and held-out sets are never used for tuning; before / after is measured once at the end.

## 10. Schedule

| Day | Work |
|---|---|
| D1 (2026-12-08) | Security gaps fixed (DuckDB file access, timeout); this plan, test cases, UAT materials |
| D2 | Functional manual cases (local); token counts in logs; performance script; local performance |
| D3 | Cloud session 1: e2e, cloud performance, security from outside (SEC-A, SEC-B); checklist `CLOUD_SESSION.md`, runner `scripts/cloud_session.py` |
| D3-D5 | Gate dev set (approval), gate optimization on dev |
| D4-D6 | UAT windows (instance running only during each window) |
| D6 | Single before / after gate measurement; reports |
| D7 | Draft final report, presentation package, user guide update |

## 11. Risks

| Risk | Mitigation |
|---|---|
| Groq free-plan limits during load tests and UAT | pace tests; no evaluations on UAT days; retry with backoff in scripts |
| Cloud cost while running (~$0.81/day) | instance runs only during test or UAT windows; `infra/stop.sh` after each |
| Too few UAT users | 3 is the minimum; remote sessions allowed |
| Leakage of test / held-out into tuning | section 9 rules; provenance recorded |
| Let's Encrypt certificate limits | stop / start only, never delete and recreate before Module 8 |
| UAT users' questions in logs | consent line on the task sheet; summaries anonymised |
