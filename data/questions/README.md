# Evaluation question sets

Our own question sets for evaluating DataCopilot on the four Module 3 datasets
(`olist`, `ipl`, `f1`, `crop`). Built and validated by `scripts/build_questions.py`.

| File | Rows | Content |
|---|---|---|
| `csv_questions.jsonl` | 200 | 50 answerable questions per dataset (easy / medium / hard) |
| `hinglish_questions.jsonl` | 100 | Hinglish versions of 25 English questions per dataset |
| `unanswerable_questions.jsonl` | 200 | 50 per dataset, 10 of each unanswerable type |
| `hinglish_unanswerable.jsonl` | 100 | Hinglish versions of 100 unanswerable questions (25 per dataset, 5 of each type per dataset) |
| `human_heldout.jsonl` | 30 | Human held-out set: 15 answerable, 15 unanswerable, casual English and Hinglish. **Evaluation only** (see below) |
| `module6_dev.jsonl` | 30 | Module 6 dev set: new answerable questions for validating integration fixes (IPL champions, player names, controls). Never training or prompt examples (see below) |
| `module7_gate_dev.jsonl` | 80 | Module 7 gate dev set: new answerable and unanswerable questions for tuning the answerability gate. Never training data, never a final measurement (see below) |

## Row format (one JSON object per line)

| Field | Meaning |
|---|---|
| `id` | `olist-001` (English), `olist-001-hi` (Hinglish), `olist-u001` (unanswerable), `olist-u001-hi` (Hinglish unanswerable) |
| `dataset` | `olist`, `ipl`, `f1` or `crop` |
| `question` | The natural-language question |
| `gold_sql` | Reference SQL (`null` if unanswerable). Olist: SQLite dialect on `data/processed/olist.sqlite`. Others: DuckDB on the processed CSVs (table = file name, e.g. `ipl_matches`) |
| `gold_answer` | Result of running `gold_sql`: list of rows, floats rounded to 4 places (`null` if unanswerable) |
| `answerable` | `true` / `false` |
| `unanswerable_type` | `missing_column`, `out_of_range`, `external_knowledge`, `subjective`, `write_request`, or `null` |
| `difficulty` | `easy` / `medium` / `hard` (see below) |
| `split` | `train` / `test` |
| `source_id` | Hinglish sets only: id of the English original |

**Difficulty.** Answerable: easy = single filter / count, medium = group by / order /
aggregate, hard = joins (Olist), subqueries, window functions, multi-step logic.
Unanswerable (how hard it is to detect): easy = `write_request`, `subjective`;
medium = `missing_column`, `external_knowledge`; hard = `out_of_range` (needs the data
to see that a year or entity is absent).

## Splits: test questions are off limits

70% train / 30% test, stratified by dataset, answerable and unanswerable type, seed 42
(`datacopilot.questions.assign_splits`). Each Hinglish row (both Hinglish sets) inherits
the split, label, type and difficulty of its English original, so a question and its
translation never end up on different sides of the split.

**Never use test questions for prompt examples, few-shot selection, fine-tuning or
classifier training.** Load examples with `datacopilot.questions.train_examples()`,
which only returns train rows. Test rows are for final evaluation only.

## Rebuilding

    python scripts/build_questions.py          # re-run gold SQL, refresh answers + splits, validate
    python scripts/build_questions.py --check  # validate only (gold SQL re-run must match stored answers)

Needs `data/processed/` (run `scripts/prepare_data.py` first). Answers depend on the
processed data: if the raw data or cleaning changes, rebuild and review the diff.

## Human held-out set (`human_heldout.jsonl`)

30 questions written to look like real user input: lowercase, abbreviations ("avg",
"csk", "gp"), missing question marks, long chatty requests, and Hinglish with varied
spelling ("me" / "mein"). **They were drafted with AI help, then reviewed and edited by
the project author** (2026-11-18); they are not independent user questions, so results on
this set are a robustness check, not a measure of real-user performance.

- Ids `human-001` ... `human-030`, `split = "heldout"`, plus a `language` field
  (`en` / `hinglish`). Labels are the author's; `unanswerable_type` was assigned where the
  type was clear. human-027 (which crop a Rajasthan farmer should grow "given how prices
  have moved") is labeled `subjective` but also needs price data that does not exist.
- Gold SQL was written against `data/processed` and its answers are re-verified by
  `build_questions.py --check`, like the other sets.
- **Never use these rows for training, feature selection, model choice, threshold tuning
  or prompt examples.** They are not in `SET_FILES`, so `train_examples()` and
  `build_features.py` never see them; load them with `datacopilot.questions.load_heldout()`.
- Some questions paraphrase questions in the main sets (e.g. human-009 "avg review score?"
  vs olist-008, human-011 vs olist-009, human-001 vs ipl-018). The texts differ, but the
  intent overlaps, so the held-out set is not fully independent of the training data.

## Module 6 dev set (`module6_dev.jsonl`)

Written 2026-12-06 to validate the Module 6 integration fixes (per-dataset domain notes and the
name lookup) **without touching the test split or the human held-out set**. 30 answerable
questions, split `"dev"`, ids `dev-001`...`dev-030`, each with `language` (`en` / `hinglish`)
and `purpose`:

- `champion` (10): IPL season champions, runners-up, titles per franchise, final venue and player of
  the match. The final is the season's last match with `match_number` NULL; champion =
  `COALESCE(winner, eliminator)` (`docs/notes/module6_plan.md`).
- `player_name` (12): players and drivers named by surname, full name or in Hinglish, while the data
  stores initials or accents ("V Kohli", "RG Sharma", "Sergio Pérez").
- `control` (8): ordinary questions on all four datasets that must not get worse.

Gold SQL is hand-written; `build_questions.py` fills `gold_answer` and `--check` re-runs it, checks
the schema (all answerable, language and purpose tags) and rejects copies of any other set's
questions, including the held-out set. Some players also appear in held-out questions about other
statistics (sixes, economy, podiums); the dev questions ask different things, and held-out results
are never used to tune anything.

## Module 7 gate dev set (`module7_gate_dev.jsonl`)

**Provenance.** Written 2026-12-08 for the Module 7 gate optimization
(`docs/notes/module7_plan.md` section 6), drafted by the AI assistant and pending the owner's
approval before any gate run. Split `"gate_dev"`, ids `gdev-001`...`gdev-080`, each with `language`
(`en` / `hinglish`) and `purpose`. The gate has **not** been run on these questions yet.

| purpose | rows | what it targets (known gate weakness and where it was found) |
|---|---|---|
| `derived_metric` | 16 | computed metrics that are not column names: sixes, economy rate, strike rate, dot balls, DNFs, finishes in the points, fastest laps, yield, shares, delivery time, average order value (vocabulary gap, Module 4 held-out analysis) |
| `lowercase_name` | 8 | lowercase player / place names: "dhoni", "bumrah", "verstappen", "sao paulo", "karnataka" (vocabulary gap, Module 4) |
| `short_hinglish` | 8 | short Hinglish metric questions ("pant ke kitne chhakke?") (Module 4 held-out analysis) |
| `unknown_token` | 8 | ids, codes and typos in answerable questions: a match id, "R07", an order id, "2018-Q1", a zip prefix, "ref AGRI-2231", "Indains", "totl" (gate sensitivity, Module 6 integration challenge 6) |
| `plain` | 8 | ordinary aggregate questions of the kind that was falsely refused in Module 6 live checks |
| `unanswerable` | 32 | all five types on all four datasets (write_request 6, external_knowledge 7, missing_column 7, subjective 6, out_of_range 6), 10 in Hinglish |

48 answerable (12 per dataset), 32 unanswerable (8 per dataset); 18 Hinglish.

**How leakage was avoided.**
- Written fresh from the schema and the data, not from test or held-out questions. The assistant had
  seen about 12 test questions earlier (in the Module 6 post-freeze report); their templates (pole
  positions, team podiums, a driver's wins or points in one season, tosses, deliveries in a season)
  were not used.
- `build_questions.py --check` rejects exact copies of any other set's question (it caught 5 in the
  first draft, including one held-out question; all replaced).
- A content-word overlap check against every test and held-out question (Jaccard >= 0.4, printing
  only ids and scores, not the test text) flagged 20 more drafts across two rounds; all were replaced
  until none remained. The Hinglish draft of "matches per season" was dropped because its English
  form is a test question.
- Every answerable question has hand-written gold SQL; `build_questions.py` fills `gold_answer`,
  `--check` re-runs it and rejects answers with no value, so "answerable" is backed by data. Two
  drafts were corrected after checking the data (Odisha rice is recorded under Winter / Autumn /
  Summer, not Kharif; McLaren pit stops exclude red-flag stops over 120 s).

**Use.** Only for gate choices (features, metric-word lexicon, threshold), with the train split for
fitting. New training questions, if any, go into the train split with their own provenance note.
Test and held-out sets are measured once, after the choices are frozen.

