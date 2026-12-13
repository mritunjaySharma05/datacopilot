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

## UI: dataset descriptions (D), example questions (A), refusal card (C)

**What changed** (UI files only)
- **D.** One line under the dataset picker says what the dataset holds and which years it covers. The
  years come from the data: olist 2016-2018, ipl 2008-2026, f1 2014-2026, crop 1997-2015.
- **A.** There are 3 example questions per dataset, as buttons that fill the question box. Each passes the
  deployed gate (P 0.57-0.98, checked offline) and has a checked answer (README "Try these questions",
  demo checklist). They sit in a "Try an example" expander, which is open only while no answer is shown.
  That way, on a phone the answer appears right under the Ask button.
- **C.** A refused question shows a card:
  - **With a suggested dataset:** the card leads with "This looks like a question for the ipl dataset",
    puts the reasons in a small "Why not olist" line, and shows a **Switch to ipl and ask again**
    button that changes the dataset and re-asks the same question.
  - **Without a suggestion:** the card shows the reasons and a tip to rephrase.
- The last result is kept in session state, so these buttons can rerun the page. Changing the dataset
  clears the old answer.

**E: phone-width check** (local Docker with the stub LLM, system Chrome via Playwright, 2026-12-11)
- **Sizes:** 390 x 844 (iPhone 12-15) and 360 x 740 (small Android).
- **Flow:**
  1. start;
  2. pick crop and use an example;
  3. get an answer;
  4. ask an IPL question on olist, which is refused, and the suggestion appears;
  5. Switch to ipl.
- **No horizontal overflow on any screen**: the page width equals the window width at both sizes. The
  Switch button is visible and works.
- **Fixed during the check:**
  - The example buttons were restyled from text-like to bordered buttons.
  - The examples moved into the expander, so the answer is no longer below them.
  - The refusal card with a suggestion was shortened.
- **Streamlit's "Deploy" toolbar button** showed when the page was opened on localhost. The owner
  approved `--client.toolbarMode=viewer` in the UI image's command (2026-12-11). Checked after the
  change:
  - the local stub stack starts with all three containers healthy;
  - the Deploy button is gone at 390 px;
  - e2e passes 8 / 8.
- **Known:** the longest example ("What was the total wheat production in each year from 2005 to
  2014?") is cut off with "..." on a 390 px button, but clicking it fills in the full question.

## UI visual polish (owner request, 2026-12-11)

**What changed** (UI files, `.streamlit/config.toml`, and one `COPY` line so the UI image gets the theme)
- **Theme:** `.streamlit/config.toml` sets a dark navy theme: primary `#F4A259`, background `#14213D`,
  cards `#1E2F55`, text `#F7F6F2`, matching the README banner. The UI image copies it to
  `/app/.streamlit/`.
- **Header:** the logo (cropped from the README banner, `src/datacopilot/ui/assets/logo.png`), the name
  "DataCopilot" and the tagline. The logo is also the page icon.
- **Sidebar:** a short About section: English or Hinglish, LLM writes SQL and the database computes,
  write requests are never run, SQL and CSV with every answer, and the 4 datasets. The model and the API
  URL moved into a collapsed "Technical details".
- **Dataset picker:** a segmented control with the 4 datasets instead of the dropdown. Clicking the
  selected one again keeps it selected.
- **Answer card (option B):** a bordered card with the headline (number or summary), then
  **Chart / Table / SQL** tabs. Chart is shown only when there is a chart. The CSV buttons sit under
  the table. The gate score, timings and request id are in a collapsed **Details** section. Refusal and
  failure cards also have Details.
- **Chart colour:** `#D9741F`, a deeper shade of the theme orange. Its contrast is 4.9:1 on the
  background, 4.1:1 on the card and 3.3:1 on white (if a viewer switches to light mode). The previous
  blue was 2.99:1 on the new card colour, and `#F4A259` itself would be 2.1:1 on white. Plotly's toolbar
  is hidden: it covered the first bar on phones, and the Table tab has the CSV download.

**Phone-width check, repeated at 390 x 844 and 360 x 740 (no horizontal overflow on any screen)**
- **What ran:** the local UI against a scratch API that runs the real service: gate, refusal reasons,
  DuckDB / SQLite and explainer. Only the SQL-writing step was replaced by fixed SQL for the screenshot
  questions, because Groq was busy with the I-11 / I-12 evaluation. The numbers shown come from the real
  data.
- **Flow:**
  1. start;
  2. crop, then the example "Which 5 states had the highest total rice production?" (bar chart,
     5 states, West Bengal first);
  3. the Table tab with the CSV buttons, and Details opened;
  4. olist with an IPL question: a refusal card with "This looks like a question for the ipl dataset"
     and the Switch button (visible).
- **Screenshots:** `data/results/module8_local/ui_screens/` (gitignored).
- **Tests:** UI tests were updated for the new selectors (segmented control, tabs, Details), plus one
  new test for the picker and the sidebar.

## UI layout redesign (owner request, 2026-12-12)

UI files only. The CSS is one `<style>` block in `app.py`, with no external assets; icons are
Streamlit's built-in Material icons.
- **Layout:** `layout="centered"`, a column of about 736 px on desktop. The About sidebar starts collapsed.
- **Header:** centred, with the logo tile, "DataCopilot" and the tagline.
- **Dataset cards:** 4 buttons, each with an icon, the name and its coverage ("Shop · 2016-18",
  "2008-2026", "2014-2026", "India · 1997-2015"). The selected card has an orange `#F4A259` border.
  On desktop they sit in one row; at 640 px and below, CSS wraps them 2 x 2. The one-line description
  stays under the cards.
- **Question bar:** a form with a text box and the Ask button on one row, in a rounded `#1E2F55` bar.
  Enter submits. The placeholder is the dataset's first example. An empty question sends nothing and
  shows a hint.
- **Example chips:** `st.pills` under the bar. Clicking one fills the bar and asks.
- **Answer card:**
  - "Answered from <dataset> data";
  - the bold summary (or the number tile);
  - Chart / Table / SQL tabs;
  - name hints;
  - a footer row: "Read-only SQL · <total s>" on the left, **Download CSV** (rounded) on the right;
  - the gate score, timings and request id in the collapsed Details section.

  The exact-values CSV (D2) moved to just under the table in the Table tab, so that the footer stays
  one row on a phone.
- **Refusal card:** unchanged in content, with rounded corners to match.

**Phone-width check** (local UI against the scratch API: the real service with fixed SQL, no Groq),
at 390 x 844 and 360 x 740:
- the cards wrap into 2 rows of 2 (175 / 160 px each);
- the bar keeps Ask on the same row;
- no horizontal overflow on the start, answer or refusal screens;
- the Switch button is visible.

At 1280 px: one row of 4 cards and a 736 px column. Screenshots: `data/results/module8_local/ui_screens_v2/`.

## UI closer to the mockup (owner request, 2026-12-12)

- **Header:** three small outlined chips under the tagline: "SQL shown", "Read-only", "CSV export"
  (Material icons check / lock / download; display-only disabled pills).
- **Numbered steps:** "1  Pick a dataset" above the cards and "2  Ask a question" above the bar, each
  with an orange-cream circle.
- **Dataset cards:** the icon is at the top left, with the title and subtitle left-aligned under it:
  E-commerce / Olist, Brazil; IPL cricket / Matches, balls; Formula 1 / Races, drivers;
  Indian crops / 1997-2015. The selected card keeps the orange border, and the cards are still 2 x 2
  on phones.
- **"What's in this data":** under the example chips, a collapsed `st.expander` (icon table_chart)
  with a dashed border and the same width as the question bar. Opened, it lists the selected dataset's
  tables and columns in monospace. It first shipped as an always-open dashed box and became an expander
  on 2026-12-12. Checked for all 4 datasets at 1280 / 390 / 360 px: collapsed at start, the same width
  and left edge as the bar (704 / 358 / 328 px), and no horizontal overflow when open.
  - **Source:** a new read-only endpoint, `GET /datasets/{name}/schema`, returns table and column names
    only (no sample values) from the same schema the gate and the prompt use. The UI gets it through
    `client.schema`, cached per session.
  - **Fallback:** if the API has no such endpoint, the box is left out.
- **Answer card:** "Answered from <dataset> data", the question in small muted text, the answer
  sentence in large bold (28 px; 21 px at 640 px and below, so it doesn't push the chart off a phone
  screen), then the tabs and the footer as before.
- **Checked** at 1280, 390 and 360 px: the cards are in 1 row on desktop and 2 x 2 on phones, there is
  no horizontal overflow on the start, answer or refusal screens, and the Switch button is visible.
  Screenshots: `data/results/module8_local/ui_screens_v3/`.

## I-11 and I-12: tie rule and English olist categories, shipped with a documented exception

**What changed** (committed earlier, `d604161`)
- **I-11:** a `TIE_RULE` in the SQL prompt. A "most / least / highest / lowest / top" question returns
  every row tied for first (`= (SELECT MAX(...))` or `RANK() = 1`), not `LIMIT 1`; "top N" keeps
  `LIMIT N`.
- **I-12:** an olist domain note. Categories are joined to `product_category_name_translation`, and
  the answer shows `COALESCE(english, portuguese)`.

**Evaluation** (Groq, SQL step only; dev, demo, e2e and UAT questions only; full report in
`docs/results/module8_eval.md`)
- **Run:** "after-first" mode (Groq's free plan caps tokens at 200,000 per day). Every question ran
  with the new prompt. The old prompt ran where the new one was wrong, plus on the 16 questions that
  had already run both arms.
- **New prompt:** 57 / 78 dev questions strict, 68 / 78 relaxed. **All 13 probes pass**: the UAT tie
  question (MI and CSK both returned), both English-category questions (`bed_bath_table`, no
  Portuguese names), every demo question and both e2e questions.
- **Ship rule not met as run:** 2 dev questions were right with the old prompt and wrong with the
  new one (gdev-002, gdev-048).

**Run-to-run check of those two** (3 runs per prompt; `docs/results/module8_rerun.md`)

| Question | Prompt | Strict | Relaxed | Answers |
|---|---|---|---|---|
| gdev-002 Bumrah economy rate (gold 7.34) | old | 0 / 3 | 1 / 3 | 7.53, 7.34, 7.26 (3 different queries) |
| | new | 0 / 3 | 3 / 3 | 7.34 each time (not rounded to 2 decimals) |
| gdev-048 season with most records (gold Kharif, 95,951) | old | 3 / 3 | 3 / 3 | Kharif, 95,951 |
| | new | 3 / 3 | 3 / 3 | Kharif, 95,951 |

**Decision (owner, 2026-12-12): ship both, with a documented exception.**
- **gdev-002:** the old prompt's correct answer in the main run was luck. Repeated, it varies (3
  different answers), while the new prompt gives the right value every time.
- **gdev-048:** the dropped count in the main run did not repeat (3 / 3 correct with the count).

Neither regression is caused by the changes. The main-run totals stay as measured, and the exception
is recorded here rather than re-scored.

**Limits:** these numbers come from one main run plus 3 repeats on two questions. Groq's answers vary
from run to run, so a single before / after run on a small dev set can show false regressions (and
false gains) of one or two questions.

## Final redeploy for the demo (2026-12-13 / 14)

The instance was started with `infra/start.sh` (owner request), then `infra/deploy.sh` ran with current
`main`.
- **First attempt:** failed in step 3/6. `pip install` timed out while building the linux/amd64 API
  image, under emulation on the M2 Mac. Nothing was pushed, and the site kept running the previous
  version.
- **Checked, not the cause:**
  - The pinned base digest is the multi-arch index (`sha256:f0fa218d...`, 2026-11-24 build, with a
    linux/amd64 manifest).
  - Every pinned package has a manylinux x86_64 wheel for Python 3.13.
- **Fix (`2ad3d29`):** `PIP_DEFAULT_TIMEOUT=120` and `PIP_RETRIES=5` in the base stage. No version
  changed.
- **Retry:** succeeded. Images `datacopilot/api` and `datacopilot/ui`, tag **`2ad3d291a207`** (= HEAD).
  The app restarted, and the site is live.

**1. trivy 0.57.1 on the exact deployed images** (pulled from ECR by digest, linux/amd64, Debian 12.15,
HIGH / CRITICAL). This record replaces the 2026-12-11 local scan.

| Image | ECR digest | High + critical | Critical | With a Debian fix | Secrets |
|---|---|---|---|---|---|
| api `2ad3d291a207` | `sha256:99afbafd82b3...` | 15 | 2 | **0** | 0 |
| ui `2ad3d291a207` | `sha256:5716975ca7f9...` | 15 | 2 | **0** | 0 |

The findings are the same 15 as the local scan: zlib CVE-2023-45853 (minizip), SQLite (CVE-2025-7458 and
4 high), ncurses, systemd / udev, gzip, acl and perl-base. None has a Debian fix yet. They are accepted
for the demo, as decided in Module 7 / I-15.

**2. API memory** (`docker stats` over SSM, about 2 min after start-up): the api container uses
**467.5 MiB** (24% of 1.9 GB). This is below the 1 GB limit (D1), with all four datasets opened at
start-up (`startup` log line: olist, ipl, f1, crop in 5.3 s). The ui uses 75.7 MiB and caddy 19.3 MiB.
The host has 947 MiB available. All containers are healthy.

**3. Cloud e2e** (`scripts/e2e_check.py --target cloud`): **7 / 7 pass**. Health (Groq gpt-oss-120b,
4 datasets); happy path (33 states); domain note (IPL 2016 champion, Sunrisers Hyderabad); name lookup
(Kohli 9,346 via 'V Kohli'); refusal (P 0.0027, LLM not called); wrong login (401 without a login or
with a wrong one); log lines (4 / 4, no secrets).

**4. Tie question on the live site:** "Which team has won the most IPL titles?" (ipl) is answered with
**Chennai Super Kings 5 and Mumbai Indians 5**. The summary says they "share the highest titles (5)",
and the SQL keeps ties with `HAVING COUNT(*) = (SELECT MAX(...))`. The gate P was 0.75, the total time
1.24 s and the tokens 2,103.

The instance is left **running** for the rehearsal and the demo.
