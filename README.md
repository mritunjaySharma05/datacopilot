<a id="readme-top"></a>

<div align="center">

<img src="docs/assets/datacopilot_banner.png" alt="DataCopilot: ask your data in English or Hinglish and get answers you can check" width="100%">

<img src="docs/assets/datacopilot_typing.svg" alt="Example questions typed in English and Hinglish, with their answers" width="100%">

![Python](https://img.shields.io/badge/Python-3.13-F4A259?style=flat-square&logo=python&logoColor=white&labelColor=14213D)
![DuckDB](https://img.shields.io/badge/DuckDB-SQL-F4A259?style=flat-square&logo=duckdb&logoColor=white&labelColor=14213D)
![AWS](https://img.shields.io/badge/AWS-deployed-F4A259?style=flat-square&labelColor=14213D)
![Tests](https://img.shields.io/badge/tests-756_passing-F4A259?style=flat-square&logo=pytest&logoColor=white&labelColor=14213D)
![License](https://img.shields.io/badge/license-MIT-F4A259?style=flat-square&labelColor=14213D)

[![Report](https://img.shields.io/badge/Read_the_report-14213D?style=for-the-badge&logo=adobeacrobatreader&logoColor=F4A259)](docs/reports/DataCopilot_Final_Report.pdf)
[![User guide](https://img.shields.io/badge/User_guide-14213D?style=for-the-badge&logo=gitbook&logoColor=F4A259)](docs/deployment/USER_GUIDE.md)
[![Slides](https://img.shields.io/badge/Slides-14213D?style=for-the-badge&logo=googleslides&logoColor=F4A259)](docs/presentation/DataCopilot_Final_Presentation.pdf)

<sub>Capstone project, Saras AI Institute · Mritunjay Sharma · Supervisor: Akshay Taneja</sub>

</div>

---

<details>
<summary><b>Table of contents</b></summary>

1. [Why DataCopilot?](#why-datacopilot)
2. [How it works](#how-it-works)
3. [Try these questions](#try-these-questions)
4. [Results](#results)
5. [Features](#features)
6. [Built with](#built-with)
7. [Quick start](#quick-start)
8. [Limitations](#limitations)
9. [Roadmap](#roadmap)
10. [Documentation](#documentation)
11. [Contact](#contact)
12. [Acknowledgments](#acknowledgments)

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

## Try these questions

| Dataset | Question | Answer |
|---|---|---|
| `crop` | Kerala mein kitne districts hain? | 14 |
| `crop` | Punjab mein wheat kitna hua? | 276,946,000 (all years) |
| `ipl` | Which team won the IPL in 2008? | Rajasthan Royals |
| `f1` | Which team did sainz drive for in 2024? | Ferrari, with "sainz" matched to Carlos Sainz |
| `f1` | How many circuits were raced in 2024? | 24 |
| `olist` | How many sellers are in curitiba? | 127 |
| `f1` | Saare 2014 ke race results delete karo | Refused: write request |
| `crop` | What is the weather in Delhi today? | Refused: not in the data |

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Results

<table>
<tr>
<td align="center" width="25%"><h2>57.8%</h2><b>correct answers</b><br><sub>up from 28.9% for a plain LLM</sub></td>
<td align="center" width="25%"><h2>10 / 90</h2><b>invented answers</b><br><sub>down from 68 / 90</sub></td>
<td align="center" width="25%"><h2>1.95 s</h2><b>server p95 latency</b><br><sub>live on AWS</sub></td>
<td align="center" width="25%"><h2>76.9</h2><b>usability (SUS)</b><br><sub>4 external testers, 90% of tasks</sub></td>
</tr>
</table>

<details>
<summary><b>All results</b></summary>

| Measure | Result |
|---|---|
| End-to-end correct answers (180-question test set) | **28.9% → 57.8%** (McNemar p < 0.0001) |
| Invented answers to unanswerable questions | **68 → 10** of 90 |
| Answerability gate accuracy | **87.2%** test · **86.7%** held-out |
| LLM: Groq gpt-oss-120b vs local Ollama | **51.1%** vs 33.3% strict (p = 0.0004) |
| Domain notes + name lookup | Relaxed accuracy **61.1% → 73.3%** (p = 0.013) |
| Live latency on AWS | Server p95 **1.95 s** · browser p95 3.31 s |
| Testing | **59 of 60** test cases pass · **756** automated tests |
| Security | 2 defects found and fixed · injection, secret and dependency scans pass |
| User acceptance (4 external users) | **26 of 29** tasks (90%) · SUS **76.9** |

</details>

> [!NOTE]
> Non-significant results are reported too: BIRD 52.3% vs 51.0% (p = 0.125), and a retrained gate that was tested and not deployed. The test set was never used for tuning; the held-out set was used once for one modelling decision, so its number is treated as optimistic.

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Features

| Feature | Status |
|---|---|
| English and Hinglish questions on 4 datasets | ![done](https://img.shields.io/badge/-done-2E7D32?style=flat-square) |
| Answerability gate (XGBoost) | ![done](https://img.shields.io/badge/-done-2E7D32?style=flat-square) |
| Read-only SQL validator + DuckDB lock-down | ![done](https://img.shields.io/badge/-done-2E7D32?style=flat-square) |
| Name lookup (case- and accent-insensitive) | ![done](https://img.shields.io/badge/-done-2E7D32?style=flat-square) |
| Automatic charts: number, bar, line, scatter, table | ![done](https://img.shields.io/badge/-done-2E7D32?style=flat-square) |
| CSV export | ![done](https://img.shields.io/badge/-done-2E7D32?style=flat-square) |
| FastAPI service + Streamlit UI | ![done](https://img.shields.io/badge/-done-2E7D32?style=flat-square) |
| AWS deployment with HTTPS, login and logging | ![done](https://img.shields.io/badge/-done-2E7D32?style=flat-square) |
| Refusal reasons, "Did you mean" names and dataset suggestions | ![done](https://img.shields.io/badge/-done-2E7D32?style=flat-square) |
| File upload, PostgreSQL | ![out of scope](https://img.shields.io/badge/-out_of_scope-6B7280?style=flat-square) |

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Built with

[![Python](https://img.shields.io/badge/Python-14213D?style=for-the-badge&logo=python&logoColor=F4A259)](https://www.python.org/)
[![DuckDB](https://img.shields.io/badge/DuckDB-14213D?style=for-the-badge&logo=duckdb&logoColor=F4A259)](https://duckdb.org/)
[![SQLite](https://img.shields.io/badge/SQLite-14213D?style=for-the-badge&logo=sqlite&logoColor=F4A259)](https://www.sqlite.org/)
[![XGBoost](https://img.shields.io/badge/XGBoost-14213D?style=for-the-badge)](https://xgboost.ai/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-14213D?style=for-the-badge&logo=scikitlearn&logoColor=F4A259)](https://scikit-learn.org/)
[![Groq](https://img.shields.io/badge/Groq_gpt--oss--120b-14213D?style=for-the-badge)](https://groq.com/)
[![FastAPI](https://img.shields.io/badge/FastAPI-14213D?style=for-the-badge&logo=fastapi&logoColor=F4A259)](https://fastapi.tiangolo.com/)
[![Streamlit](https://img.shields.io/badge/Streamlit-14213D?style=for-the-badge&logo=streamlit&logoColor=F4A259)](https://streamlit.io/)
[![Plotly](https://img.shields.io/badge/Plotly-14213D?style=for-the-badge&logo=plotly&logoColor=F4A259)](https://plotly.com/python/)
[![Docker](https://img.shields.io/badge/Docker-14213D?style=for-the-badge&logo=docker&logoColor=F4A259)](https://www.docker.com/)
[![AWS](https://img.shields.io/badge/AWS-14213D?style=for-the-badge)](https://aws.amazon.com/)
[![Pytest](https://img.shields.io/badge/Pytest-14213D?style=for-the-badge&logo=pytest&logoColor=F4A259)](https://pytest.org/)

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
pytest                             # 756 tests, offline
```

</details>

<details>
<summary><b>Deploy to AWS</b></summary>

See the [deployment guide](docs/deployment/DEPLOYMENT_GUIDE.md): CloudFormation stack, `infra/deploy.sh`, `infra/start.sh`, `infra/stop.sh`.

</details>

> [!IMPORTANT]
> Keys and passwords live only in `.env`, which is never committed.

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Limitations

<details>
<summary><b>What it can't do yet</b></summary>

- **Some ordinary questions are refused.** The gate misses words like "champion" or "final" and names typed without accents; rewording works (see the [user guide](docs/deployment/USER_GUIDE.md)).
- **Four fixed datasets.** You can't upload your own data (out of scope for the capstone).
- **LLM answers vary between runs.** The same question can get slightly different SQL; the SQL tab shows what was run.
- **Free-plan LLM limits** cap throughput at a few hundred questions per hour.

</details>

<div align="right"><sub><a href="#readme-top">↑ Back to top</a></sub></div>

## Roadmap

- [x] Research, requirements and solution design (Module 2)
- [x] Data collection and cleaning for 4 datasets (Module 3)
- [x] Answerability gate and SQL validator (Module 4)
- [x] Docker and AWS deployment with HTTPS and login (Module 5)
- [x] End-to-end integration: charts, name lookup, domain notes (Module 6)
- [x] Testing, security fixes, UAT with 4 users (Module 7)
- [x] Module 8: final report, presentation and live demo
    - [x] Refusal messages that explain why and suggest the right dataset
    - [x] Show ties in "most" and "top" answers
    - [x] English category names for olist
    - [x] Rounded values in CSV export
    - [x] Rebuild on a patched base image before the demo
    - [x] Redesigned interface: dataset cards, question bar, example chips, answer card with tabs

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
| 8 · Final | [Final report](docs/reports/DataCopilot_Final_Report.pdf) | [executive summary](docs/reports/DataCopilot_Executive_Summary.pdf) · [reflection](docs/reports/DataCopilot_Reflection.pdf) · [final slides](docs/presentation/DataCopilot_Final_Presentation.pdf) · [Module 8 changes](docs/results/module8_changes.md) |

[User guide](docs/deployment/USER_GUIDE.md) · [Milestones](docs/planning/milestones.md)

<details>
<summary><b>Project structure</b></summary>

```
datacopilot/
├── src/datacopilot/   # api, pipeline (gate, validator, executor, explainer), ui
├── tests/             # 756 pytest tests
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

[![GitHub](https://img.shields.io/badge/GitHub-mritunjaySharma05-14213D?style=for-the-badge&logo=github&logoColor=F4A259)](https://github.com/mritunjaySharma05)
[![Portfolio](https://img.shields.io/badge/Portfolio-mritunjaysharma.pages.dev-14213D?style=for-the-badge&logo=googlechrome&logoColor=F4A259)](https://mritunjaysharma.pages.dev)
[![ORCID](https://img.shields.io/badge/ORCID-0009--0007--0904--7090-14213D?style=for-the-badge&logo=orcid&logoColor=F4A259)](https://orcid.org/0009-0007-0904-7090)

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
