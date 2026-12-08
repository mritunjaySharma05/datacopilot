# Module 7 cloud test session: checklist

One session covers every "cloud" case in `test_cases.csv` except UAT. The instance runs about
**35-40 minutes**, which costs about $0.03 at $0.81 per running day. Everything that does not need the
instance (tests, image build, upload) is done **before** it starts.

## A. Before starting the instance (instance stopped; ~10-15 min)

| # | Run | Time | Expect |
|---|---|---|---|
| A1 | `aws login` | 1 min | Signed in (the scripts say "run 'aws login'" if not) |
| A2 | Start Docker Desktop | 1 min | `docker info` works (needed to build the images) |
| A3 | `git status && git pull && .venv/bin/pytest -q` | 2-3 min | Clean tree on `main`, all tests pass |
| A4 | `infra/deploy.sh` | 5-10 min | Ends with `instance is stopped: image <commit> is staged and starts with infra/start.sh` |

A4 builds and pushes the images for the current commit, with the security fix (file functions blocked,
DuckDB locked down, 60 s query timeout) and token logging. It also uploads the data and config to S3.
Every start reads that config, so the new version comes up with the instance; no instance hours are
used during the build.

Do not run other Groq jobs that day. The session sends about 65 questions to Groq (around 100k
tokens), paced under 6,000 tokens per minute.

## B. The session (instance running; ~35-40 min)

One line: it starts the instance, runs every check and **stops the instance even if a check fails**:

```bash
infra/start.sh && .venv/bin/python scripts/cloud_session.py; infra/stop.sh
```

| Step (printed as `== step`) | Cases | Time | Groq |
|---|---|---|---|
| `infra/start.sh` | first start pulls the new images | 3-5 min | - |
| deploy | running image tag = commit; FT-API-01 health | < 1 min | - |
| auth | SEC-A-01 login on `/`, `/api/health`, `/api/ask`, `/_stcore/health` (none / wrong / right); SEC-A-02 HTTP -> HTTPS | < 1 min | - |
| tls | SEC-A-03 Let's Encrypt certificate; TLS 1.2 / 1.3 accepted; TLS 1.0 / 1.1 and weak ciphers refused | < 1 min | - |
| network | SEC-B-01 inbound rules + port probe (only 80 / 443 open); SEC-B-02 S3 public-access block, anonymous GET / LIST denied | < 1 min | - |
| e2e | `scripts/e2e_check.py --target cloud` (answers, refusal, wrong login, log lines with `llm_tokens`) | 2-3 min | ~5 questions |
| latency | PERF-02: 30 fixed questions once (Module 6 dev + demo; no test / held-out) | 10-12 min | 30 |
| load | PERF-04: 1, 2, 3 clients x 5 questions; PERF-05 `docker stats` after each level | 10-12 min | 30 |
| logs | SEC-I-01 secrets / credentials in the session's CloudWatch logs; PERF-06 tokens per question | < 1 min | - |
| resources | PERF-05 CloudWatch CPU (5-minute points) over the session | < 1 min | - |
| `infra/stop.sh` | | 1 min | - |

The script prints pass / FAIL per case as it goes. If a step fails with an error, the script records it
and carries on. If the instance is still running, you can repeat one step with
`--only <step>`, e.g. `.venv/bin/python scripts/cloud_session.py --only tls`.

If **deploy** fails because the running tag is not the commit, the images were not staged. Run
`infra/deploy.sh` now (the instance is running, so it restarts the app), then
`.venv/bin/python scripts/cloud_session.py`.

### Optional, by hand, while `latency` runs (no extra instance time)

- **FT-UI-01:** open the site in a private browser window. Cancelling the login should give 401, a wrong
  password should be refused, and the right login should show the app. Note what you saw.
- **SEC-A-03, second opinion:** run the SSL Labs test on the hostname at https://www.ssllabs.com/ssltest/
  and tick "Do not show the results on the boards". It takes ~2 min; note the grade.

## C. After (instance stopped)

- `infra/status.sh` should show the instance `stopped`.
- Results are in `data/results/module7_cloud/<UTC time>/` (gitignored): `summary.md` (one row per case),
  `session.json` (all numbers) and `integration_cloud.md`. Secrets, the account id and the bucket name are
  replaced with `<...>` before anything is written.
- Send me the folder name plus anything you noted from the optional steps. I'll fill in
  `test_cases.csv` and the performance / security sections of `docs/results/module7_testing.md`, including
  the PERF-06 cost-per-question table (instance cost per hour, questions per hour within the Groq limits,
  tokens per question).

## What is not in this session

- **PERF-01 / PERF-03** (local Docker): `scripts/perf_check.py latency --target local --reps 3` with Groq, and
  `scripts/perf_check.py load --target local --clients 1,2,4,8 --per-client 20 --tokens-per-min 0` with
  the stub LLM.
- **Local security cases** (SEC-C, SEC-D-02, SEC-E, SEC-F, SEC-G-02, SEC-H): no instance needed.
- **UAT:** in its own window, which you set.
