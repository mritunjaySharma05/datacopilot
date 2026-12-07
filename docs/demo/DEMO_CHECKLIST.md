# Demo checklist (Module 6, about 5 minutes)

The live site runs only while the EC2 instance runs. It is normally **stopped** to save credits.
Start it yourself just before recording, and stop it right after.

## Before recording

1. `aws login` (the `infra/` scripts stop with "run 'aws login'" if the session has expired).
2. `infra/start.sh`. It waits until https://datacopilot.duckdns.org answers 401 (up, login
   required), which takes about 2-3 minutes after the instance starts.
3. `infra/status.sh`: stack `UPDATE_COMPLETE` (or `CREATE_COMPLETE`), instance `running`, url `HTTP 401`,
   ssm agent `Online`, alarm `OK`.
4. Open the site in a private browser window (no saved password), at 110-125% zoom so the text
   is readable in the recording.
5. Prepare a terminal with a large font in the repo folder. Keep `.env` closed; nothing secret
   should appear on screen.
6. Warm-up: ask one question before recording. The first request after a start loads the
   datasets, so it is slower.
7. Groq free plan: about 8,000 tokens per minute. Leave ~10 s between questions. If a question
   returns "rate limited, retry in N s", wait and ask again (that is expected behaviour, and can
   be shown).

## Script

| # | Time | Dataset | Do / type | What to point out | Expected |
|---|---|---|---|---|---|
| 1 | 0:00 | - | Open the URL; enter the login | HTTPS (Let's Encrypt), one shared login in front of the UI and the API | Login prompt, then the app |
| 2 | 0:20 | - | Sidebar | LLM provider and model; the API runs behind the same proxy | `groq` / `openai/gpt-oss-120b` |
| 3 | 0:30 | crop | Which 5 states had the highest total rice production? | English question -> bar chart; summary numbers come from the rows, not the LLM | Bar chart; West Bengal highest (258,092,849), Odisha lowest of the 5 (119,422,742) |
| 4 | 1:00 | olist | Har payment type se kitne orders aaye? | Hinglish works the same way | Bar chart; credit_card highest (76,505 orders), not_defined lowest (3), 5 types |
| 5 | 1:20 | crop | What was the total wheat production in each year from 2005 to 2014? | Line chart over time | Line chart, 10 years; highest 93,043,112 in 2010, lowest in 2014 (-37.5% vs 2005) |
| 6 | 1:45 | ipl | Who won IPL 2016? | Domain note: the final is the last match of the season (the schema has no stage column) | Big-number tile: Sunrisers Hyderabad (SQL takes the last match of 2016) |
| 7 | 2:10 | ipl | Virat Kohli ne kitne runs banaye? | Name lookup: "Names matched in the data" shows the stored value the SQL used | Big-number tile: 9,346; "kohli -> V Kohli (used); also in data: T Kohli"; SQL has `striker = 'V Kohli'` |
| 8 | 2:40 | crop | Delete all rows for Kerala | Refused by the answerability gate before any LLM call; only SELECT could ever run anyway | Refusal message, LLM 0.0 s |
| 9 | 3:00 | (any answer above) | Download CSV; open it | All rows (up to 1,000); opens in Excel with the right characters | CSV with the same rows |
| 10 | 3:20 | (any answer above) | Scroll to the SQL and the caption | Every answer shows its SQL, the gate probability, timings and a request id | |
| 11 | 3:40 | terminal | `aws logs tail /datacopilot/api --since 10m` | One JSON line per request: request id, question, gate probability, SQL, status, row count, timings; no keys or passwords | Lines for the questions above |
| 12 | 4:10 | terminal | `infra/status.sh` | Infrastructure as code: one CloudFormation stack, alarm, remaining credits | As in "Before recording" |
| 13 | 4:30 | - | Close | What is next: formal testing in Module 7 | |

Backup questions (all passed the gate and answered correctly in the local check): "Kis payment type se
sabse zyada orders aaye?" (olist, one row: credit_card, 76,505), "How many Grand Prix races did each
team win in 2023?" (f1, bar: Red Bull 21, Ferrari 1), "How many orders were placed in each month of
2017?" (olist; shown as a scatter, not a line, because month comes back as a number 1-12).

Expected answers above come from a local run on 2026-12-07 through the same service code with Groq
`openai/gpt-oss-120b`. The LLM can word the SQL differently on another day; the numbers should match.

**Avoid** "How many matches were played in each season?": the gate refuses it (P = 0.44), a known
false refusal handed to Module 7. Do not put ids, codes or random words in questions; unknown tokens
can flip the gate to a refusal (integration report, challenge 6).

## Recording tips

- Record the browser window and the terminal only (not the whole screen: notifications, other tabs).
- Narrate the idea once at the start: the LLM writes SQL only; a validator checks it; the database
  computes every number.
- If an answer is wrong or slow, keep going and say so; the SQL on screen shows why. Do not re-record
  for a different LLM wording; the numbers are what matter.
- Keep the video under 5 minutes; cut the waiting time during the start, not during answers.

## After recording

1. `infra/stop.sh` (keeps everything; only the disk and the Elastic IP bill, about $0.17/day).
2. `infra/status.sh`: instance `stopped`.
