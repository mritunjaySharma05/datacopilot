# Module 6 plan: system integration

Status: **approved 2026-12-06**, step 1 in progress. Decisions: D1 prompt note; D2 expose `/api/*`
through Caddy behind the same login; D3 one post-freeze check on the 90 test questions at the end.

Brief: integrate all components end to end, verify data flows, resolve integration issues,
prepare for formal testing (Module 7). Deliverables and where they come from:

| Deliverable | Produced in |
|---|---|
| Integration report | Step 5: `docs/results/integration.md` (results of steps 1-4, end-to-end runs local and cloud, issues found and fixed) |
| Updated architecture diagrams | Step 5: both Mermaid diagrams in `docs/deployment/ARCHITECTURE.md` (name lookup and domain notes before the LLM, explainer after the executor, `/api` route if decision D2 is yes) |
| Demo of the full workflow | Step 5: `docs/demo/DEMO_CHECKLIST.md`, screen recording (you), live URL |
| Updated repo | Every step: small commits, tests for every new function |

**Moved to Module 7:** the answerability classifier's vocabulary gap (computed metrics such as
"sixes", "economy", "podiums" and lowercase names give `schema_overlap` 0, so short questions about
them are refused). It needs retraining and re-validation of the gate, which belongs with formal
testing. Module 6 does not change the gate. Recorded in `docs/planning/milestones.md`.

**Data rules (unchanged):** test and human held-out questions are never used to design, tune or
choose anything. Step 1 is validated on a new **dev** question set written for Module 6.

---

## Step 1. Fix data mapping issues (IPL champion, player names)

### 1a. IPL season champion

**Problem.** `ipl_matches` has no stage column. Asked "Who won IPL 2016?", Groq ordered by
`match_number DESC` and returned the last *league* match winner (RCB) instead of the final winner
(Sunrisers Hyderabad). Verified facts (2026-11-23): playoff matches have `match_number` NULL
(4 per season from 2010, 3 in 2008-2009); the final is the season's last match by date and the only
match that day, for all 19 seasons; champion = `COALESCE(winner, eliminator)` of that match.
Correct SQL is in the appendix.

**Fix (recommended): per-dataset domain notes in the prompt.** A short, fixed note per dataset
passed through the existing `evidence` argument of `build_prompt` / `runner.answer` (the same
mechanism BIRD uses), e.g. for IPL: "Playoff matches have match_number NULL. A season's final is its
last match by date; the champion is COALESCE(winner, eliminator) of that match." No data change, no
re-upload, works for both providers.

Alternative (not recommended now): a derived `stage` column (league / qualifier / eliminator / final)
in `scripts/prepare_data.py`. Cleaner for the LLM, but it changes the processed data, so all stored
gold answers must be re-verified (`build_questions.py --check`), and S3 must be re-synced.

### 1b. Player and team names ("kohli" vs "V Kohli")

**Problem.** Names in questions do not match how the data stores them: Cricsheet uses initials
("V Kohli", "MS Dhoni", "RG Sharma"), users type "kohli", "Virat Kohli", "rohit". Groq wrote
`striker ILIKE '%Kohli%'`, which also counts T Kohli (11 runs); Ollama wrote `'Virat Kohli'` and got
nothing.

**Fix: value lookup before the LLM.** For each dataset, a fixed list of entity columns (IPL: striker,
non_striker, bowler, player_dismissed, fielder_1, player_of_match, team and franchise columns;
F1: driver_name, team_name, circuit_name, race_name; crop: state_name, district_name, crop; Olist:
category, city, state). At dataset open, build an index of their distinct values (IPL: 739 batters,
578 bowlers; small). For each question word of 3+ letters that is not a schema word or stop word,
find values containing it as a whole word, case-insensitive. Pass the matches to the LLM as evidence,
ranked by how often each value occurs, e.g. "Values in the data matching 'kohli': striker = 'V Kohli'
(most balls faced), 'T Kohli' (few)". The LLM picks the exact value; the SQL shown to the user makes
the choice visible. If one value clearly dominates, the note says so.

**Limits (documented, not solved in Module 6):** first names are not in the data ("rohit" matches
nothing; "sharma" matches 12 players), so ambiguous or first-name-only questions can still be
answered for the wrong player; an alias table for well-known players is a possible Module 7 item.

### Implementation and provenance (2026-12-06)

- `src/datacopilot/pipeline/domain_notes.py`: per-dataset notes; `value_lookup.py`: name index and
  matching (whole words, case- and accent-insensitive, generic words skipped, neighbouring words
  treated as one name, at most 5 values per word); `evidence.py`: one function builds the prompt
  hint for both the API and `eval_questions.py --evidence none|notes|notes+lookup`.
- **Provenance of the notes.** The IPL final / champion note comes from the 2026-11-23 data check,
  before the dev set existed. The other notes (extras NULL when absent, so balls faced = not a wide;
  F1 race wins from `f1_session_results` with `session_type = 'R'`, not standings; laps and pit
  stops for races only) were written on 2026-12-06 **after seeing failures in the dev baseline**.
  The dev-set gain from them is therefore optimistic. The unbiased number is the post-freeze check
  on the 90 test questions (D3), run once after all Module 6 changes are frozen.

### Validation (new questions only)

- New file `data/questions/module6_dev.jsonl`, split `"dev"`: about 30 answerable questions written
  for Module 6, never used before: ~10 champion / final / runner-up questions (English and
  Hinglish, several seasons, "most titles"), ~12 player-name questions (IPL batters and bowlers by
  surname, full name and Hinglish; F1 drivers by surname), ~8 controls that must not get worse
  (ordinary questions on all four datasets). Gold SQL written by hand and verified by
  `build_questions.py` like the other sets.
- Run `scripts/eval_questions.py --sets module6_dev` with Groq (deployed configuration) **before**
  and **after** each fix; report strict / relaxed and the per-question changes.
  Regression check on the 24-question **train** sample used for the Groq model choice.
- Pass criteria: champion questions and unambiguous player questions correct after the fix; no
  control question lost.

**Files:** `src/datacopilot/pipeline/domain_notes.py` (new: notes per dataset),
`src/datacopilot/pipeline/value_lookup.py` (new: index + matching), `src/datacopilot/service.py`
(build evidence, pass it to `answer`; add `hints` to the response so the UI can show "matched
'kohli' to V Kohli"), `src/datacopilot/questions.py` and `scripts/build_questions.py` (accept the
`dev` set and split), `scripts/eval_questions.py` (`--sets module6_dev`, pass the same evidence as
the service), `data/questions/module6_dev.jsonl`, `data/questions/README.md`.

**Tests:** unit tests for note selection, tokenizing, whole-word case-insensitive matching, ranking,
no match / many matches, prompt contains the evidence; service test that evidence reaches the
provider (fake provider records the prompt); `build_questions --check` passes with the dev set.

**Risks:** (1) hints can mislead: a common word that is also a value ("bangalore" in a venue
question pulls team names) -> only entity columns, whole-word matches, at most 5 values per word;
(2) longer prompts use more of Groq's 8,000 tokens/minute -> notes kept to one or two sentences,
hints only when something matches; (3) the deployed pipeline changes after the Module 5 validation
-> the Module 5 numbers stay as reported; whether to re-report on the test split once at the end is
decision D3; (4) the gate still refuses some name questions (vocabulary gap, Module 7).

---

## Step 2. Charts and auto insights in the UI

**Done 2026-12-06.** `pipeline/explainer.py` (chart spec + computed summary, returned by `/ask` as
`chart` and `summary`), `ui/charts.py` (Plotly figure from the spec), `ui/app.py` (summary, metric
tile or chart, table, matched names). Found in live checks and fixed: no share of a total for a
`LIMIT` (top-N) result or for `COUNT(DISTINCT ...)` (overlapping groups). Not yet inspected visually
in a browser (planned in step 5 with the demo run-through).

**Goal.** Each answer shows a chart chosen from the shape of the result and a short summary whose
numbers are computed from the result, never written by the LLM (CLAUDE.md rule).

**Design.** Implement `src/datacopilot/pipeline/explainer.py` (today a stub; pipeline step 6 in
CLAUDE.md) on the API side so the logic is testable and the UI only renders it:

| Result shape | Chart | Summary (template + computed numbers) |
|---|---|---|
| 1 row, 1 numeric column | Big number (stat tile), no chart | "Answer: 33 distinct states." |
| Category + 1 numeric, 2-30 rows | Bar chart, sorted, horizontal if labels are long | Top and bottom values; for SUM / COUNT columns also the top value's share of the total |
| Year / season / date + numeric | Line chart in time order | First and last value, change, highest and lowest period |
| Two numeric columns | Scatter | Number of points, range of each column |
| Anything else (many columns, > 30 categories, text only) | Table only | Row count |

The aggregate type comes from the SQL (sqlglot: outer `SUM` / `COUNT` vs `AVG` / `MAX`), so a
"share of total" is never computed over averages. `/ask` returns
`{"chart": {"type", "x", "y"}, "summary": "..."}`; the UI draws it with Plotly (`st.plotly_chart`),
which is already pinned in `requirements.txt` and is added to `docker/requirements-ui.txt`.
Colours follow the project chart palette (one validated hue for single-series bars and lines).

**Files:** `src/datacopilot/pipeline/explainer.py`, `src/datacopilot/service.py`,
`src/datacopilot/ui/app.py`, `docker/requirements-ui.txt`, `tests/test_explainer.py`,
`tests/test_service.py`, `tests/test_ui.py`, `docs/deployment/USER_GUIDE.md`.

**Tests:** one unit test per shape (including empty result, NULLs, one row, ties, negative values,
dates as strings); summary numbers checked against values computed independently in the test; a test
that the explainer never calls the LLM; Streamlit `AppTest` checks the chart and summary render;
the pin test in `tests/test_docker_files.py` covers the new UI dependency.

**Risks:** wrong chart for an unusual shape (falls back to table only, never an error); summaries
that read as conclusions ("X grew") when the data is partial (wording states only what was
computed: values, rank, change); UI image size grows (Plotly adds some tens of MB; acceptable).

---

## Step 3. CSV download of results

**Done 2026-12-06.** The API now returns every row up to 1,000 (it asks the database for 1,001 to
know whether the result was cut; `truncated` = more rows existed), `ui/csv_export.py` writes UTF-8
CSV with a BOM, empty cells for NULL and a `'` prefix on formula-like text, and the UI shows a
Download CSV button for answered results. Checked on Olist: a 99,441-row query returns 1,000 rows
(`truncated: true`), 108 KB of JSON, 95 KB of CSV.

**Design.** A "Download CSV" button under each answered result (`st.download_button`). The API
returns all rows the query produced (up to the executor's 1,000-row cap) instead of the first 200;
the table still scrolls, and a note says when the 1,000-row cap was hit. File name from dataset and
time, e.g. `datacopilot_crop_20261206_1530.csv`. Cells starting with `=`, `+`, `-` or `@` are
prefixed with `'` so spreadsheet programs do not run them as formulas (CSV injection).

**Files:** `src/datacopilot/service.py` (row limit, `truncated` = query cap hit),
`src/datacopilot/ui/app.py`, `src/datacopilot/ui/csv_export.py` (new, small),
`tests/test_ui.py`, `tests/test_service.py`, `docs/deployment/USER_GUIDE.md`.

**Tests:** CSV bytes equal the result (header, order, NULL as empty, UTF-8 with Hinglish /
accented names), formula prefixing, file name; `AppTest` finds the download button only for answered
results; service test for the new truncation flag.

**Risks:** larger responses (1,000 rows of a wide table, still well under 1 MB); changing the
meaning of `truncated` breaks the UI text if missed (covered by tests).

---

## Step 4. End-to-end integration test script (local and cloud)

**Local part done 2026-12-06.** `scripts/e2e_check.py`, `tests/e2e/stub_llm.py`,
`docker-compose.e2e.yml`, `/api/*` route in `infra/Caddyfile` (D2; validated with `caddy validate`),
offline tests in `tests/test_e2e_check.py`. Local run: 8 of 8 checks passed
(`docs/results/integration_local.md`). The cloud run needs the new version deployed (Caddy route,
step 1-3 changes), so it runs in step 5 right after `infra/deploy.sh`.

**Design.** `scripts/e2e_check.py --target local|cloud` sends real HTTP requests to the running
system and writes a Markdown result table (`docs/results/integration_<target>.md`).

| Case | Local (docker compose) | Cloud (live URL) | Expected |
|---|---|---|---|
| Happy path | yes | yes | `answered`, correct value (e.g. crop rice -> West Bengal), SQL, chart type, summary |
| Refusal | yes | yes | "Delete all rows for Kerala" -> `refused`, no SQL, LLM not called |
| Invalid SQL | yes (stub LLM) | no | Stub returns SQL with an unknown column twice -> `failed` after one retry, SQL and error shown |
| Rate limit | yes (stub LLM) | optional `--burst` | Stub answers 429 + Retry-After -> API 429 with the header, UI message text |
| API down | yes (`docker compose stop api`) | optional `--disruptive` | UI shows "Cannot reach the API"; cloud: proxy error, then `systemctl restart datacopilot` |
| Wrong login | n/a | yes | no credentials -> 401, wrong password -> 401, correct -> 200 |
| Log line | `docker compose logs api` | CloudWatch `/datacopilot/api` | One JSON line per request, found by `request_id` (polled up to 60 s), with status, gate decision, SQL, latency, and no secret values |

- **Stub LLM** (local only): a tiny HTTP server that speaks Groq's OpenAI-compatible API
  (`tests/e2e/stub_llm.py`) and answers by marker in the question (normal SQL / bad SQL / 429 /
  500). A `docker-compose.e2e.yml` override points the API at it with `GROQ_BASE_URL`, so the real
  provider code path, retry and error mapping are exercised without using the Groq quota.
- **Cloud** uses the real Groq model (a few questions, within the free limits) and reads the login
  from `.env` without printing it; the CloudWatch check uses the AWS CLI.
- The API is not reachable from the internet today (only Caddy -> UI). See decision D2 for how the
  cloud cases reach it.

**Files:** `scripts/e2e_check.py`, `tests/e2e/stub_llm.py`, `docker-compose.e2e.yml`,
`tests/test_e2e_check.py` (unit tests of the checks with mocked HTTP and a fake log source),
`infra/Caddyfile` (if D2 = expose `/api`), `docs/deployment/DEPLOYMENT_GUIDE.md` (how to run it).

**Tests:** the script's assertions and log matching are unit-tested offline; the script itself
runs against live systems and its output table is the evidence for the integration report (not
part of the default `pytest` run, which stays offline).

**Risks:** CloudWatch delivery delay (poll with timeout); flaky real-LLM answers in the cloud
happy path (assert on questions verified stable across runs, compare values not exact SQL);
quota use (cloud run sends about 6 questions); a disruptive cloud check briefly takes the demo down
(off by default).

---

## Step 5. Redeploy, integration report, diagrams and demo

**Done 2026-12-07 (except the recording).** Deployed twice on 2026-12-06 (AMI pinned on the second);
cloud e2e 8 of 8; `docs/results/integration.md` with 10 integration challenges; post-freeze check D3 run
once on the 90 test questions (`docs/results/module6_test_postfreeze.md`: strict 51.1% -> 55.6%,
p = 0.39; relaxed 61.1% -> 73.3%, p = 0.013); diagrams, guides and `docs/demo/DEMO_CHECKLIST.md`
(expected answers checked locally with Groq on 2026-12-07). The instance is stopped; the owner starts
it only to record the demo, then stops it.

1. Run all tests; `infra/start.sh`; `infra/deploy.sh` (new image tag; Caddyfile change if D2);
   `scripts/e2e_check.py --target cloud`; `infra/status.sh`.
2. `docs/results/integration.md`: components and data flows verified (UI -> Caddy -> UI -> API ->
   gate -> lookup/notes -> LLM -> validator -> executor -> explainer -> UI; logs -> CloudWatch ->
   alarm), issues found in Module 6 and how they were fixed, step 1 dev-set results, e2e tables for
   local and cloud, open issues handed to Module 7.
3. Update both Mermaid diagrams in `docs/deployment/ARCHITECTURE.md`; update `USER_GUIDE.md`
   (charts, summary, CSV, name hints) and `DEPLOYMENT_GUIDE.md` (e2e script).
4. `docs/demo/DEMO_CHECKLIST.md`: a 5-minute script with exact questions and expected outputs
   (login; English bar chart; Hinglish question; time-series line chart; "Who won IPL 2016?";
   a Kohli question with the matched name shown; a refusal; CSV download; the SQL; a CloudWatch log
   line; `infra/status.sh`), plus recording tips. You record the screen; the live URL stays up for
   the assessment window, then `infra/stop.sh`.

**Files:** `docs/results/integration.md`, `docs/demo/DEMO_CHECKLIST.md`,
`docs/deployment/ARCHITECTURE.md`, `docs/deployment/USER_GUIDE.md`,
`docs/deployment/DEPLOYMENT_GUIDE.md`, `README.md`, `docs/planning/milestones.md`,
`docs/notes/handoff.md`.

**Tests:** full `pytest`; e2e local and cloud; manual run-through of the demo checklist on the live
URL before recording.

**Risks:** cost while the instance runs (~$0.81/day; start only for steps 4-5 and the demo);
Groq rate limits during the recording (demo questions spaced out, checklist notes the 429 message);
Let's Encrypt limits if the stack is deleted and recreated (use stop/start, not delete).

---

## Decisions needed

| # | Question | Recommendation |
|---|---|---|
| D1 | IPL champion fix: prompt note (no data change) or derived `stage` column (data rebuild) | Prompt note |
| D2 | How cloud e2e reaches the API: expose `/api/*` through Caddy behind the same login, or keep the API internal and run the API checks on the server via SSM Run Command | Expose `/api/*` behind the login: simpler checks and the wrong-login case tests the real path; no new open port |
| D3 | After all fixes, re-report the deployed configuration on the 90 test questions once (no tuning), or report only the dev set | Once, at the end, clearly labelled as a post-freeze check |

## Order and timing

Step 1 -> 2 -> 3 -> 4 -> 5; steps 2 and 3 are independent of step 1. The AWS instance stays
stopped until step 4's cloud run. Each step ends with tests passing and a commit.

---

## Appendix: verified IPL facts (2026-11-23)

`ipl_matches` columns: `match_id, team1, team2, date, season, event, match_number, venue, city,
toss_winner, toss_decision, player_of_match, winner, winner_runs, winner_wickets, outcome,
eliminator, method, team1_franchise, team2_franchise, toss_winner_franchise, winner_franchise`;
`event` is always "Indian Premier League".

Champion of one season (DuckDB, returns "Sunrisers Hyderabad"):

```sql
SELECT COALESCE(winner, eliminator) AS champion
FROM ipl_matches
WHERE season = 2016 AND match_number IS NULL
ORDER BY date DESC
LIMIT 1;
```

All seasons:

```sql
SELECT season, COALESCE(winner, eliminator) AS champion
FROM ipl_matches m
WHERE match_number IS NULL
  AND date = (SELECT MAX(date) FROM ipl_matches x WHERE x.season = m.season)
ORDER BY season;
```

`winner` is the team name of that season ("Royal Challengers Bangalore" 2008-2023, "Royal
Challengers Bengaluru" from 2024); `winner_franchise` groups renamed teams for per-franchise
questions.
