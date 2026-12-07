# Module 6 integration report

DataCopilot, 2026-12-06. Module 6 brief: integrate all components end to end, verify data flows,
resolve integration issues, prepare for formal testing. Plan and decisions:
`docs/notes/module6_plan.md`. Architecture (both diagrams updated): `docs/deployment/ARCHITECTURE.md`.

## 1. Summary

| Area | Result |
|---|---|
| End-to-end check, local (stub LLM) | **8 of 8** passed (`integration_local.md`) |
| End-to-end check, cloud (live site, Groq) | **8 of 8** passed, including API down and restart (`integration_cloud.md`) |
| Data mapping fixes on the new dev set (30 questions) | strict **13 -> 25 -> 29** of 30 (baseline -> domain notes -> notes + name lookup); dev gain partly optimistic (`module6_dev.md`) |
| Post-freeze check on the 90 test questions (D3) | Post-freeze check, run once: strict **51.1% -> 55.6%** (46 -> 50 of 90, McNemar p = 0.39, not significant); relaxed **61.1% -> 73.3%** (p = 0.013) vs the Module 5 Groq run (`module6_test_postfreeze.md`) |
| Unit and integration tests | 585 passed (`pytest`, offline) |
| Live URL | https://datacopilot.duckdns.org (login required) |

## 2. Components and data flows verified

| Flow | How it was verified |
|---|---|
| Browser -> Caddy (TLS, login) -> Streamlit UI | Cloud check: no login / wrong password 401, right login 200; Let's Encrypt certificate |
| Client -> Caddy -> `/api/*` -> FastAPI | Cloud check: `/api/health` 401 without login, 200 with it (decision D2) |
| UI -> API (`http://api:8000`) | UI tests (Streamlit AppTest) and the local "API down" check (UI client reports "Cannot reach the API") |
| API -> answerability gate -> refusal (no LLM call) | Local and cloud: "Delete all rows for Kerala" refused, LLM time 0 |
| API -> domain notes + name lookup -> LLM (Groq) -> validator -> read-only executor | Cloud: "Who won IPL 2016?" -> Sunrisers Hyderabad (note); "How many runs has Virat Kohli scored?" -> 9,346 with `striker = 'V Kohli'` (lookup) |
| Validator -> one retry -> failed | Local stub returns SQL with an unknown column twice -> `failed`, "(after one retry)" |
| LLM errors -> HTTP status | Local stub: 429 -> API 429 with `Retry-After: 3`; 500 -> API 502 |
| Executor -> explainer -> chart, summary, table, CSV | Explainer, chart, table and CSV unit tests; live answers through Docker and the cloud |
| API -> JSON log line -> CloudWatch -> 5xx alarm | Cloud: one log line per request found in `/datacopilot/api`, all fields present, no secret values |
| API container down -> proxy error -> restart | Cloud `--disruptive`: `/api/health` 502 while stopped, back after `systemctl restart datacopilot` |
| `infra/deploy.sh` -> ECR images, S3 data/config, SSM secrets -> instance | Two deploys on 2026-12-06 (image tags `9a2457138b29`, then `baec06d4dbaf`), the second without replacing the instance |

## 3. What Module 6 added

1. **Data mapping fixes** (step 1): per-dataset domain notes in the prompt (IPL final = last match by
   date with `match_number` NULL; NULL extras; F1 race results vs standings; races only for laps and
   pit stops) and a name lookup that gives the LLM the exact stored values ("kohli" -> 'V Kohli',
   "perez" -> 'Sergio Pérez'); the UI shows which value the SQL used.
2. **Charts and computed summaries** (step 2): the explainer picks a big number, bar, line, scatter or
   table from the result shape and writes a summary whose numbers come from the rows, never from the
   LLM. Shares of a total only for SUM / COUNT(*) over a complete result.
3. **CSV download** (step 3): all rows up to 1,000 (truncation detected with a 1,001st row and stated in
   the summary), UTF-8 with BOM, formula-like text neutralised.
4. **End-to-end check** (step 4): `scripts/e2e_check.py` (local with a stub LLM in Groq's API format,
   cloud through `/api/*` behind the login), `docker-compose.e2e.yml`, `tests/e2e/stub_llm.py`.
5. **Redeploy and demo** (step 5): deployed twice, AMI pinned, `docs/demo/DEMO_CHECKLIST.md`.

## 4. Integration challenges and how they were resolved

| # | Challenge | Found by | Resolution |
|---|---|---|---|
| 1 | **IPL champion questions answered with the last league match.** The schema has no stage column; the final is only implied (`match_number` NULL, last date of the season). 1 of 10 champion dev questions right. | Module 5 testing, dev baseline | Domain note in the prompt (D1, no data change): 10 of 10 |
| 2 | **Names in questions do not match stored values** ("Virat Kohli" vs 'V Kohli', "perez" vs 'Sergio Pérez'); the LLM guessed spellings or used `LIKE '%Kohli%'` (which also counts T Kohli) | Dev baseline | Name lookup: whole-word, case- and accent-insensitive match on entity columns; neighbouring words treated as one name (first version matched "virat" to 'Virat Singh'); UI shows the value used |
| 3 | **Notes written after seeing dev failures** make the dev gain optimistic; the wides note also changed one answer (dev-017, a definition ambiguity: 160 vs 163 deliveries) | Dev runs | Provenance recorded; one post-freeze check on the test split (D3, section 5) |
| 4 | **Misleading summary shares**: "28.1% of the total" computed over a top-5 result; "75.2% of 101,686" over COUNT(DISTINCT) groups that overlap | Live checks through Docker | Share only for SUM / COUNT(*) without LIMIT; tests for both |
| 5 | **Row limit confusion**: the API returned 200 rows of a query capped at 1,000, so a CSV would have been incomplete and "more rows" undetectable | Step 3 design | Return all rows up to 1,000; fetch 1,001 to detect more; summary says "First 1,000 rows shown; the query returned more." |
| 6 | **Gate sensitivity to unknown tokens.** The first end-to-end script put a random run id in its test questions ("How many districts are there in Kerala? [e2e:bad-sql:909eff]"). The answerability gate scores the whole question: one of ten hex ids flipped it to a refusal (P 0.725 -> 0.198), and **all 900** letters-only ids did (a 6-letter word that matches nothing in the schema). A second local run failed 3 of 8 checks, and its report was committed under a wrong "8 of 8" message (`4f56cd1`, corrected in `fc37a30`). | Second local e2e run | Constant test questions; log lines matched by question text within the run; regression test against the real gate model; reports committed only when the run passes. **Implication for Module 7:** real users who paste codes, ids or typos may be refused for the same reason; robustness of the gate to unknown tokens is a test case for formal testing |
| 7 | **Expired AWS session reported as "stack not deployed"** by `infra/status.sh` | Step 5 | Every `infra/` script checks the session first: "run 'aws login'" |
| 8 | **Deploy replaced the EC2 instance.** The template resolved the newest Amazon Linux AMI on every deploy; a new release since 2026-11-24 made CloudFormation replace the instance (new disk, new certificate; Let's Encrypt allows 5 per week per hostname) | First Module 6 deploy (instance id changed) | AMI pinned by `deploy.sh` (`UPDATE_AMI=1` to move on purpose); second deploy kept the instance |
| 9 | **Hint noise**: Hinglish "place" matched the Olist category 'market_place' | Dev runs | Harmless (answer unaffected); documented |
| 11 | **Inconsistent number formats in one answer**: "67,305,067.70" next to "93,043,112" in the wheat summary (each value formatted on its own; float sums carry fractions) | Demo run-through with Groq | One rule per column shared by summary, tile and table (`numfmt.py`): 2 decimals when a value has a fraction, whole numbers otherwise and for columns of 100,000 or more |
| 10 | **Known gate false refusals** ("How many matches were played in each season?") and the vocabulary gap ("sixes", "economy") | Live checks, Module 4 | Out of Module 6 scope; moved to Module 7 |

## 5. Post-freeze check on the test split (D3)

**Labelled as a post-freeze check.** Decision D3: the domain notes and the name lookup were frozen
after the dev runs (step 1); the 90 test questions were then run **once**, on 2026-12-07, with the same
LLM as Module 5 (Groq `openai/gpt-oss-120b`, temperature 0, validator and one retry) and evidence mode
`notes+lookup`, as the API uses it. Nothing was changed after seeing these results. Reference: the
Module 5 Groq run on the same questions (2026-11-24, no notes, no lookup). Full report:
`docs/results/module6_test_postfreeze.md`; raw results:
`data/results/questions_validated-groq-notes-lookup_csv+hinglish_test_20261207_141134.csv`.

| | Module 5 Groq | Module 6 Groq + notes + lookup | Only right in M6 / only in M5 | McNemar p (exact) |
|---|---|---|---|---|
| Strict (primary) | 51.1% (46/90) | **55.6%** (50/90) | 8 / 4 | 0.388 |
| Relaxed (secondary) | 61.1% | **73.3%** | 14 / 3 | 0.013 |

| Dataset (strict) | n | M5 | M6 | Language (strict) | n | M5 | M6 |
|---|---|---|---|---|---|---|---|
| crop | 23 | 43.5% | 43.5% | English | 60 | 51.7% | 55.0% |
| f1 | 23 | 43.5% | **65.2%** | Hinglish | 30 | 50.0% | 56.7% |
| ipl | 22 | 59.1% | 54.5% | | | | |
| olist | 22 | 59.1% | 59.1% | | | | |

Reading:

- **The strict gain is small and not significant** (+4 questions net; 12 discordant pairs). The dev
  gain (13 -> 29 of 30) was optimistic, as expected: the dev set was built around the failure types
  the notes fix, and the notes were written after seeing them (challenge 3).
- **The gain is where the notes and lookup apply: F1** (+5 strict). Race wins, poles and points now
  come from race results (`session_type 'R'`) instead of standings, and driver names match stored
  values (f1-008, f1-009, f1-011, f1-020-hi, f1-047-hi). 31 of 90 questions got name hints.
- **The IPL champion fix is not exercised by the test split**: no test question asks for a season
  winner. Its evidence is the dev set (1 -> 10 of 10) and the live check ("Who won IPL 2016?").
- **Losses (4):** crop-047 (right state, but the increase column was left out, so strict fails) and its
  Hinglish twin (SQL that DuckDB could not parse, the only execution failure); f1-025-hi ("2014 se"
  read as `season = 2014` instead of "since 2014", a Hinglish reading error unrelated to the notes);
  ipl-013 ("deliveries bowled in 2008": the model added `wides IS NULL`, so wides were not counted;
  the same definition ambiguity as dev-017, and the one loss the notes plausibly caused).
- Relaxed rises more than strict (+12 points): more answers now have the right rows and values but extra
  or differently shaped columns.

**Run conditions.** The first attempt crashed when the Mac slept: a Groq call hung, the 120-second
request timeout raised `requests.ReadTimeout`, and the batch script stopped with nothing saved. Fix
(commit `172da8c`): batch runs retry a timed-out or dropped call up to 4 times (10, 20, 30, 40 s waits)
and write progress to a `_partial.csv` after every question. The rerun is the one reported here; the
crashed attempt produced no results and was not used. The rerun needed no timeout retries but waited
109 times for Groq's free-plan rate limits (10,858 s in total), so per-question times in the report
include waiting and are not latency measurements.

## 6. Open issues handed to Module 7

- Answerability gate: vocabulary gap (computed metrics, lowercase names) and sensitivity to unknown
  tokens (challenge 6); false refusals of ordinary questions ("matches per season").
- Name lookup limits: first names that the data does not store ("rohit"), surnames shared by many
  players (the LLM chooses; the UI shows the choice).
- Single shared login (no per-user accounts); Groq free-plan limits (8,000 tokens/minute) under load.
- Formal functional, performance, security and user-acceptance testing (Module 7 milestone).
