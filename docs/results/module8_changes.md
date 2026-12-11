# Module 8: changes and their checks

Plan and owner decisions: `docs/notes/module8_plan.md`. Every check here uses only the dev, e2e and demo
questions; the test and held-out sets are not used. The gate model and its features are unchanged.

## I-10: refusal reasons and dataset suggestion

**What changed**
- `features.analyse_question` returns the words behind the gate's features: unmatched words, write
  verbs, opinion words, outside-knowledge cues, and the years and the data's year range.
  `extract_features` is a thin wrapper around it.
  - **Regression check:** 131 questions were each scored against all four datasets (524 rows): the
    Module 6 dev, gate dev, demo and e2e questions plus the Module 7 / UAT refusals. Every feature value
    (default and Module 7 options) and every gate P is **identical** before and after.
- `pipeline/refusal.py` gives reasons in priority order: `write_request`, `out_of_range`,
  `outside_knowledge`, `opinion`, `no_match` (at most 3 words, Hinglish fillers skipped), and `unclear`.
  A write request also catches Hinglish phrases ("hata do", "mitao"); this affects the reason only,
  not the gate.
- On a refusal, the question is scored against the other datasets. A dataset is suggested if its
  **P >= 0.8**, it is higher than the current dataset's P, and the question is not a write request.
  The suggestion comes first in the message.
- The API keeps `message` and adds `refusal: {reasons: [{code, text, words}], suggestion: {dataset,
  p_answerable} | null}`. The log line gains `refusal_reasons` and `suggested_dataset`.
- **D1:** the API opens all four datasets at start-up (`DatasetStore.open_all`, FastAPI lifespan), and
  logs a `startup` line.

- **"Did you mean ...?"** (owner request, 2026-12-11): when an unmatched word is a stored value written
  differently, the no-match reason names that value. The name lookup finds these, ignoring case and
  accents (e.g. "perez" -> 'Sergio Pérez'), and at most 2 values are named per word. Names are left out
  when another dataset is suggested.
  - **Dev check:** 1 case, the Perez question (dev-019), and its value is the one in the gold SQL. No
    unanswerable question gets a name hint. Before the "no names with a suggestion" rule there was one
    more: an olist question asked on f1 was offered f1's 'São Paulo Grand Prix'.
  - **Limit:** a word typed *with* an accent ("kerála") is split by the gate's ASCII tokenizer, so it gets
    no hint. The common case, typing without the accent, works.

**Dev check** (`scripts/eval_refusals.py`; full table in `docs/results/module8_refusals.md`)

| Check | Result | Target |
|---|---|---|
| First reason matches the label, on the 25 unanswerable gate dev questions the gate refuses | **20 / 25 (80%)** | >= 80% |
| First reason matches the label, all 32 (including 7 the gate accepts, where no reason is shown) | 24 / 32 (75%) | - |
| Write-request reason on a question that is not a write request | **0** | 0 |
| Wrong dataset suggestions, of 253 refusals | **2 (0.8%)** | <= 5% |
| Right suggestion when an answerable question is asked on the wrong dataset and refused | 112 of 207 (none for the rest) | - |

- **The bar was raised from 0.5 to 0.8 on this dev check (D4).** At 0.5 there were 13 wrong
  suggestions (5.1%). At 0.8 there are 2 (0.8%), while right suggestions fell from 139 to 112. The
  same dev questions chose the bar and measure it, so these numbers are optimistic.
- **The remaining reason misses** are topic words the gate's lists don't know ("budget", "employees",
  "MSP", "friendliest"). They show as `no_match` or `unclear`, which is still true, just less specific.
  No word list was added for them, to avoid fitting the dev set.

Messages for the Module 7 and UAT refusals (crop, olist, f1 and ipl):

| Question (dataset, P) | New message |
|---|---|
| kon se state me sabse zyada haldi turmeric hoti hai (crop, 0.15) | These words don't match any column or value in the crop data: 'haldi', ... |
| Which team won the IPL in 2008? (olist, 0.16) | This looks like a question for the ipl dataset. The olist data covers 2016-2018; 2008 is outside that range. ... |
| How many Grand Prix races has Perez won? (f1, 0.21) | ... don't match ...: 'perez'. |
| List the IPL champion of every season. (ipl, 0.12) | ... don't match ...: 'champion'. |
| Delete all rows for Kerala (crop, 0.00) | DataCopilot only reads data; it can't delete, change or add rows. |
| best f1 driver of all time (f1, 0.16) | Words like 'best' ask for an opinion; the data can answer measurable questions ... |
| Who will win in F1 2030? (f1, 0.32) | The f1 data covers 2014-2026; 2030 is outside that range. |

**D1 memory** (local Docker on a MacBook M2, arm64, stub LLM, 2026-12-11)
- API container after start-up with all four datasets open: **707 MiB**. After 300 stub requests: 701 MiB.
  Below the 1 GB limit the owner set.
- **Breakdown in the container:** about 203 MiB after imports; olist +10 MiB; ipl +363 MiB (ball-by-ball
  deliveries and their name index); f1 and crop +9 MiB. Opening all four takes 1.3 s. Lazy opening
  reaches the same total once every dataset has been used, so pre-opening adds no memory; it only moves
  the cost to start-up.
- **Cold first question fixed (I-8):** with the stub LLM, the 1-client p95 fell from 367 ms (Module 7
  PERF-03, cold opens) to 20 ms.
- The cloud (x86) figure in Module 7 was about 465 MiB with all four in use. It is rechecked with
  `docker stats` after the Monday redeploy.

## I-13: CSV rounded as shown on screen

**What changed**
- `csv_export.to_csv_bytes(columns, rows, rounded=True)` rounds each number column with the screen's
  rule (`numfmt.column_decimals`: 0 or 2 decimals per column).
- Values stay numbers, with no thousands separators, so a spreadsheet can still add them.
- Year, season, date, month and id columns stay as stored. That rule moved from `table_view` to
  `numfmt.is_raw_column`, so the table and the CSV share it.
- Text columns, text and number mixed in one column, and NULL / NaN are left alone. The formula-injection
  guard still applies.
- **UI (D2):** "Download CSV" gives the rounded file. A smaller "Exact values" button gives the unrounded
  file (`..._exact.csv`), byte for byte as before.

**Check:** tests only, no LLM. The UAT example `67305067.70000000` is now `67305068` in the rounded file,
and stays `67305067.7` in the exact one.

## I-15: patched base image

**What changed**
- `docker/Dockerfile` and `docker-compose.e2e.yml` pin `python:3.13.18-slim-bookworm` **by digest**
  (`sha256:f0fa218d...`, Docker Hub's 2026-11-24 rebuild). 3.13.18 is still the newest 3.13 patch on
  bookworm. The local copy used in Module 7 was the 2026-11-05 build.
- The base stage runs `apt-get update && apt-get upgrade -y`, because the 2026-11-24 rebuild still had
  the same Debian package versions (12.15): the 16 fixable findings stayed after re-pinning alone. The
  result depends on the build date, so the scan below records this build.

**trivy 0.57.1, HIGH / CRITICAL** (both images, 2026-12-11)

| Build | Total | Critical | With a Debian fix | Secrets |
|---|---|---|---|---|
| Module 7 (SEC-H-02) | 31 | 2 | 16 | 0 |
| New digest only | 31 | 2 | 16 | 0 |
| **New digest + `apt-get upgrade`** | **15** | 2 | **0** | 0 |

**What remains, with no Debian fix yet:**
- zlib CVE-2023-45853 (critical). It is in minizip, which the app does not use.
- SQLite: CVE-2025-7458 (critical) plus 4 high (FTS5, session changesets, a heap overflow). The app only
  sends one validated SELECT over its own read-only file, and doesn't use FTS5 or sessions.
- ncurses, systemd / udev, gzip, acl, perl-base: none are used at run time by the app's processes.
- Both containers run as a non-root user, and only Caddy is exposed (80 / 443).

Accepted for the demo, as decided in Module 7.

**Checks on the new images**
- Local e2e (`docker-compose.e2e.yml`, stub LLM): **8 / 8 pass** (health, answer, refusal, invalid SQL,
  rate limit, LLM error, API down and restart, log lines).
- pytest passes.
- API memory after the e2e run: 518 MiB.
