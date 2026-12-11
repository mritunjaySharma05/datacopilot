# Module 7: optimization

What was optimized in Module 7, on what evidence, and with what result. The details are in
`module7_testing.md` (measurements) and `module7_gate_optimization.md` (the gate experiment).
The rule throughout: measure first, change only what the measurements point to, and keep the
test and held-out sets out of every decision.

## 1. Where the time and cost go (measured, live site, 2026-12-11)

| Stage (server, 30 questions) | mean | share of total |
|---|---|---|
| LLM (Groq) | 0.58 s | ~80% |
| open dataset | 0.11 s | ~15%, almost all on the first use of a dataset after a start |
| SQL (validate, run, explain) | 0.03 s | ~4% |
| gate | 0.007 s | ~1% |
| **total** | 0.72 s (p95 1.95 s; client p95 3.31 s) | |

- **CPU:** peak 10.5% on the t3.small. **Memory:** api about 465 MiB of 1.9 GB.
- **Throughput:** set by Groq's free plan (8,000 tokens/min, 1,000 requests/day), not by the server.
  No 5xx and no 429 at 1-3 clients.
- **Tokens:** 1,737 per LLM question on average (1,519 prompt, mostly the schema; 218 completion).

**Conclusion:** latency is already within target (p95 < 5 s) and the server is nearly idle, so
speeding up our own code would gain almost nothing. Three things were worth improving: correct
refusals (the gate), safety (the SQL surface) and the cost of running at all (instance hours).

## 2. Optimizations made

| Area | Change | Before | After | Evidence |
|---|---|---|---|---|
| Security | Validator rejects file, table and system functions; DuckDB external access off and configuration locked | `read_text('/etc/hosts')` ran through generated SQL | All 19 probes rejected; DuckDB refuses file access even when called directly | SEC-D-01, `2609d3a` |
| Robustness | 60 s DuckDB query timeout via `conn.interrupt()` | A runaway cross join ran 68 s | Interrupted at the limit; the connection stays usable | SEC-G-01, `2609d3a` |
| Observability / cost | Groq / Ollama token counts per request (response and log line, summed over the retry) | Cost per question unknown | 1,737 tokens per LLM question; cost table in PERF-06 | `db39e32`, 55 / 55 live LLM log lines |
| Operations / cost | `infra/deploy.sh` stages a new version while the instance is **stopped**; one script runs every cloud test | Images built while the instance ran; cloud checks run by hand | Build time costs no instance hours; one 22-minute test run covered 12 cloud cases plus the deploy check | `16789c3`, `cf79ce7`, cloud session 2026-12-11 |

## 3. Optimization tried and not deployed: the answerability gate

The gate (XGBoost, 23 features) falsely refuses some ordinary questions. Full report:
`module7_gate_optimization.md`.

- All choices were made on a new 80-question gate dev set. The fixes tried were a metric-word
  lexicon, ignoring id / code tokens, looser spelling match, splitting hyphens, the name lookup as a
  feature, and the threshold. The winner, the metric-word lexicon with threshold 0.55, took gate dev
  accuracy from **60 to 71 / 80** (false refusals 13 -> 7, false accepts 7 -> 2).
- The one final measurement gave test 157 -> **163 / 180** (exact McNemar p = 0.26, not significant) and
  held-out 26 -> **26 / 30**. Test false refusals stayed at 12; the gain came from fewer false accepts.
- **Not deployed (owner decision, 2026-12-08).** After the measurement, the new gate refused the
  Hinglish Kohli demo question and the constant e2e questions. In the cloud session it would also have
  fixed only 1 of the 6 false refusals seen in PERF-02.

What this taught:
- A dev-set gain is optimistic when the same person writes the dev set and the fix.
- Integration checks (demo and e2e questions) belong in the *selection* step, not after the final
  measurement.
- The PERF-02 refusals show the gate's real gaps are vocabulary the domain notes already know
  (champion, title, final) and names without accents ("Perez" vs stored "Sergio Pérez": P 0.21 vs
  0.97). They are not the metric words the experiment targeted.

## 4. Considered and not done (with the reason)

| Option | Why not |
|---|---|
| Larger instance or more API workers | CPU peaked at 10.5%; Groq's limits bind first |
| Caching answers | Questions rarely repeat exactly, and a cache would serve a stale answer if the SQL step is fixed later; latency is already within target |
| Smaller prompts (send only the relevant tables) | Would raise the Groq-limited throughput (olist uses ~2,500 tokens per question), but risks wrong SQL when a needed table is cut; needs its own accuracy evaluation (future work) |
| Retrying on Groq 429 inside the API | The user sees "try again in N s" immediately instead of a hanging page; no 429 occurred at the tested load |
| Pre-opening all datasets at start-up | Saves up to 2 s on the first question per dataset. The demo checklist already includes a warm-up question; cheap to add later if UAT shows it matters |

## 5. Next steps (after Module 7)

1. Gate vocabulary from the domain notes, and accent-insensitive word matching in the gate's features.
   Select on gate dev **plus** the demo and e2e questions; measure once.
2. Schema pruning for the widest datasets, evaluated on the dev sets, to cut tokens per question.
3. Rate limiting on the login (SEC-A-04) if the site is ever opened beyond demo and UAT users.
