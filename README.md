<a id="readme-top"></a>

<div align="center">

<img src="docs/assets/datacopilot_banner.png" alt="DataCopilot: ask your data in English or Hinglish and get answers you can check" width="100%">

<img src="docs/assets/datacopilot_typing.svg" alt="Example questions typed in English and Hinglish, with their answers" width="100%">

![Python](https://img.shields.io/badge/Python-3.13-F4A259?style=flat-square&logo=python&logoColor=white&labelColor=14213D)
![DuckDB](https://img.shields.io/badge/DuckDB-SQL-F4A259?style=flat-square&logo=duckdb&logoColor=white&labelColor=14213D)
![AWS](https://img.shields.io/badge/AWS-deployed-F4A259?style=flat-square&labelColor=14213D)
![Tests](https://img.shields.io/badge/tests-702_passing-F4A259?style=flat-square&logo=pytest&logoColor=white&labelColor=14213D)
![License](https://img.shields.io/badge/license-MIT-F4A259?style=flat-square&labelColor=14213D)

[![Report](https://img.shields.io/badge/Read_the_report-14213D?style=for-the-badge&logo=adobeacrobatreader&logoColor=F4A259)](docs/reports/DataCopilot_Draft_Final_Report.pdf)
[![User guide](https://img.shields.io/badge/User_guide-14213D?style=for-the-badge&logo=gitbook&logoColor=F4A259)](docs/deployment/USER_GUIDE.md)
[![Slides](https://img.shields.io/badge/Slides-14213D?style=for-the-badge&logo=googleslides&logoColor=F4A259)](docs/presentation/DataCopilot_Module7_Slides.pdf)

<sub>Capstone project, Saras AI Institute · Mritunjay Sharma · Supervisor: Akshay Taneja</sub>

</div>

---

<details>
<summary><b>Table of contents</b></summary>

1. [Why DataCopilot?](#why-datacopilot)
2. [How it works](#how-it-works)
3. [Results](#results)
4. [Features](#features)
5. [Built with](#built-with)
6. [Quick start](#quick-start)
7. [Roadmap](#roadmap)
8. [Documentation](#documentation)
9. [Contact](#contact)
10. [Acknowledgments](#acknowledgments)

</details>

## Why DataCopilot?

Chatbots answer data questions, but they can invent numbers that look right, and you can't tell when.<br> DataCopilot gives each job to the part that can be trusted with it.

<table>
<tr>
<td width="50%" valign="top">
<b>No invented numbers</b><br>
The LLM only writes SQL. The database (DuckDB, or SQLite for olist) computes every answer.
</td>
<td width="50%" valign="top">
<b>Knows when to say no</b><br>
An ML gate refuses questions the data can't answer, before the LLM is even called.
</td>
</tr>
<tr>
<td width="50%" valign="top">
<b>Safe by design</b><br>
Only one read-only SELECT is allowed, and the database itself is locked down.
</td>
<td width="50%" valign="top">
<b>Checkable</b><br>
Every answer shows its SQL, the names it matched in the data, and a CSV download.
</td>
</tr>
</table>

**Four real datasets:**

| Dataset | What's inside | Size |
|---|---|---|
| `olist` | Brazilian e-commerce: orders, payments, products, sellers, reviews | 99,441 orders |
| `ipl` | Indian Premier League matches and ball-by-ball deliveries | 1,243 matches |
| `f1` | Formula 1 races, results, drivers and teams | 2014 to 2026 |
| `crop` | Indian crop production by state, district, crop and year | 246,091 rows |

> [!TIP]
> Ask in English or Hinglish: *"Kerala mein kitne districts hain?"* works just like *"How many districts does Kerala have?"*

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## How it works

<img src="docs/assets/datacopilot_pipeline.svg" alt="Animated pipeline: question, gate, LLM writes SQL, validator, database computes, answer" width="100%">

| Step | What happens |
|---|---|
| **Gate** | XGBoost scores P(answerable); below 0.5 the question is refused in about 0.01 s, with no LLM call |
| **Context** | Schema, domain notes and name lookup that ignores case and accents |
| **LLM** | Groq gpt-oss-120b writes SQL, with one retry on error |
| **Validator** | sqlglot checks schema and read-only safety; file and system functions are blocked |
| **Database** | DuckDB (SQLite for olist): read-only, 60 s timeout, 1,000-row cap; DuckDB external access off |
| **Answer** | A number, chart or table, with the SQL, matched names and CSV export |

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Results

| Measure | Result |
|---|---|
| End-to-end correct answers (180-question test set) | **28.9% → 57.8%** (McNemar p < 0.0001) |
| Invented answers to unanswerable questions | **68 → 10** of 90 |
| Answerability gate accuracy | **87.2%** test · **86.7%** held-out |
| LLM: Groq gpt-oss-120b vs local Ollama | **51.1%** vs 33.3% strict (p = 0.0004) |
| Domain notes + name lookup | Relaxed accuracy **61.1% → 73.3%** (p = 0.013) |
| Live latency on AWS | Server p95 **1.95 s** |
| Testing | **59 of 60** test cases pass · **702** automated tests |
| User acceptance (4 external users) | **90%** of tasks · SUS **76.9** |

> [!TIP]
> Non-significant results are reported too: BIRD 52.3% vs 51.0% (p = 0.125), and a retrained gate that was tested and not deployed. The test set was never used for tuning; the held-out set was used once for one modelling decision, so its number is treated as optimistic.

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Features

| Feature | Status |
|---|---|
| English and Hinglish questions on 4 datasets | Done |
| Answerability gate (XGBoost) | Done |
| Read-only SQL validator + DuckDB lock-down | Done |
| Name lookup (case- and accent-insensitive) | Done |
| Automatic charts: number, bar, line, scatter, table | Done |
| CSV export | Done |
| FastAPI service + Streamlit UI | Done |
| AWS deployment with HTTPS, login and logging | Done |
| Refusal reasons and dataset suggestions | Planned |
| File upload, PostgreSQL | Out of scope |

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Built with

[![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-FFF000?style=for-the-badge&logo=duckdb&logoColor=black)](https://duckdb.org/)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![XGBoost](https://img.shields.io/badge/XGBoost-1F6FB2?style=for-the-badge)](https://xgboost.ai/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?style=for-the-badge&logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![Groq](https://img.shields.io/badge/Groq-gpt--oss--120b-F55036?style=for-the-badge)](https://groq.com/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-FF4B4B?style=for-the-badge&logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Plotly](https://img.shields.io/badge/Plotly-3F4F75?style=for-the-badge&logo=plotly&logoColor=white)](https://plotly.com/python/)
[![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![AWS](https://img.shields.io/badge/AWS-232F3E?style=for-the-badge&logo=amazonwebservices&logoColor=white)](https://aws.amazon.com/)
[![Pytest](https://img.shields.io/badge/Pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)](https://pytest.org/)

<details>
<summary><b>Full stack by area</b></summary>

| Area | Tools |
|---|---|
| Data | Python · Pandas · DuckDB · SQLite |
| ML and LLM | XGBoost · scikit-learn · Groq gpt-oss-120b · Ollama (alternative) · sqlglot |
| App | FastAPI · Streamlit · Plotly |
| Testing | Pytest · gitleaks · trivy · pip-audit |
| Cloud | Docker Compose · Caddy · AWS EC2, S3, SSM, ECR, CloudWatch, CloudFormation |

</details>

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Quick start

```bash
git clone https://github.com/mritunjaySharma05/datacopilot.git
cd datacopilot
cp .env.example .env               # set LLM_PROVIDER, GROQ_API_KEY, GROQ_MODEL
docker compose up --build          # UI at http://localhost:8501
```

<details>
<summary><b>Build the data first</b> (raw data is not committed)</summary>

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python scripts/download_datasets.py
python scripts/prepare_data.py
python scripts/build_questions.py --check
```

</details>

<details>
<summary><b>Run the tests</b></summary>

```bash
pytest                             # 702 tests, offline
```

</details>

<details>
<summary><b>Deploy to AWS</b></summary>

See the [deployment guide](docs/deployment/DEPLOYMENT_GUIDE.md): CloudFormation stack, `infra/deploy.sh`, `infra/start.sh`, `infra/stop.sh`.

</details>

> [!IMPORTANT]
> Keys and passwords live only in `.env`, which is never committed.

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Roadmap

- [x] Research, requirements and solution design (Module 2)
- [x] Data collection and cleaning for 4 datasets (Module 3)
- [x] Answerability gate and SQL validator (Module 4)
- [x] Docker and AWS deployment with HTTPS and login (Module 5)
- [x] End-to-end integration: charts, name lookup, domain notes (Module 6)
- [x] Testing, security fixes, UAT with 4 users (Module 7)
- [ ] Module 8: final report, presentation and live demo
    - [ ] Refusal messages that explain why and suggest the right dataset
    - [ ] Show ties in "most" and "top" answers
    - [ ] English category names for olist
    - [ ] Rounded values in CSV export
    - [ ] Rebuild on a patched base image before the demo

See [milestones](docs/planning/milestones.md) for details.

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Documentation

| Module | Report | Details |
|---|---|---|
| 2 · Research and design | [PDF](docs/reports/DataCopilot%20–%20Module%202%20Research%20and%20Solution%20Design.pdf) | [planning](docs/planning/) |
| 3 · Data preparation | [PDF](docs/reports/DataCopilot_Module3_Submission.pdf) | [data quality](docs/data_quality/) |
| 4 · Model development | [PDF](docs/reports/DataCopilot_Module4_Submission.pdf) | [summary](docs/results/module4_summary.md) · [model card](docs/results/MODEL_CARD.md) |
| 5 · Cloud deployment | [PDF](docs/reports/DataCopilot_Module5_Submission.pdf) | [architecture](docs/deployment/ARCHITECTURE.md) |
| 6 · Integration | [PDF](docs/reports/DataCopilot_Module6_Submission.pdf) | [integration](docs/results/integration.md) · [demo](docs/demo/DEMO_CHECKLIST.md) |
| 7 · Testing and UAT | [PDF](docs/reports/DataCopilot_Module7_Report.pdf) | [testing](docs/results/module7_testing.md) · [UAT](docs/testing/uat/UAT_RESULTS.md) · [slides](docs/presentation/DataCopilot_Module7_Slides.pdf) |
| 8 · Final | [Draft report](docs/reports/DataCopilot_Draft_Final_Report.pdf) | In progress |

[User guide](docs/deployment/USER_GUIDE.md) · [Milestones](docs/planning/milestones.md)

<details>
<summary><b>Project structure</b></summary>

```
datacopilot/
├── src/datacopilot/   # api, pipeline (gate, validator, executor, explainer), ui
├── tests/             # 702 pytest tests
├── scripts/           # data preparation, evaluation, performance and cloud checks
├── models/            # trained answerability gate
├── data/              # question sets (raw and processed data not committed)
├── notebooks/         # EDA and model development
├── docker/            # Dockerfile and requirements
├── infra/             # AWS CloudFormation and deploy scripts
└── docs/              # reports, architecture, testing, results, presentation
```

</details>

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Contact

**Mritunjay Sharma**

[![GitHub](https://img.shields.io/badge/GitHub-mritunjaySharma05-181717?style=for-the-badge&logo=github&logoColor=white)](https://github.com/mritunjaySharma05)
[![Portfolio](https://img.shields.io/badge/Portfolio-mritunjaysharma.pages.dev-2b4c7e?style=for-the-badge)](https://mritunjaysharma.pages.dev)
[![ORCID](https://img.shields.io/badge/ORCID-0009--0007--0904--7090-A6CE39?style=for-the-badge&logo=orcid&logoColor=white)](https://orcid.org/0009-0007-0904-7090)

Project link: [github.com/mritunjaySharma05/datacopilot](https://github.com/mritunjaySharma05/datacopilot)

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Acknowledgments

- Akshay Taneja, capstone supervisor, Saras AI Institute
- [Olist Brazilian E-Commerce dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce)
- [Cricsheet](https://cricsheet.org/) IPL ball-by-ball data
- [data.gov.in](https://data.gov.in/resource/district-wise-season-wise-crop-production-statistics-1997) crop production statistics (Ministry of Agriculture and Farmers Welfare), via the [Kaggle mirror](https://www.kaggle.com/datasets/abhinand05/crop-production-in-india)
- [Jolpica F1 API](https://github.com/jolpica/jolpica-f1)
- [BIRD text-to-SQL benchmark](https://bird-bench.github.io/)
- [Best-README-Template](https://github.com/othneildrew/Best-README-Template)

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

---

<div align="center">
<sub>MIT License · Built as a capstone at Saras AI Institute</sub>
</div>
