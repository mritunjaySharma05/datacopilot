# DataCopilot

**Ask questions about data in English or Hinglish and get answers you can check. The LLM only writes SQL; the database computes every number.**

> Capstone project, Saras AI Institute · Author: Mritunjay Sharma · Supervisor: Akshay Taneja

![DataCopilot answering a Hinglish question](docs/assets/screenshot_answer.png)

*"Punjab mein wheat kitna hua?" The answer comes with the SQL that produced it, the names matched in the data, the gate score and timings.*

---

## Why DataCopilot?

Chatbots answer data questions, but they can invent numbers that look right, and you can't tell when. DataCopilot is built so that every answer can be traced and checked:

- **The LLM never calculates.** It only writes SQL, and the database (DuckDB, or SQLite for olist) computes the answer.
- **An ML gate refuses unanswerable questions** (outside knowledge, opinions, write requests) before the LLM is called.
- **A validator allows only one read-only SELECT**, and the database itself is locked down.
- **Every answer shows its SQL**, the names it matched and a CSV download.

## How it works

![Architecture](docs/architecture/architecture.png)

| Step | What happens |
|---|---|
| 1. Question | The user picks a dataset and asks in English or Hinglish |
| 2. Gate | An XGBoost classifier scores P(answerable); below 0.5 the question is refused in about 0.01 s, with no LLM call |
| 3. Context | Schema, domain notes and name lookup that ignores case and accents ("perez" → "Sergio Pérez") |
| 4. LLM | Groq gpt-oss-120b writes SQL, with one retry on error |
| 5. Validator | sqlglot checks schema and read-only safety; file and system functions are blocked |
| 6. Database | DuckDB (or SQLite for olist) runs the query: read-only, 60 s timeout, 1,000-row cap; DuckDB external access off |
| 7. Answer | A big number, chart or table, plus the SQL, matched names and a CSV download |

## Key results

| What | Result |
|---|---|
| End-to-end correct answers (180-question test set) | **28.9% → 57.8%** with gate + validator (McNemar p < 0.0001) |
| Invented answers to unanswerable questions | **68 → 10** of 90 |
| Answerability gate accuracy | **87.2%** test, **86.7%** human held-out |
| LLM choice | Groq gpt-oss-120b **51.1%** vs local Ollama 33.3% strict (p = 0.0004) |
| Domain notes + name lookup | Relaxed accuracy **61.1% → 73.3%** (p = 0.013) |
| BIRD benchmark (300-question dev sample) | 52.3% vs 51.0% baseline (not significant, p = 0.125) |
| Latency, live AWS site | Server p95 **1.95 s**, browser p95 3.31 s |
| Testing | 60 test cases: **59 pass**, 1 known false refusal; **702** automated tests |
| Security | 2 defects found and fixed; injection, secret and dependency scans pass |
| User acceptance | 4 external users, **26 of 29 tasks (90%)**, mean SUS **76.9** |

Non-significant results are reported as such. The test set was never used for tuning. The held-out set was used once for one modelling decision (dropping `n_words`), so its numbers are treated as optimistic.

## Features

| Feature | Status |
|---|---|
| Four datasets: olist (e-commerce), ipl (cricket), f1 (Formula 1), crop (Indian crop production) | Done |
| English and Hinglish questions | Done |
| Answerability gate (XGBoost) | Done |
| Read-only SQL validator + DuckDB lock-down | Done |
| Name lookup for lowercase and unaccented names | Done |
| Automatic chart choice (number, bar, line, scatter, table) | Done |
| CSV export | Done |
| FastAPI service + Streamlit UI | Done |
| AWS deployment with HTTPS, login and logging | Done |
| Refusal reasons and dataset suggestions | Planned (Module 8) |
| File upload, PostgreSQL connection | Out of scope (scope lock, Module 2) |

## Tech stack

| Area | Tools |
|---|---|
| Data | Python, Pandas, DuckDB, SQLite |
| ML / LLM | XGBoost, scikit-learn, Groq gpt-oss-120b (Ollama as a local alternative), sqlglot |
| App | FastAPI, Streamlit, Plotly |
| Testing | Pytest, gitleaks, trivy, pip-audit |
| Deployment | Docker Compose, Caddy (HTTPS + login), AWS EC2, S3, SSM Parameter Store, ECR, CloudWatch, CloudFormation |

## Quick start

**Requirements:** Python 3.13, Docker, and a Groq API key (free plan) or Ollama.

```bash
git clone https://github.com/mritunjaySharma05/datacopilot.git
cd datacopilot
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # then set LLM_PROVIDER, GROQ_API_KEY, GROQ_MODEL
```

**Build the data** (raw data is not committed):

```bash
python scripts/download_datasets.py
python scripts/prepare_data.py
python scripts/build_questions.py --check
```

**Run the app:**

```bash
docker compose up --build          # API on :8000, UI at http://localhost:8501
docker compose down
```

**Run the tests:**

```bash
pytest
```

Keys and passwords live only in `.env` (never committed). Full setup, AWS commands and troubleshooting: [deployment guide](docs/deployment/DEPLOYMENT_GUIDE.md). How to use the app: [user guide](docs/deployment/USER_GUIDE.md).

## Documentation

| Module | Topic | Report | Details |
|---|---|---|---|
| 2 | Research and solution design | [PDF](docs/reports/DataCopilot%20–%20Module%202%20Research%20and%20Solution%20Design.pdf) | [planning](docs/planning/) |
| 3 | Data collection and preparation | [PDF](docs/reports/DataCopilot_Module3_Submission.pdf) | [data quality](docs/data_quality/) |
| 4 | Answerability model and experiments | [PDF](docs/reports/DataCopilot_Module4_Submission.pdf) | [summary](docs/results/module4_summary.md) · [model card](docs/results/MODEL_CARD.md) · [notebook](notebooks/module4_model_development.ipynb) |
| 5 | Cloud deployment | [PDF](docs/reports/DataCopilot_Module5_Submission.pdf) | [architecture](docs/deployment/ARCHITECTURE.md) · [Groq vs Ollama](docs/results/groq_vs_ollama.md) |
| 6 | End-to-end integration | [PDF](docs/reports/DataCopilot_Module6_Submission.pdf) | [integration report](docs/results/integration.md) · [demo checklist](docs/demo/DEMO_CHECKLIST.md) |
| 7 | Testing, optimization, UAT | [PDF](docs/reports/DataCopilot_Module7_Report.pdf) | [testing](docs/results/module7_testing.md) · [optimization](docs/results/module7_optimization.md) · [UAT](docs/testing/uat/UAT_RESULTS.md) · [test cases](docs/testing/test_cases.csv) · [slides](docs/presentation/DataCopilot_Module7_Slides.pdf) |
| 8 | Final report, presentation, live demo | [Draft final report](docs/reports/DataCopilot_Draft_Final_Report.pdf) | In progress |

Progress per module: [milestones](docs/planning/milestones.md).

## Project structure

```
datacopilot/
├── src/datacopilot/   # Application: api, pipeline (gate, validator, executor, explainer), ui
├── tests/             # Pytest tests (702)
├── scripts/           # Data download and preparation, evaluation, performance and cloud checks
├── models/            # Trained answerability gate
├── data/              # Question sets; raw and processed data are not committed
├── notebooks/         # EDA and model development
├── docker/            # Dockerfile and requirements
├── infra/             # AWS CloudFormation stack and deploy / start / stop scripts
└── docs/              # Reports, architecture, deployment, testing, results, presentation
```

## License

MIT
