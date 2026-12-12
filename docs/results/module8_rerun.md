# Module 8: run-to-run check of the regressed dev questions (Groq)

Each question ran several times with the Module 7 prompt (before) and the Module 8 prompt (after), SQL step only, as in `module8_eval.md`.

| id | arm | runs | strict correct | relaxed correct | distinct SQL |
|---|---|---|---|---|---|
| gdev-002 | after | 3 | 0 | 3 | 1 |
| gdev-002 | before | 3 | 0 | 1 | 3 |
| gdev-048 | after | 3 | 3 | 3 | 1 |
| gdev-048 | before | 3 | 3 | 3 | 1 |
