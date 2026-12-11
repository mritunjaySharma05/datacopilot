# Module 8 plan: fixes from Module 7, then the final report, presentation and live demo

Status: **approved by the owner on 2026-12-11**, with the decisions in section 8.

**Timeline**
- **Sun 13 Dec:** all code done and tested.
- **Mon 14 Dec:** redeploy and demo rehearsal.
- **Tue 15 Dec:** submission.

Results are shown to the owner after each item.

Module 8 deliverables are the final report, the presentation and the live demo. Before them come five
small fixes from the Module 7 issue list (`docs/results/module7_testing.md`, section 5), plus UI polish
that is proposed here but not built yet.

## Rules for this module

- **Evaluation data:** changes are evaluated only on the Module 6 dev set
  (`data/questions/module6_dev.jsonl`, 30), the gate dev set (`data/questions/module7_gate_dev.jsonl`,
  80), the e2e questions (`scripts/e2e_check.py`) and the demo questions (`docs/demo/DEMO_CHECKLIST.md`).
  **The test split and the held-out set are used up**: no run, tuning or design decision may use them.
  The final report quotes the Module 4-7 numbers that already exist.
- **The gate model does not change.** `models/answerability.joblib` and its features stay as they are, so
  every reported gate number stays valid. The refusal reasons (item 1) read the gate's inputs; they don't
  feed into its score.
- **Tests:** every new function gets a pytest test, and the full suite passes before each commit.
- **AWS:** the instance stays stopped. Images are built and staged with `infra/deploy.sh` while it is
  stopped, and the owner starts the instance for the demo.
- **Commits:** small, with no AI attribution.
- **Groq free plan:** 1,000 requests per day. All Groq evaluation runs together on one day, never on demo
  day (about 200 requests in total, see section 3).

## 1. I-10: refusal messages that say why, and suggest the right dataset

**Problem (UAT):** a refusal only says "does not look answerable (P = 0.15)". C3, "I understood why a
question was refused", scored 3.3 / 5. In one UAT case an IPL question was asked with olist selected,
and nothing pointed the tester to the ipl dataset.

**Approach: reuse the gate's own signals; no new model.** `features.extract_features` already computes
everything needed: write verbs, opinion words, external cues, years outside the data range, and content
words that match no column or value. It returns only counts, though.

1. **Refactor `pipeline/features.py`.** Split out `analyse_question(question, schema, context, options)`,
   which returns the word lists (unmatched words, write verbs found, opinion words, external cues,
   years and the data's year range). `extract_features` becomes a thin wrapper around it.
   A regression test checks that every feature value, and the deployed gate's P, is identical before
   and after for all 110 dev questions plus the e2e and demo questions.
2. **New `pipeline/refusal.py`.** `refusal_reasons(analysis, dataset) -> list[Reason]`, each with a
   code, a plain sentence and the words it is based on. Codes in priority order:

   | Code | Signal | Example message |
   |---|---|---|
   | `write_request` | a write verb (delete, update, drop ... and Hinglish "delete karo") | "DataCopilot only reads data; it can't delete, change or add rows." |
   | `out_of_range` | a year outside the data | "The crop data covers 1997-2015; 2020 is outside that range." |
   | `outside_knowledge` | external cues (today, current, owner, salary ...) | "This needs facts that aren't in the data ('today')." |
   | `opinion` | opinion words (best, worst, should ...) | "'Best' is an opinion; the data can answer measurable questions, e.g. most wins." |
   | `no_match` | content words that match no column or value | "These words don't match any column or value in the crop data: 'haldi', 'hoti'." (at most 3 words) |
   | `unclear` | none of the above | "The question doesn't look answerable from the crop data." |

   All matching reasons are kept (at most 2 are shown), and P(answerable) moves to the details caption.
3. **Dataset suggestion.** On a refusal, `service.ask` scores the question against the other three
   datasets with the same gate, at about 5-20 ms each. It suggests the best one only if that score is at
   least the threshold, higher than the current dataset's score, and the question is not a write
   request. Example: "This looks like an ipl question (P 0.93). Switch the dataset to ipl."
   - **Cold start.** The first time a dataset is opened takes up to 2 s. Proposed (**D1**): open all
     four datasets at API start-up. This also fixes the cold first question (I-8). Memory was measured
     with all four open in the cloud session: api about 465 MiB.
4. **API.** Keep `message` and add `refusal: {"reasons": [...], "suggestion": {"dataset", "p"} | null}`.
   The UI shows the reasons, plus a "Switch to ipl" button when there is a suggestion. The log line gains
   the reason codes and the suggestion.

**Evaluation (offline, no LLM):**
- **Reasons.** On the 32 unanswerable gate dev questions, which are labelled `write_request`,
  `out_of_range`, `external_knowledge`, `subjective` and `missing_column`, measure how often the first
  reason matches the label. The same check runs on the refusals seen in Module 7: the PERF-02 and UAT
  questions, which are not test data. Target: first reason correct for at least 80%, with no
  `write_request` reason on a question that isn't one.
- **Suggestions.** Ask each answerable dev question (30 from Module 6 + 48 from gate dev) against the
  three wrong datasets. Report how often the right dataset is suggested and how often a wrong one is.
  Also report how many of the 32 unanswerable questions get any suggestion; ideally none. Target: wrong
  suggestions at most 5%. If that isn't met, raise the bar from P >= 0.5 to a higher value chosen on
  this dev check only.

## 2. I-11: keep ties in "most / top / highest" answers

**Problem (UAT):** "which team has the most trophies" gave Mumbai Indians 5. The SQL used `LIMIT 1`,
which hid that Chennai Super Kings also have 5.

**Change:** one new rule in `PROMPT_TEMPLATE` (`pipeline/sql_generator.py`):
> For a question about the single most / least / highest / lowest / top item, return every row tied for
> first, using `= (SELECT MAX(...))` or `RANK() ... = 1`, not `LIMIT 1`. For "top N" use
> `ORDER BY ... LIMIT N`.

**Evaluation (Groq, before and after, on dev, e2e and demo questions only):**
- Module 6 dev, 30 questions, strict and relaxed accuracy. Today it is 29 / 30 strict. 8 gold SQLs use
  `LIMIT 1`. First check offline which of them have ties in the data; where one does, the tie-aware
  answer is accepted and recorded as a gold correction.
- Answerable gate dev questions that have a gold answer (48), the e2e answers and the demo questions.
- A tie probe: the UAT question "Which team has the most trophies?" (ipl) must return MI and CSK.
  The probe is from UAT, not from test data.
- **Ship rule:** no question that was right before is wrong after (allowing for documented gold
  corrections), and the tie probe passes. Otherwise rephrase the rule once and rerun. If it still fails,
  don't ship it and document the result.

## 3. I-12: English category names for olist

**Problem (UAT):** "top product category" showed `cama_mesa_banho`. The data has
`product_category_name_translation(product_category_name, product_category_name_english)`. 71 of the 73
categories used in `products` have a translation; the other 2 have none.

**Change:** add an `olist` entry to `NOTES` in `pipeline/domain_notes.py`:
> Product categories are stored in Portuguese. To show a category, join product_category_name_translation
> on product_category_name and select COALESCE(product_category_name_english, product_category_name).

Record the note's provenance in the module docstring: it was written from a UAT observation, not from
dev failures.

**Evaluation:** both olist questions in Module 6 dev, the category and olist gate dev questions, and
the UAT question "top product category" (the answer must be `bed_bath_table`, 3,029). This shares one
Groq run with item 2. That run is about 30 + 48 + 10 + 5 questions, before and after, so about 190
requests. It is paced like PERF-01 and takes roughly 1 hour.

## 4. I-13: CSV with values rounded as shown in the UI

**Problem (UAT):** the CSV has exact values such as `67305067.70000000`, which confused a tester.

**Change:**
- In `ui/csv_export.py`, `to_csv_bytes(columns, rows, rounded=True)` rounds each number column with the
  same rule as the screen: `numfmt.column_decimals`, so 0 or 2 decimals per column.
- Numbers stay numbers: no thousands separators, so spreadsheets can still sum them.
- Year, season, date and id columns stay as stored (the same rule as `table_view.number_columns`).
  The rule moves to `numfmt`, because the UI image has no pandas in that path.
- **UI:** "Download CSV" gives the rounded file, and a smaller "Exact values" button gives today's
  file (**D2**: rounded as the default).
- **Tests:** rounding per column, NaN and NULL, ids and years untouched, the formula-injection guard
  still applied, and the exact file unchanged byte for byte.

No LLM is involved, so there is no evaluation beyond the tests and one UAT question checked by hand
(crop totals show `67305068`).

## 5. I-15: rebuild on the latest patched base image

**Problem (SEC-H-02):** both images have 31 high or critical CVEs, all in Debian 12 packages of
`python:3.13.18-slim-bookworm`. 16 of them have a fix.

**Steps:**
1. Find the newest `python:3.13.x-slim-bookworm` tag on Docker Hub. Pin it in `docker/Dockerfile`
   (`ARG PYTHON_IMAGE`) and `docker-compose.e2e.yml` **by tag and digest** (`@sha256:...`), so rebuilds
   are reproducible. Update `tests/test_docker_files.py` if it checks the pin.
2. Build both images locally and run `trivy image --severity HIGH,CRITICAL` (0.57.1, as in Module 7).
3. If fixable findings remain because the upstream image lags Debian, add
   `apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*` to the base stage and rescan.
4. Accept and document the CVEs with no Debian fix (zlib minizip, SQLite), with the reasoning from
   Module 7. Record the before and after counts in `docs/results/module8_changes.md`.
5. Run the local e2e (`docker-compose.e2e.yml`, stub LLM) and pytest.
6. The owner runs `infra/deploy.sh` with the instance stopped. The new images start with the instance on
   demo day, and `scripts/cloud_session.py --only deploy` plus one e2e run confirm them.
   - Staying on bookworm (Debian 12) is the brief, and Debian 13 "trixie" is out of scope.

## 6. UI polish: options only, nothing built yet

| Option | What | Effort | Notes |
|---|---|---|---|
| A. Example questions per dataset | 3-4 clickable chips under the dataset picker that fill the question box. Use the README's "Try these questions", already checked against the gate and the data | small | Helps first-time users (P2 relied on the suggested questions) |
| B. Cleaner answer card | Headline answer first (number or one line), then tabs **Chart / Table / SQL**, and the gate score, timings and request id in a collapsed "Details" | medium | Reduces clutter on phones (P2: "navigating some features") |
| C. Refusal card | Reasons from item 1, plus a "Switch to ipl" button that re-asks on the suggested dataset | small, after item 1 | Completes I-10 in the UI |
| D. Dataset description | One line under the picker: what is in the dataset and which years it covers (e.g. "crop: India, 1997-2015, state / district / crop / season") | small | Prevents out-of-range questions |
| E. Mobile layout check | Test at phone width and fix overflow in tables and captions | small | One tester used a phone |

Recommendation: A + C + D first (small, directly from UAT), then B if time allows. **D3:** pick options.

## 7. Order of work and commits

1. `features.analyse_question` refactor with the identical-features regression test (no behaviour change).
2. `refusal.py` with its tests, then the offline reason and suggestion evaluation, written to
   `docs/results/module8_changes.md`.
3. The service and API `refusal` field, dataset pre-opening (if D1 is approved) and the log fields, with
   their tests.
4. The CSV rounding (I-13) and its tests.
5. The prompt rule (I-11) and the olist note (I-12), with tests on the prompt text. Then **one Groq day**
   for the before and after dev, e2e and demo run.
6. Base image pin and trivy rescan (I-15), local e2e.
7. The UI changes chosen under D3.
8. Docs: `module8_changes.md`, the user guide's troubleshooting and FAQ sections, the README limitations,
   the handoff, the milestones, and the demo checklist with new refusal screenshots.
9. The owner deploys (instance stopped); demo day.

## 8. Owner decisions (2026-12-11)

- **D1: yes.** Open all four datasets at API start-up, and measure the API's memory after start-up
  (t3.small: 2 GB; the API used about 465 MiB in Module 7). If it goes above about 1 GB, report to the
  owner before keeping the change.
- **D2: yes.** The rounded CSV is the default, and exact values are the second button.
- **D3: build A, C and D.** E is a check only, not a build. B is skipped unless everything else is done
  by Sunday 13 Dec.
- **D4: yes, as proposed.** Suggest a dataset when its P >= 0.5 and higher than the current dataset's.
  Tighten the bar only if the dev check shows more than 5% wrong suggestions.

## 9. Risks

- **Over-eager reasons.** The `no_match` reason names words the gate didn't recognise, but the gate may
  have refused for another reason, so the message could blame the wrong word. Mitigations: show at most
  3 words, phrase it as "don't match any column or value" rather than "is the problem", and the dev
  check above.
- **The tie rule could change correct answers** (extra rows) or make the SQL invalid. The before and
  after run and the ship rule guard against this.
- **Wrong suggestions mislead the user**, who might then trust an answer from the wrong dataset. The
  ship target is wrong suggestions at most 5%, and a suggestion is only a button: the user re-asks
  knowingly.
- **A base-image upgrade could break a dependency** (e.g. libgomp for XGBoost). pytest, the local e2e and
  the trivy rescan run before any deploy.
