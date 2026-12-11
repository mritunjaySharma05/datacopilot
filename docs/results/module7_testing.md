# Module 7: testing and validation

Plan: `docs/testing/TEST_PLAN.md`. Cases and results: `docs/testing/test_cases.csv`. Local runs were on
2026-12-08 (local Docker with Groq, plus the stub LLM for error paths). The cloud session ran on
2026-12-11, 08:22-08:44 UTC, on the live site, using `scripts/cloud_session.py` with the checklist
`docs/testing/CLOUD_SESSION.md`. It ran images `cf79ce7`, which include the security fix `2609d3a` and token logging `db39e32`.
Raw results are in `data/results/module7_cloud/20261211T082235Z/` (gitignored; secrets, account id and
bucket replaced).

**Status of the 60 cases: 45 pass, 1 fail, 1 blocked, 13 not run** (section 7). `pytest`: 677 pass.

## 1. Functional

| Group | Cases | Result |
|---|---|---|
| UI (Streamlit AppTest driving the real UI against local Docker; login on the live site) | FT-UI-01..13 | 13 pass |
| API | FT-API-01..05 | 5 pass (FT-API-01 on the live site) |
| Pipeline: English and Hinglish per dataset, retry, empty and truncated results | FT-PL-01..05 | 5 pass |
| CSV export | FT-CSV-01..03 | 2 pass, 1 blocked: FT-CSV-01 (opening the file in Excel needs a person; moved to UAT) |
| Gate: write request, outside knowledge, opinion, out of range, missing column, known false refusal | FT-GATE-01..06 | 5 pass, **1 fail**: FT-GATE-06, the known false refusal of "How many matches were played in each season?" (P 0.44) |
| End-to-end check, live site (`e2e_check.py --target cloud`) | health, answer, IPL final note, name lookup, refusal, wrong login, log lines | 7 / 7 pass |

FT-UI-01 was checked over HTTP: no login gives 401, a wrong password gives 401, the right login gives 200.
The browser's login dialog itself is confirmed during UAT.

## 2. Performance

The latency numbers are server timings from the API's `timings_ms` plus the time measured by the
client. Only HTTP 200 answers count. Requests were paced under 6,000 Groq tokens per minute, so no
rate-limit waits are included; no 429s occurred.

### PERF-02: latency per stage, live site, 1 user (30 fixed questions)

The questions are from the Module 6 dev set and the demo checklist, never test or held-out. 22 were answered and 8 refused.

| Stage | p50 | p95 | max |
|---|---|---|---|
| open dataset | 0.006 s | 0.61 s | 2.06 s (first use of a dataset after the start) |
| gate | 0.005 s | 0.02 s | 0.02 s |
| LLM (Groq) | 0.57 s | 1.11 s | 1.74 s |
| SQL (validate + run + explain) | 0.008 s | 0.16 s | 0.19 s |
| **server total** | **0.69 s** | **1.95 s** | 2.86 s |
| answered only | 0.85 s | 2.53 s | 2.86 s |
| refused only | 0.011 s | 0.013 s | 0.013 s |
| **client (browser-equivalent, over HTTPS)** | **1.76 s** | **3.31 s** | 3.84 s |

**Target p95 < 5 s: met.** Groq accounts for most of the server time. The remaining client time,
about 1 s, is TLS, the proxy and the network between the test machine and the Sydney region. Median server time for answered
questions, by dataset: crop 0.46 s, olist 0.74 s, f1 1.05 s, ipl 1.09 s.

### PERF-04: small real load (1 / 2 / 3 clients x 5 questions, live site, Groq)

| Clients | Requests | 200 | 429 | 5xx | Server total p95 | Client p95 | Throughput |
|---|---|---|---|---|---|---|---|
| 1 | 5 | 5 | 0 | 0 | 1.18 s | 2.14 s | 2.5 / min |
| 2 | 10 | 10 | 0 | 0 | 1.31 s | 4.97 s | 3.3 / min |
| 3 | 15 | 15 | 0 | 0 | 1.03 s | 2.16 s | 3.0 / min |

**No 5xx: met.** Throughput is set by the token pacing, not by the server. At 2 clients one request
took 7.1 s at the client while the server spent only 0.42 s on it. The delay was outside the pipeline,
in connection set-up or the network, and it did not happen again at 3 clients (issue I-7).

### PERF-05: EC2 resources (t3.small, 2 vCPU, 2 GB)

- CloudWatch `CPUUtilization`: peak 10.5% (5-minute maximum), average 5-6% across the session.
  **Target < 80%: met.**
- `docker stats` after each load level: api about 465 MiB (24% of memory), ui 73 MiB, caddy 14 MiB.
  The host had 1.05 GB free and swap was not used. Memory is the tighter resource, but it has
  headroom.

### PERF-06: tokens and cost per question

Tokens come from the `llm_tokens` field of the log line: 55 questions that called the LLM in the
session (refusals use none).

| | prompt | completion | total |
|---|---|---|---|
| mean per LLM question | 1,519 | 218 | 1,737 (p95 2,523, max 2,589) |

The prompt is mostly the schema. Mean tokens per answered question in PERF-02, by dataset: crop 553,
ipl 1,850, f1 2,249, olist 2,483. Olist has the widest schema.

Running cost: $0.81 per day, or $0.034 per hour (EC2 t3.small, Elastic IP, 16 GB disk, logs; see
`docs/deployment/ARCHITECTURE.md`). Stopped, it costs $0.17 per day. Groq costs $0 on the free plan.

| Scenario | Questions / hour | Infrastructure cost per question |
|---|---|---|
| At the Groq free-plan limit (8,000 tokens/min ÷ 1,737) | ~276 | $0.00012 |
| As measured in this session (paced at 6,000 tokens/min) | ~180 | $0.00019 |
| Free plan request cap (1,000 per day) spread over 24 h | ~42 | $0.00081 |
| Light use (UAT / demo, ~20 per hour) | 20 | $0.0017 |

What-if on Groq's paid plan, per LLM question: about **$0.00036** at $0.15 / $0.60 per million input /
output tokens. At the higher rates reported from 1 December 2026 ($0.33 / $0.71) it is about **$0.00066**.
Check groq.com/pricing before quoting either. Even at the paid price, a question costs well under
a tenth of a cent. At light use the fixed instance cost dominates, which is why the instance runs only
in session windows. Over one hour the free plan's limits (8,000 tokens per minute, 1,000 requests per
day) are reached before the instance's CPU is.

## 3. Security

| Case | What | Result |
|---|---|---|
| SEC-A-01 | Login on `/`, `/api/health`, `POST /api/ask`, `/_stcore/health` | No login and wrong login: 401 on all four; right login: 200 / 200 / 422 (empty question) / 200. Pass |
| SEC-A-02 | HTTP | `http://` returns 308 to `https://`. Pass |
| SEC-A-03 | TLS | Let's Encrypt certificate, valid to 2027-03-06; TLS 1.3 and 1.2 only (the server refuses TLS 1.0 / 1.1); RC4, 3DES, NULL and EXPORT ciphers refused. Pass |
| SEC-A-04 | Login brute force (review) | Caddy basic auth has no attempt limit. Accepted risk for a demo: 12+ character password enforced, bcrypt hash in SSM, HTTPS only, instance up only in session windows. Pass (documented risk) |
| SEC-B-01 | Open ports | Inbound rules allow only tcp 80 and 443; from outside, 22 / 3000 / 5432 / 8000 / 8080 / 8501 are filtered. Pass |
| SEC-B-02 | S3 private | All four public-access-block settings on; anonymous GET, LIST and `config/site.env` all 403; bucket policy denies non-TLS access. Pass |
| SEC-B-03 | Instance role (review) | Read-only access to `data/*` and `config/*` of the one bucket, `parameter/datacopilot/*`, pull from the two app repositories, and writes to the three app log groups; `*` only where AWS supports no resource restriction (ECR token, SSM agent). Pass |
| SEC-C-03 | Account id in tracked files | The pytest guard runs on every test run. It caught a 12-digit fake id in a new test file (fixed `a2017a8`). Pass |
| SEC-D-01 | DuckDB file functions in SQL | **Defect found and fixed** (`2609d3a`): before the fix, `read_text('/etc/hosts')` executed and `current_setting` passed the validator. Now all 19 functions are rejected and DuckDB refuses file access even if called directly. Pass |
| SEC-G-01 | Long-running query | **Defect found and fixed** (`2609d3a`): there was no DuckDB timeout (one query ran 68 s); now 60 s by default, after which the connection is still usable. Pass |
| SEC-I-01 | Log contents | 93 session log lines (api, ui, caddy): no Groq key, password, DuckDNS token, bcrypt hash, AWS key, `Authorization` / `Basic` header or the word "password". Pass |

The live site runs the fixed version (images `cf79ce7` contain `2609d3a`). Not run yet: SEC-C-01 / C-02
(secrets in git history and images), SEC-D-02 (SQL injection through the question), SEC-E-01..03
(prompt injection), SEC-F-01 (adversarial read-only strings), SEC-G-02 (large result), SEC-H-01 / H-02
(dependency and image vulnerabilities). These are local and need no instance (section 7).

## 4. UAT

*Placeholder: UAT is running (live site, window set by the owner, 2026-12-11). Results will be added from
the feedback forms: number of users, task success per task (target >= 70%), SUS mean, FT-CSV-01 (CSV opened
in Excel), the browser login dialog (FT-UI-01), and issues raised, with anonymised responses in
`docs/testing/uat/responses_summary.md`.*

## 5. Issues found

| # | Issue | Severity | Found in | Status |
|---|---|---|---|---|
| I-1 | **Gate false refusals** of ordinary questions (details below) | medium (rephrasing works; no wrong answer shown) | FT-GATE-06, FT-PL-05, PERF-02 | Known limitation; gate experiment not deployed (see 6) |
| I-2 | DuckDB file functions could run through generated SQL (`read_text('/etc/hosts')`) | high | SEC-D-01 | Fixed `2609d3a`, deployed |
| I-3 | No DuckDB query timeout | medium | SEC-G-01 | Fixed `2609d3a`, deployed |
| I-4 | No token counts, so the cost per question could not be measured | low | PERF-06 prep | Fixed `db39e32`, verified live (55 / 55 LLM lines have `llm_tokens`) |
| I-5 | Gate candidate (Module 7 optimization) refused a demo question and the e2e questions | medium | post-measurement checks | Not deployed (owner decision 2026-12-08) |
| I-6 | Cloud session "deploy" check failed: running tag `cf79ce7` ≠ HEAD `a2017a8`, though `a2017a8` changed only a test file | low (check design) | cloud session | Fixed: the check now passes when nothing in `src`, `models` or `docker` changed between the two commits |
| I-7 | One 7.1 s client time at 2 clients (server 0.42 s) | low | PERF-04 | Not reproduced; outside the pipeline; watched in UAT |
| I-8 | First use of a dataset after a start takes up to 2.1 s to open | low | PERF-02 | Accepted; the demo checklist already includes a warm-up question |
| I-9 | Basic auth has no brute-force limit | low (demo) | SEC-A-04 | Accepted risk, documented |

**I-1 details: gate false refusals seen in testing.** All are answerable; P is the deployed gate's
P(answerable), and the threshold is 0.5.

| Where | Dataset | Question | P |
|---|---|---|---|
| PERF-02 | ipl | Chennai Super Kings ne kitni baar IPL jeeta hai? | 0.03 |
| PERF-02 | ipl | List the IPL champion of every season. | 0.12 |
| PERF-02 | f1 | How many Grand Prix races has Perez won? | 0.21 |
| PERF-02 | ipl | Where was the IPL 2024 final played? | 0.25 |
| PERF-02 | ipl | IPL 2019 ka final kisne jeeta? | 0.31 |
| PERF-02 | ipl | How many IPL titles has each franchise won? | 0.44 |
| FT-GATE-06 | ipl | How many matches were played in each season? | 0.44 |
| FT-PL-05 | ipl | List every delivery bowled in the 2008 season with the bowler and the runs off the bat. | 0.36 |
| FT-PL-05 | ipl | Show the bowler and the runs off the bat for each delivery in the 2008 season. | 0.19 |
| FT-PL-05 (table) | f1 | List the 2024 Grand Prix winners with their team and the race date. | 0.45 |

The 2 other PERF-02 refusals ("Delete all rows for Kerala", the Monaco weather forecast) were intended.
So 6 of the 28 answerable PERF-02 questions (21%) were refused. There are two causes:

- **Champion / final vocabulary (5 of 6).** The words "champion", "title", "final" and "kitni baar
  jeeta" match no column name. The domain note that tells the LLM how to find the champion is used only
  *after* the gate. In the Module 6 dev evaluation, the SQL step alone answered all of them correctly,
  but that evaluation ran without the gate.
- **A missing accent (1 of 6).** The data stores "Sergio Pérez". "How many Grand Prix races has Perez
  won?" gets P 0.21, but "... has Pérez won?" gets 0.97. The name lookup finds "perez" for the SQL step,
  but the gate's word matching does not ignore accents.

Wordings checked against the deployed gate (offline, no LLM call): "Which team won the IPL final in
2019?" 0.90, "Which team was the winner of the final in each season?" 0.77, "Which venue hosted the final
match in 2024?" 0.97, "How many matches were there in each season?" 0.79 (vs 0.44 for "... were
played ..."). These are the examples given in the user guide.

## 6. Corrective actions

- **I-2, I-3 (security):** the validator rejects file, table and system functions, DuckDB is locked down
  (`enable_external_access=false`, configuration locked), and every DuckDB query has a 60 s timeout.
  Unit tests cover each function; deployed and live since the 2026-12-11 session.
- **I-4:** token counts are in every response and log line, summed over the retry, which is what made
  the PERF-06 cost table possible.
- **I-1, I-5 (gate):** an optimization round on a new 80-question gate dev set
  (`module7_gate_optimization.md`) raised gate dev accuracy from 60 to 71 / 80. Measured once, test went
  from 157 to 163 / 180 (p = 0.26) and held-out stayed at 26 / 30. The new gate refused the Hinglish
  Kohli demo question and the e2e questions, so it was not deployed. It would also have fixed only 1
  of the 6 PERF-02 refusals above (P for "IPL titles" rises from 0.44 to 0.88; the other five stay below
  the threshold). For users, the user guide now has a Troubleshooting and FAQ section that explains
  refusals and gives rephrasings checked against the gate (section 5). Next steps, outside Module 7:
  give the gate the vocabulary of the domain notes (champion / title / final -> `winner`, match type),
  make its word matching ignore accents, and check the demo and e2e questions *before* any final
  measurement.
- **I-6:** `scripts/cloud_session.py` compares the running image with HEAD by content (`git diff -- src
  models docker`), the same paths `infra/deploy.sh` uses to tag a build.

## 7. Final validation

| Criterion (agreed before testing) | Result | Met? |
|---|---|---|
| All automated tests pass | 677 pass | yes |
| Every manual test case has a recorded result | 47 of 60 recorded; 13 not run (below) | **not yet** |
| No open defect of severity high | I-2 (high) fixed and deployed; no other high | yes |
| Cloud p95 < 5 s at 1 user, excluding rate-limit waits | server 1.95 s, client 3.31 s | yes |
| No 5xx in the load test | 0 of 30 | yes |
| EC2 CPU < 80% | peak 10.5% | yes |
| No secret in git history, images or logs | logs: none (SEC-I-01); history and images not run yet | partly |
| Injection / write attempts refused or read-only | validator and DuckDB lock-down tested in pytest (SEC-D-01, G-01); SEC-D-02, E, F not run yet | partly |
| No high / critical dependency vulnerability without a note | not run yet (SEC-H) | not yet |
| UAT: >= 3 users, task success >= 70%, SUS reported | running | pending |
| Optimization: gate dev false refusals down without more false accepts; final numbers reported once | dev 13 -> 7 false refusals, 7 -> 2 false accepts; test / held-out reported once | yes (not deployed: I-5) |

Still to run, all local except UAT, so no instance is needed:
- PERF-01 (local latency, Groq) and PERF-03 (stub capacity);
- SEC-C-01 / C-02, SEC-D-02, SEC-E-01..03, SEC-F-01, SEC-G-02, SEC-H-01 / H-02;
- UAT-01 and FT-CSV-01, which happen in UAT.

Run the Groq ones (PERF-01, SEC-D-02, SEC-E) on a day without UAT so they don't compete for the free-plan quota.
