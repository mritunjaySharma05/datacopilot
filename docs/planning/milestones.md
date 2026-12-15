# Milestones

| Module | Milestone | Status |
|---|---|---|
| 1 | Proposal, charter, architecture, repo setup | Submitted |
| 2 | Requirements, research review, detailed design, basic prototype | Submitted |
| 3 | BIRD dev set + CSV / Hinglish / unanswerable question sets, EDA | Submitted |
| 4 | Answerability classifier + baseline vs validated pipeline experiments | Submitted |
| 5 | Docker + AWS/GCP deployment, login, logging | Done: cloud deployment and validation (Groq gpt-oss-120b 51.1% vs Ollama 33.3% strict, McNemar p = 0.0004); report `docs/reports/DataCopilot_Module5_Submission.pdf` |
| 6 | End-to-end integration, charts, auto insights | Done (demo recorded 2026-12-08): report `docs/reports/DataCopilot_Module6_Submission.pdf`, details `docs/results/integration.md` (e2e 8 of 8 local and cloud; dev strict 13 -> 29 of 30; post-freeze test check 51.1% -> 55.6% strict, p = 0.39, relaxed 61.1% -> 73.3%, p = 0.013); demo script `docs/demo/DEMO_CHECKLIST.md` |
| 7 | Functional, performance, security, UAT testing; user guide; answerability vocabulary gap ("sixes", "economy", "podiums", lowercase names) | Submitted (2026-12-11): report `docs/reports/DataCopilot_Module7_Report.pdf`, slides `docs/presentation/DataCopilot_Module7_Slides.pdf`, draft final report `docs/reports/DataCopilot_Draft_Final_Report.pdf`. Results: 60 cases, 59 pass, 1 known fail (FT-GATE-06); 702 tests; live p95 1.95 s; 2 security defects fixed; UAT with 4 testers, 26 / 29 tasks (90%), SUS 76.9; gate retrain evaluated, not deployed (`docs/results/module7_testing.md`) |
| 8 | Final report, presentation, live demo | Submitted (2026-12-15): final report `docs/reports/DataCopilot_Final_Report.pdf`, executive summary `docs/reports/DataCopilot_Executive_Summary.pdf`, reflection `docs/reports/DataCopilot_Reflection.pdf`, slides `docs/presentation/DataCopilot_Final_Presentation.pdf`. Done: refusal reasons and dataset suggestions (I-10), ties (I-11), English categories (I-12), rounded CSV (I-13), patched base image (I-15), redesigned UI; final redeploy checked (e2e 7 / 7, API 467.5 MiB); details `docs/results/module8_changes.md` |

## Scope lock
Scope is locked after Module 2. If behind schedule, drop in this order:
full BIRD → BIRD subset → PostgreSQL → Hinglish.
