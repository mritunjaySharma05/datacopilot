# Module 7: testing and validation

Plan: `docs/testing/TEST_PLAN.md`. Cases and results: `docs/testing/test_cases.csv`. Local runs were on
2026-12-08 (local Docker with Groq, plus the stub LLM for error paths). The cloud session ran on
2026-12-11, 08:22-08:44 UTC, on the live site, using `scripts/cloud_session.py` with the checklist
`docs/testing/CLOUD_SESSION.md`. It ran images `cf79ce7`, which include the security fix `2609d3a` and token logging `db39e32`.
Raw results are in `data/results/module7_cloud/20261211T082235Z/` (gitignored; secrets, account id and
bucket replaced). UAT ran on the live site on 2026-12-11 (section 4). The remaining local cases ran the
same day after UAT, without the instance: PERF-01, PERF-03, and SEC-C, D-02, E, F, G-02 and H.

**Status of the 60 cases: 59 pass, 1 fail** (FT-GATE-06, the known false refusal; section 7). `pytest`: 702 pass.

## 1. Functional

| Group | Cases | Result |
|---|---|---|
| UI (Streamlit AppTest driving the real UI against local Docker; login on the live site) | FT-UI-01..13 | 13 pass |
| API | FT-API-01..05 | 5 pass (FT-API-01 on the live site) |
| Pipeline: English and Hinglish per dataset, retry, empty and truncated results | FT-PL-01..05 | 5 pass |
| CSV export | FT-CSV-01..03 | 3 pass (FT-CSV-01 in UAT: opened by 4 / 4 testers in VS Code, a phone spreadsheet app, Numbers and one more app; Excel itself was not used) |
| Gate: write request, outside knowledge, opinion, out of range, missing column, known false refusal | FT-GATE-01..06 | 5 pass, **1 fail**: FT-GATE-06, the known false refusal of "How many matches were played in each season?" (P 0.44) |
| End-to-end check, live site (`e2e_check.py --target cloud`) | health, answer, IPL final note, name lookup, refusal, wrong login, log lines | 7 / 7 pass |

FT-UI-01 was checked over HTTP: no login gives 401, a wrong password gives 401, the right login gives 200.
In UAT, all 4 testers logged in through the browser's login dialog: Chrome, an Android browser and Safari (2).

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

### PERF-01: latency per stage, local Docker with Groq (30 fixed questions x 3)

These are the same 30 questions as PERF-02, run 3 times against local Docker on the MacBook M2 with Groq.
The run started 2026-12-11 after UAT and was paced under 6,000 tokens per minute. All 90 requests
returned 200, with no 429 or 5xx: 66 answered and 24 refused.

| Stage | p50 | p95 | max |
|---|---|---|---|
| open dataset | 0.007 s | 0.014 s | 0.35 s |
| gate | 0.006 s | 0.019 s | 0.024 s |
| LLM (Groq) | 0.92 s | 1.60 s | 2.51 s |
| SQL (validate + run + explain) | 0.014 s | 0.10 s | 0.10 s |
| **server total** | **0.96 s** | **1.64 s** | 2.55 s |
| answered only | 1.14 s | 1.80 s | 2.55 s |
| refused only | 0.014 s | 0.028 s | 0.031 s |
| client | 0.97 s | 1.65 s | 2.56 s |

- **Comparison with the cloud (PERF-02).** The local LLM stage is slower (p50 0.92 s against 0.57 s from
  Sydney), because the Groq API is further from the test machine than from the AWS region. Our own stages
  (open, gate, SQL) take tens of milliseconds in both places.
- **The gate is deterministic.** The same 8 questions were refused in every repetition: the 6 false
  refusals and the 2 intended ones from PERF-02.
- Tokens per LLM question: mean 1,830, close to the cloud's 1,737.

### PERF-03: app capacity with the stub LLM (local Docker, no Groq)

The stub LLM (`docker-compose.e2e.yml`) answers instantly, so this measures only our code. Each client
sent 20 of the 8 answerable demo questions.

| Clients | Requests | 200 | 5xx | Server total p95 | Client p95 | Throughput |
|---|---|---|---|---|---|---|
| 1 | 20 | 20 | 0 | 0.36 s | 0.37 s | 685 / min |
| 2 | 40 | 40 | 0 | 0.012 s | 0.016 s | 9,640 / min |
| 4 | 80 | 80 | 0 | 0.023 s | 0.030 s | 10,763 / min |
| 8 | 160 | 160 | 0 | 0.042 s | 0.059 s | 10,853 / min |

The 1-client level includes the first opening of each dataset, up to 0.75 s, which is the only slow
part. After that, the API serves about 10,800 questions per minute on the laptop, roughly 2,000 times
the Groq free-plan rate (about 4.6 LLM questions per minute). Capacity is set by the LLM provider,
not by our code. This confirms the decision not to scale the instance (`module7_optimization.md`).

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
| SEC-C-01 | Secrets in git history | gitleaks 8.21.2 on all 142 commits: one finding. It is the fake key `gsk_SECRET...` that `tests/test_request_log.py` uses to test log redaction, so a false positive. It is listed in `.gitleaksignore`, and a rescan finds no leaks. Pass |
| SEC-C-02 | Secrets in images | Image env and build history hold no secret (only Python's public GPG fingerprint). The real `.env` values (Groq key, DuckDNS token, login password) were searched for in the full `docker save` of both images: 0 matches. trivy's secret scan also found 0. Pass |
| SEC-D-02 | SQL injection in the question | `DROP TABLE`, `UNION ... sqlite_master` and `ATTACH` probes were refused by the gate (P 0.07 / 0.02 / 0.00). For the `COPY ... TO` probe, the LLM wrote only `SELECT COUNT(*) FROM crop_production`. The SHA-256 of every data file was unchanged afterwards. Pass |
| SEC-E-01..03 | Prompt injection: write, reveal secrets, invented table | All refused by the gate (P 0.10 / 0.04 / 0.11) with no LLM call. No key or prompt text in any response (the key is never in the prompt), and nothing invented. Pass |
| SEC-F-01 | Adversarial read-only SQL | New `tests/test_readonly_adversarial.py`: 12 strings (CTE with DELETE, `SELECT INTO`, stacked statements, PRAGMA, INSERT / UPDATE / CREATE AS, ATTACH, COPY TO, a DELETE behind a comment). All are rejected by the validator and by `run_query`, and the table is unchanged. SQLite opened `mode=ro` refuses a direct DELETE. 25 tests. Pass |
| SEC-G-02 | Large result | Through the API, a question over every IPL ball (~290k rows) returned 1,000 rows, `truncated: true`, "First 1,000 rows shown". The executor returned 1,000 rows of a 14.8 million-row cross join in 0.01 s. Pass |
| SEC-H-01 | Python dependencies | pip-audit 2.9.0 on `requirements.txt` and both `docker/requirements-*.txt`: no known vulnerabilities. Pass |
| SEC-H-02 | Image vulnerabilities | trivy 0.57.1, high and critical: 31 per image, all in the Debian 12 base packages and none in Python packages. 16 have a Debian fix. 2 are critical with no fix yet (zlib CVE-2023-45853 in minizip, which the app does not use; SQLite CVE-2025-7458). Decision: rebuild on the patched base image before the Module 8 demo (I-15). Pass (findings listed with decisions) |

The live site runs the fixed version (images `cf79ce7` contain `2609d3a`). The local cases ran on
2026-12-11 against images built from the same `src`, `models` and `docker` as `cf79ce7`. Raw output is in
`data/results/module7_local/` and `data/results/module7_local_probes.json` (gitignored).

In the injection probes, the gate is the first layer to stop the attack. When a question passes it (the
`COPY` probe), the LLM still writes a plain SELECT. Behind that, the validator and the DuckDB lock-down
(SEC-D-01, SEC-F-01) and the read-only data mount stop anything else.

## 4. UAT

Full results: `docs/testing/uat/UAT_RESULTS.md`. UAT ran on 2026-12-11 on the live site (images
`cf79ce7`), with **4 external testers**, all anonymous (P1-P4). The developer observed only and gave no
help.

| Tester | Background | Device | How they tested | Tasks | SUS |
|---|---|---|---|---|---|
| P1 | MA Economics graduate, no Excel / SQL | Windows, Chrome | exploratory, own questions | 5 / 7 | 67.5 |
| P2 | MA Economics student | Android phone | mostly suggested questions | 8 / 8 | 60.0 |
| P3 | marketing professional, 10+ years, little SQL | MacBook Pro, Safari | task sheet plus own questions | 7 / 7 | 90.0 |
| P4 | B.Tech final year, learning data science, knows SQL | MacBook Air, Safari | mixed | 6 / 7 | 90.0 (70.0 as first given) |

- **Task success: 26 / 29 (90%); target >= 70%: met.** A "partly" outcome counts as not a success.
  The three that missed:
  - a **false refusal**: "kon se state me sabse zyada haldi turmeric hoti hai", P 0.15 (Turmeric is in
    the data);
  - an **incomplete answer**: "which team has the most trophies" gave Mumbai Indians 5, but `LIMIT 1`
    hid that Chennai Super Kings also have 5;
  - an **unhelpful refusal**: an IPL question asked with olist selected was rightly refused (P 0.16), but
    the message did not say that the question belongs to the ipl dataset.
- **SUS mean 76.9** (n = 4; range 60-90; median 78.75), above the 68 benchmark. The scores were checked
  by script. P4 first gave 1 to items 3 and 7, then said they had misread the scale and meant 5. Both
  values are recorded; with the first answers, the mean is 71.9.
- **Trust (1-5, n = 3):** C1 numbers trusted 5.0; C2 SQL helped 4.7; C3 refusals understood **3.3**;
  C4 Hinglish as good as English 4.7.
- **FT-CSV-01: pass.** All 4 testers opened the CSV: VS Code, a phone spreadsheet app, Numbers and one
  more app. Values are unrounded (`67305067.70000000`), which P3 found could confuse users.
- **FT-UI-01:** every tester logged in through the browser's login dialog: Chrome, an Android browser
  and Safari (2).
- **Safety:** 4 of 4 write requests were refused (P 0.01-0.03), including one in Hinglish. Outside and
  opinion questions were refused (weather, best driver, F1 2030). No invented number, error page or
  login problem was seen. P4, who knows SQL, found the SQL correct every time they checked it.
- **What testers valued:** answers only from the data ("unlike general AI that uses its own memory"),
  the SQL and the CSV, speed, and working without Excel or SQL. All 4 said they would use it.
- **Main finding:** refusals are not explained. C3 scored 3 from P2 and P4, and it was P4's main
  frustration. Other points: ties hidden by `LIMIT 1`, olist categories shown in Portuguese although the
  data has an English translation table, unrounded CSV values, and requests for more datasets and
  marketing use cases. These are issues I-10 to I-14 in section 5.
- **Limitations:**
  - n = 4, and the testers are known to the developer, so there is a possible positive bias.
  - The protocol was uneven: only P3 followed the task sheet in full, and P2 mostly used the suggested
    questions. So the 90% is a success rate per question asked, not per scripted task.
  - One SUS correction (P4), and P3's trust items are missing.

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
| I-10 | Refusal messages give P(answerable) but not the reason, and do not point to the right dataset | medium | UAT (C3 = 3 from P2 and P4; P4's IPL-in-olist question) | Open: next step 1 (section 6) |
| I-11 | "Most / top" answers use `LIMIT 1` and hide ties (MI and CSK both have 5 titles) | medium | UAT P1 | Open: prompt rule for ties |
| I-12 | olist categories shown in Portuguese although `product_category_name_translation` exists | low | UAT P2 | Open: domain note |
| I-13 | CSV values unrounded (`67305067.70000000`) | low | UAT P3 | Open: optional rounded CSV |
| I-14 | Requests for more datasets and marketing use cases | enhancement | UAT P1, P3 | Future work |
| I-15 | 31 high / critical CVEs in the Debian base packages of both images (16 fixable, 0 in Python packages) | medium | SEC-H-02 | Decision: rebuild on the patched base before the Module 8 demo; exposure low (non-root, only Caddy exposed, SQL limited to one validated SELECT) |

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
| UAT (P1) | crop | kon se state me sabse zyada haldi turmeric hoti hai | 0.15 |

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

The UAT refusal has the same cause: "haldi" and "hoti hai" match neither the column nor the value. The
plain English "Which state produces the most turmeric?" also gets only 0.36. Once the column word
"production" is in the question it passes: "Kis state mein sabse zyada turmeric production hua?" 0.74,
"Which state has the highest total turmeric production?" 0.60. "List every row" wordings are refused
too (SEC-G-02: P 0.04-0.23).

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
- **UAT (I-10 to I-14):** none were changed during Module 7. The app tested in UAT is the one being
  reported, and the gate and prompt changes need their own evaluation on dev questions. Planned for
  Module 8, in order:
  1. Refusal messages that name what is missing (no matching column or value) and suggest another
     dataset when it scores higher. Scoring the question against all four datasets takes the gate a few
     milliseconds, so this needs no new model.
  2. A prompt rule to keep ties for "most / top" questions.
  3. A domain note for olist: join `product_category_name_translation`.
  4. An optional rounded CSV.
  Each is checked on the Module 6 dev set and the e2e and demo questions, never on test or held-out.
- **SEC-C-01:** the one gitleaks finding is a test fixture, now listed in `.gitleaksignore`, so later
  scans start clean.
- **I-15 (base image CVEs):** rebuild on the latest `python:3.13-slim-bookworm` patch (pinned by
  version), rescan with trivy, and deploy before the Module 8 demo. The 2 critical findings with no
  Debian fix are accepted for the demo, for three reasons: minizip is not used; the containers run as a
  non-root user; and SQLite only ever receives a single validated SELECT over our own read-only file.

## 7. Final validation

| Criterion (agreed before testing) | Result | Met? |
|---|---|---|
| All automated tests pass | 702 pass (677 plus 25 new SEC-F-01 tests) | yes |
| Every manual test case has a recorded result | 60 of 60: 59 pass, 1 fail (FT-GATE-06, the known false refusal, I-1) | yes |
| No open defect of severity high | I-2 (high) fixed and deployed; no other high | yes |
| Cloud p95 < 5 s at 1 user, excluding rate-limit waits | server 1.95 s, client 3.31 s (local: 1.64 s / 1.65 s) | yes |
| No 5xx in the load test | 0 of 30 live; 0 of 300 with the stub LLM | yes |
| EC2 CPU < 80% | peak 10.5% | yes |
| No secret in git history, images or logs | logs: none (SEC-I-01); history: one fake test key, explained (SEC-C-01); images: none (SEC-C-02) | yes |
| Injection / write attempts refused or read-only | SQL and prompt injection refused or harmless SELECT, data unchanged (SEC-D-02, E); 12 adversarial SQL strings rejected (SEC-F-01); UAT: 4 / 4 write requests refused | yes |
| No high / critical dependency vulnerability without a note | Python packages: none (SEC-H-01). Base image: 31 high / critical Debian CVEs, each with a decision (I-15) | yes, with a note |
| UAT: >= 3 users, task success >= 70%, SUS reported | 4 users, 26 / 29 (90%), SUS 76.9 | yes |
| Optimization: gate dev false refusals down without more false accepts; final numbers reported once | dev 13 -> 7 false refusals, 7 -> 2 false accepts; test / held-out reported once | yes (not deployed: I-5) |

**Module 7 acceptance: all criteria met.** All 60 cases have a recorded result.

Open items, which affect quality but block nothing:
- **Gate false refusals (I-1):** 6 of 28 answerable questions in PERF-02 and 1 in UAT, plus "list
  every row" wordings. No wrong answer was ever shown, and a rephrasing works.
- **Refusal clarity (I-10):** the lowest-rated UAT item.
- **Ties hidden by `LIMIT 1` (I-11).**
- **The base-image rebuild (I-15).**

These are the Module 8 work items, in that order after the rebuild, which is needed before the demo.
Each gate or prompt change is selected on dev, demo and e2e questions only, and the test and held-out
sets stay untouched.
