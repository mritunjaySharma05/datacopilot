# Module 7: answerability gate optimization

2026-12-08. Plan: `docs/notes/module7_plan.md` section 6. Script: `scripts/optimize_gate.py`
(phase `select` on the gate dev set, phase `final` once on test and held-out). Raw numbers:
`module7_gate_selection.json`, `module7_gate_final.json`.

**Outcome: the candidate met the agreed ship rule but is not deployed.** Checks run after the final
measurement found two regressions outside the evaluation sets: a demo question and the constant end-to-end
test questions are now refused. **Decision (owner, 2026-12-08): keep the Module 4 gate** (option 1 in
section 6). The deployed gate stays `models/answerability.joblib`; the candidate is kept as the record of this
experiment in `models/answerability_candidate.joblib` (98 KB; not loaded by the app).

## 1. Problem and rules

The Module 4 gate (XGBoost, 23 features, threshold 0.5) falsely refuses ordinary questions with computed
metrics ("sixes", "economy", "yield"), short Hinglish and ids or typos, and lets some missing-column
questions through. Rules agreed before starting:

- All choices on the new **gate dev set** (`data/questions/module7_gate_dev.jsonl`, 80 questions, approved
  2026-12-08; provenance in `data/questions/README.md`). Models are fitted on the train split only, with the
  Module 4 procedure (grouped, stratified 5-fold CV over logistic regression, random forest and XGBoost).
- **Test and held-out sets are not used for any choice**; they are measured once at the end, before vs
  after, with exact McNemar tests on per-question correctness.
- Ship only if the gate dev set improves and test / held-out accuracy do not get worse.
- Constraint for every choice: no more unanswerable dev questions let through than the deployed gate (7).

## 2. Deployed gate on the gate dev set (before)

**60 / 80 correct**: 13 of 48 answerable questions refused, 7 of 32 unanswerable questions let through.

| purpose | deployed |
|---|---|
| derived_metric | 10 / 16 |
| lowercase_name | 7 / 8 |
| short_hinglish | 5 / 8 |
| unknown_token | 5 / 8 |
| plain | 8 / 8 |
| unanswerable | 25 / 32 |

Refused: dot balls, economy rate, fours, DNFs, onion / sugarcane yield, "wickets taken by bumrah",
"pant ke kitne chhakke?", "Leclerc ke kitne DNF?", "Kitne orders cancel hue?", a misspelt team and driver,
an order id. Let through: attendance, tyre compound, customer age, gender ratio, number of employees,
"best-looking jersey", "friendliest customer service".

## 3. Fixes tried (all optional `FeatureOptions` in `features.py`; defaults = Module 4 exactly)

| Variant | What it changes |
|---|---|
| metric words | `METRIC_WORDS` lexicon (cricket, F1, e-commerce, agriculture metrics written from domain knowledge, 99 words incl. Hinglish "chhakke", "fasal"); a word counts as matched only if the schema holds its raw data (e.g. "yield" needs production / area); new feature `n_metric_words` |
| codes removed | ids and codes (tokens with letters and digits: "R07", "AGRI-2231", hex ids) are left out of word matching; new feature `n_codes` |
| fuzzy 0.80 | spelling tolerance 0.85 -> 0.80 ("Alonzo", "Indains") |
| hyphens split | "best-looking" read as two words (opinion word found) |
| name lookup | new feature `n_name_words`: question words the Module 6 name lookup matches to stored values |
| combinations | metric + codes; all four; all four + name lookup |

Verified: with default options all 600 stored Module 4 feature rows are reproduced exactly, and the
retrained baseline scores 60 / 80 like the deployed model.

## 4. Selection on the gate dev set

Each variant retrained with the Module 4 CV search; threshold 0.5.

| Variant | Chosen model | CV macro F1 (train) | Dev correct | False refusals | False accepts |
|---|---|---|---|---|---|
| baseline (retrained) | xgboost | 0.886 | 60 / 80 | 13 | 7 |
| **metric words** | xgboost | 0.895 | **70 / 80** | 7 | 3 |
| codes removed | random forest | 0.890 | 58 / 80 | 16 | 6 |
| fuzzy 0.80 | xgboost | 0.866 | 64 / 80 | 9 | 7 |
| hyphens split | random forest | 0.893 | 59 / 80 | 16 | 5 |
| name lookup | xgboost | 0.883 | 62 / 80 | 12 | 6 |
| metric + codes | xgboost | 0.893 | 69 / 80 | 7 | 4 |
| all four | xgboost | 0.890 | 68 / 80 | 8 | 4 |
| all four + name lookup | xgboost | 0.888 | 68 / 80 | 8 | 4 |

- Chosen: **metric words** (XGBoost, 100 trees, depth 2, learning rate 0.1). The other fixes did not add to
  it; the name lookup adds little because the gate already matches lowercase names through the stored value
  vocabulary.
- Threshold sweep 0.30-0.70 on the dev set (same false-accept limit): **0.55** gives 71 / 80 (7 false
  refusals, 2 false accepts); 0.50 gives 70 / 80.
- Candidate on the dev set: **71 / 80** (derived_metric 13/16, lowercase_name 6/8, short_hinglish 8/8,
  unknown_token 6/8, plain 8/8, unanswerable 30/32).
- **The dev gain is optimistic.** The lexicon was written from domain knowledge, but the dev set was written
  around the same weaknesses, by the same author, on the same day.

## 5. Final measurement, run once (2026-12-08)

| Set | Deployed | Candidate | Only candidate right | Only deployed right | McNemar p (exact) |
|---|---|---|---|---|---|
| Test split (180: 90 answerable, 90 unanswerable) | 157 (87.2%) | **163 (90.6%)** | 13 | 7 | 0.263 |
| Human held-out (30) | 26 (86.7%) | 26 (86.7%) | 1 | 1 | 1.000 |

| Test split | Deployed | Candidate |
|---|---|---|
| False refusals (of 90 answerable) | 12 | 12 |
| False accepts (of 90 unanswerable) | 11 | **5** |
| missing_column caught | 12 / 20 | **17 / 20** |
| external_knowledge caught | 15 / 17 | 16 / 17 |
| out_of_range, subjective, write_request caught | 16/17, 19/19, 17/17 | unchanged |

Held-out: false refusals 3 -> 2, false accepts 1 -> 2 (human-004 now answered, human-021 now let through).

Reading:

- The ship rule is met: better on the gate dev set, not worse on test (+6) or held-out (0). The test gain is
  **not significant** (p = 0.26).
- **What improved on test is not what improved on dev.** On dev, false refusals fell 13 -> 7. On test they
  stayed at 12: six answerable questions are no longer refused, six others now are; three of those are
  just under the 0.55 threshold (P 0.52-0.54) and would pass at 0.50. The test gain comes from fewer false accepts (11 -> 5), mostly
  missing-column questions. The false-refusal fix does not generalise to the test split.

## 6. Regressions found after the final measurement (why it is not deployed)

Checks run after the final measurement, on questions outside every evaluation set:

| Question | Deployed P | Candidate P | Effect at 0.55 |
|---|---|---|---|
| "Virat Kohli ne kitne runs banaye?" (demo checklist step 7) | 0.94 | 0.49 | **refused** |
| "How many districts are there in Kerala? [e2e:bad-sql]" (constant e2e test question, all markers) | 0.72 | 0.35 | **refused**: e2e checks and the regression test `test_marker_questions_pass_the_real_gate_every_time` fail |
| "How many runs has Virat Kohli scored?" | 0.91 | 0.78 | answered |
| Other demo questions (rice, payment types, wheat by year, IPL 2016, F1 2023 wins, monthly orders) | 0.76-0.98 | 0.78-0.94 | answered |
| "Delete all rows for Kerala" | 0.00 | 0.01 | refused (correct) |

The candidate is *more* sensitive to an unknown token like "e2e" than the deployed gate: the Module 6
weakness (integration challenge 6) got worse, not better. Fixing this now would mean tuning after seeing the
test results, which the rules exclude. The candidate is therefore kept but not deployed.

Options for the owner:

1. **Keep the Module 4 gate** (current state) and report the candidate as an experiment that met the
   evaluation rule but failed integration checks.
2. **Ship the candidate** and change the e2e test questions and the Hinglish demo wording. Its test
   numbers are the ones above; the regressions would be documented as known.
3. **A second round** with the regressions added as gate dev cases (e.g. unknown-token variants of
   answerable questions). The test and held-out sets have now been used once for the gate, so a second
   final measurement would have to be reported as such (optimistic).

**Decision (owner, 2026-12-08): option 1.** The Module 4 gate stays deployed. The candidate is reported as
an experiment that met the evaluation rule (better on the gate dev set, not worse on test or held-out, test
gain not significant) but failed the integration checks. Lessons kept for the final report: the dev-set gain
was optimistic and did not transfer to false refusals on test; a gate change has to be checked against the
demo and end-to-end questions *before* the final measurement, so those checks are part of the selection
step in any future round. Nothing about the gate is tuned further in Module 7.

(Had the candidate been shipped, `scripts/make_figures.py` would have had to keep using the Module 4 bundle:
it reads the Module 4 feature table, which has no `n_metric_words` column.)

## 7. Reproduce

```bash
python scripts/optimize_gate.py select          # gate dev only; writes the candidate and the selection JSON
python scripts/optimize_gate.py final [--ship]  # once; refuses to run again while module7_gate_final.json exists
```
