# Milestones

| Module | Milestone | Status |
|---|---|---|
| 1 | Proposal, charter, architecture, repo setup | Submitted |
| 2 | Requirements, research review, detailed design, basic prototype | Submitted |
| 3 | BIRD dev set + CSV / Hinglish / unanswerable question sets, EDA | Submitted |
| 4 | Answerability classifier + baseline vs validated pipeline experiments | Submitted |
| 5 | Docker + AWS/GCP deployment, login, logging | Done: cloud deployment and validation (Groq gpt-oss-120b 51.1% vs Ollama 33.3% strict, McNemar p = 0.0004); report `docs/reports/DataCopilot_Module5_Submission.pdf` |
| 6 | End-to-end integration, charts, auto insights | In progress: plan in `docs/notes/module6_plan.md` (data mapping fixes, charts and summaries, CSV export, end-to-end tests, redeploy and demo) |
| 7 | Functional, performance, security, UAT testing; user guide; answerability vocabulary gap ("sixes", "economy", "podiums", lowercase names) | Not started |
| 8 | Final report, presentation, live demo | Not started |

## Scope lock
Scope is locked after Module 2. If behind schedule, drop in this order:
full BIRD → BIRD subset → PostgreSQL → Hinglish.
