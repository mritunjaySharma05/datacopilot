# DataCopilot

**Ask questions about your CSV files or SQL databases in plain English or Hinglish, and get verified answers with charts and the exact SQL used.**

> Capstone project, Saras AI Institute · Author: Mritunjay Sharma · Supervisor: Akshay Taneja

## Why DataCopilot?

AI data tools often run LLM-generated queries without checking them, which can return wrong numbers that *look* right. DataCopilot focuses on **reliability**:

- The LLM **only writes SQL**. It never calculates.
- A **validator** checks every query for schema correctness and read-only safety before it runs.
- An **ML classifier** detects questions the data can't answer, so the system declines instead of guessing.
- Every answer shows the **SQL used** so users can verify it.

## Features (planned)

| Feature | Status |
|---|---|
| CSV / Excel upload (DuckDB) | Planned |
| SQLite / PostgreSQL connection | Planned |
| English + Hinglish questions | Planned |
| Automatic dataset insights | Planned |
| Answerability classifier | Done |
| SQL validation (schema + read-only) | Done |
| Auto chart selection (Plotly) | Planned |
| Cloud deployment (Docker, AWS/GCP) | Planned |

## Architecture

![Architecture](docs/architecture/architecture.png)

Flow: **UI → FastAPI → answerability check → LLM writes SQL → validator → executor (DuckDB / database) → explainer (chart + answer + SQL)**

## Tech stack

Python · Pandas · DuckDB · SQLite / PostgreSQL · SQLAlchemy · scikit-learn / XGBoost · Ollama (open-source LLMs) · sqlglot · FastAPI · Streamlit · Plotly · Pytest · Docker · AWS / GCP

## Evaluation

- **BIRD** text-to-SQL benchmark (dev set)
- Custom CSV, Hinglish, and unanswerable question sets
- Main comparison: baseline LLM pipeline vs validated pipeline (wrong-answer rate, execution accuracy, correct refusals)

## Project status

Modules 1–4 submitted (Module 4 report: [DataCopilot_Module4_Submission.pdf](docs/reports/DataCopilot_Module4_Submission.pdf)). Module 5 (cloud deployment and validation) done, report in [docs/reports/](docs/reports/DataCopilot_Module5_Submission.pdf): on the 90 Module 4 test questions, Groq gpt-oss-120b scores 51.1% vs Ollama 33.3% strict (exact McNemar p = 0.0004; [details](docs/results/groq_vs_ollama.md)). Module 6 (end-to-end integration) done, report [DataCopilot_Module6_Submission.pdf](docs/reports/DataCopilot_Module6_Submission.pdf): end-to-end checks 8 of 8 locally and in the cloud; on the new dev set, strict accuracy 13 -> 29 of 30 with domain notes and name lookup; post-freeze check on the 90 test questions, strict 51.1% -> 55.6% (p = 0.39), relaxed 61.1% -> 73.3% (p = 0.013) ([integration report](docs/results/integration.md)). Module 7 (testing and validation) done, report [DataCopilot_Module7_Report.pdf](docs/reports/DataCopilot_Module7_Report.pdf) (slides: [DataCopilot_Module7_Slides.pdf](docs/presentation/DataCopilot_Module7_Slides.pdf), [draft final report](docs/reports/DataCopilot_Draft_Final_Report.pdf)):
- **Test cases:** 60, of which 59 pass. The 1 failure, FT-GATE-06, is a known false refusal.
- **Automated tests:** 702 pass.
- **Speed and load:** on the live site the server p95 is 1.95 s, with 0 errors under load.
- **Security:** 2 defects found and fixed (file access through SQL, no query timeout). The injection, secret and dependency scans pass.
- **UAT:** 4 external testers completed 26 of 29 tasks (90%), with a mean SUS of 76.9.
- **Gate:** a retrained answerability gate was evaluated and not deployed.

Details: [testing report](docs/results/module7_testing.md), [UAT results](docs/testing/uat/UAT_RESULTS.md), [user guide](docs/deployment/USER_GUIDE.md). Next: Module 8 (final report, presentation, live demo). Progress per module: [docs/planning/milestones.md](docs/planning/milestones.md).

## Module 4 results

- **Answerability classifier:** XGBoost on 23 hand-made features; **87.2%** accuracy on the test split, **86.7%** on a human held-out set.
- **Answerability gate:** unanswerable questions given an invented answer drop from **68 to 10** (of 90); end-to-end accuracy rises from **28.9% to 57.8%** (exact McNemar p < 0.0001).
- **BIRD** (300-question dev sample): validated **52.3%** vs baseline **51.0%**, not significant (p = 0.125).

![Answerability gate](docs/results/figures/gate.png)

More: [report (PDF)](docs/reports/DataCopilot_Module4_Submission.pdf) · [one-page summary](docs/results/module4_summary.md) · [model card](docs/results/MODEL_CARD.md) · [notebook](notebooks/module4_model_development.ipynb) · [figures](docs/results/figures/)

## Deployment

Module 5: Docker + AWS (Sydney), HTTPS with login, CloudWatch logging. [Architecture](docs/deployment/ARCHITECTURE.md) · [Deployment guide](docs/deployment/DEPLOYMENT_GUIDE.md) · [User guide](docs/deployment/USER_GUIDE.md) · [Module 5 report (PDF)](docs/reports/DataCopilot_Module5_Submission.pdf)

Module 6 (integration): [integration report](docs/results/integration.md) · [demo checklist](docs/demo/DEMO_CHECKLIST.md) · [Module 6 report (PDF)](docs/reports/DataCopilot_Module6_Submission.pdf)

Module 7 (testing): [testing report](docs/results/module7_testing.md) · [optimization](docs/results/module7_optimization.md) · [UAT results](docs/testing/uat/UAT_RESULTS.md) · [test cases](docs/testing/test_cases.csv) · [Module 7 report (PDF)](docs/reports/DataCopilot_Module7_Report.pdf) · [slides (PDF)](docs/presentation/DataCopilot_Module7_Slides.pdf)

## Project structure

```
datacopilot/
├── docs/            # Proposal, charter, architecture, weekly reports
├── src/datacopilot/ # Application code (api, pipeline, ui)
├── data/            # raw / processed data and benchmarks (large files not committed)
├── notebooks/       # EDA and experiments
├── tests/           # Pytest tests
├── scripts/         # Helper scripts (download data, run evaluation)
└── docker/          # Docker and deployment files
```

## Quick start (development)

```bash
git clone https://github.com/<your-username>/datacopilot.git
cd datacopilot
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
pytest
```

## Roadmap

See [docs/planning/milestones.md](docs/planning/milestones.md).

## License

MIT
