# DataCopilot user guide

DataCopilot answers questions about four public datasets in **English or Hinglish**. An AI model
writes a SQL query, the query is checked, and the database computes the answer; you see the
result table and the exact SQL that produced it.

Before you start, check the system requirements (section 8). If something goes wrong, see
Troubleshooting (section 9) and the FAQ (section 10).

## 1. Sign in

1. Open the address you were given (for the project demo: `https://datacopilot.duckdns.org`).
   The padlock in the address bar shows the connection is encrypted.
2. Your browser asks for a **username and password**. Use the ones the project owner gave you.
   If you type them wrong, the browser asks again.
3. The DataCopilot page opens. The sidebar shows which AI model the server uses.

The demo server is sometimes stopped to save cost. If the page does not load at all, ask the
project owner to start it (it takes 2-3 minutes).

## 2. Pick a dataset

Choose one in the **Dataset** list. Each question is answered from the chosen dataset only.

| Dataset | What it contains | Example question |
|---|---|---|
| `crop` | Indian crop production by state, district, season and crop, 1997-2015 (33 states and union territories) | Which state had the highest total rice production? |
| `ipl` | Indian Premier League matches and ball-by-ball deliveries, seasons 2008-2026 | Which batter scored the most runs in IPL history? |
| `f1` | Formula 1 races, results, laps, pit stops and standings, seasons 2014-2026 | How many races were held in 2021? |
| `olist` | Brazilian e-commerce (Olist): about 99,000 orders 2016-2018, customers, products, payments, reviews | How many orders were delivered? |

## 3. Ask a question

Type the question in the **Question** box (up to 500 characters) and click **Ask**. The
grey example in the empty box shows the kind of question that works.

- **English:** "Which venue has hosted the most matches?"
- **Hinglish:** "Kis state mein sabse zyada customers hain?", "Har season mein kitne matches khele gaye?"

Tips:
- Ask about what is in the data: counts, totals, averages, top-N, per year / season / state.
- Use names as they appear in the data when you can (for example IPL players are stored like
  "V Kohli"); a different spelling can give an empty answer.
- One question at a time works best; follow-up questions do not remember the previous one.

## 4. Read the answer

After a few seconds you see:

1. **A one-line summary in bold** (for a single-value answer, the big number replaces it and the
   1-row table is under "Show table"), e.g. "West Bengal has the highest total production (258,092,849);
   Odisha has the lowest (119,422,742), across 5 rows." Every number in it is computed from the result
   table, not written by the AI. If the query returned more than 1,000 rows, the summary starts
   with "First 1,000 rows shown; the query returned more." and describes only those rows. A share of the total ("... is 28.1% of the total") appears only for
   sums and counts over the complete result, never for averages or a top-N list.
2. **A chart chosen from the shape of the result**: a single big number for a one-value answer, a bar
   chart for a category with a number (up to 30 categories), a line chart for values over years,
   seasons or months, a scatter plot for two numbers. Other results are shown as a table only.
   Hover over a bar or point to see its exact value.
3. **The result table** (numbers with thousands separators, as in the summary; years and ids as
   stored; one rule per column in the table, the summary and the big number: 2 decimals for every
   value when some value has a fraction, such as averages, and whole numbers otherwise and for large
   values of 100,000 or more, such as production totals; the CSV keeps the exact values) with the row count, and a **Download CSV** button for the whole table.
   Results stop at 1,000 rows; if the query had more, the row count line says so ("the query stopped
   at 1,000 rows; there are more"), so ask a narrower question for the rest. The CSV opens in Excel
   with Hinglish and accented names intact; text cells that start with `=`, `+`, `-` or `@` get a
   leading `'` so a spreadsheet does not run them as formulas.
4. **"Names matched in the data"** when the question names a player, team or place: the exact stored
   value the SQL used and any other matches, e.g. "kohli → V Kohli (used); also in data: T Kohli"
   (the data stores initials). "none used exactly in the SQL" means the query searched another way
   (for example a pattern), so check the SQL.
5. **The SQL** that produced the table. Every number comes from running this query on the data;
   the AI never calculates numbers itself. You can check what was counted, filtered or grouped.
6. **A grey line** at the bottom: the gate score `P(answerable)`, how long the AI and the whole
   request took, and a request id (useful when reporting a problem).

Read the SQL when an answer looks surprising: the question may have been understood differently
(for example "delivered orders" counted by delivery date instead of order status).

If you see **"No answer: ..."** (yellow), the AI's SQL was rejected by the safety check or failed
twice (one automatic retry); the SQL and the reason are shown. Try rephrasing the question.

## 5. Why a question can be refused

Before any SQL is written, a small classifier (the "answerability gate") checks whether the
question can be answered from the chosen dataset. If not, you see a blue message:

> This question does not look answerable from the crop data (P(answerable) = 0.05), so no SQL was run.

Typical reasons:

| Kind of question | Example | Why |
|---|---|---|
| Information the data does not have | "What was the rainfall in Kerala?" (crop) | No such column |
| Outside the data's years | "Rice production in 2022?" (crop ends in 2015) | Out of range |
| Outside knowledge | "Who is the agriculture minister of India?" | Not in the dataset |
| Opinion | "Which is the best IPL team?" | Subjective |
| Changing data | "Delete all rows for Kerala" | Only reading is allowed; data is never modified |

The gate is right about 87% of the time, so a sensible question is occasionally refused (short
questions about computed things like "sixes" or "economy" are the most common case). Rephrase
it with the words and names used in the data, for example "How many deliveries by V Kohli had
runs_off_bat = 6?" instead of "kohli ke sixes".

## 6. "Rate limit" message

The demo uses a free AI service with a per-minute limit. If several questions are asked quickly
you may see a red message like:

> HTTP 429: Groq rate limit reached (HTTP 429). Try again in 7 s.

Nothing is wrong: wait the given number of seconds and click **Ask** again.

Other red messages:
- **"Cannot reach the API ..."**: the server is starting or restarting; wait a minute and reload.
- **"HTTP 503 ..."**: the AI service is not available; try again later or tell the project owner
  (they get an alert automatically).

## 7. Privacy

Your question and the generated SQL are logged on the server for 14 days to monitor the service.
To write the SQL, the question, the dataset's table and column names and a few sample values are
sent to the AI provider (Groq). Do not type personal or confidential information into questions.

## 8. System requirements

| | Requirement |
|---|---|
| Device | A laptop or desktop works best (screen 1280 px wide or more). Phones and tablets work, but wide tables need sideways scrolling |
| Browser | A current Chrome, Edge, Firefox or Safari, with JavaScript on. Nothing to install |
| Network | Internet access to the site over HTTPS (port 443). Some company networks block new domains; try another network if the page never loads |
| Account | The username and password from the project owner |
| CSV files (optional) | Excel, LibreOffice Calc, Google Sheets or any text editor. The file is UTF-8, so accented and Hinglish names display correctly |
| Language | Questions in English or Hinglish (Hindi written in Latin letters). Devanagari script was not tested |

To run your own copy (Docker locally, or the AWS set-up), see `DEPLOYMENT_GUIDE.md`, section 1.

## 9. Troubleshooting

| What you see | Likely cause | What to do |
|---|---|---|
| The page does not load at all ("site can't be reached", timeout) | The demo server is stopped to save cost | Ask the project owner to start it; it is ready 2-3 minutes later |
| The login box keeps coming back | Wrong username or password (both are case-sensitive) | Type them again carefully; close all private windows and open a new one to clear a saved wrong password |
| Red **"Cannot reach the API ..."** | The server is starting or restarting | Wait a minute and reload the page |
| Blue **"does not look answerable ..."** for a sensible question | The answerability gate refused it. This happened to about 1 in 8 answerable test questions, and more often to questions about champions, titles or finals, or names written without accents | Rephrase with words that appear in the data (examples below) |
| Yellow **"No answer: ..."** | The generated SQL failed the safety check, or failed twice | Rephrase more precisely: name the measure ("total production", "number of matches") and the filter ("in 2019", "for Kerala") |
| Yellow **"No answer: ... Query timed out after 60s"** | The question needed too much computation (for example every ball of every season, combined with another large table) | Narrow it: one season, one team, or a top-10 |
| The answer has **0 rows** | A name or value is spelled differently in the data | Check "Names matched in the data" and the SQL; use the stored spelling (IPL players like "V Kohli", "Sergio Pérez" with the accent) |
| A number looks wrong | The question was understood differently | Read the SQL: check what was counted, filtered and grouped, then ask again more precisely |
| Red **"HTTP 429 ... Try again in N s"** | The free AI service's per-minute limit | Wait N seconds and click **Ask** again (section 6) |
| Red **"HTTP 503 ..."** | The AI service is unavailable | Try again in a few minutes; the owner gets an alert |
| "First 1,000 rows shown" | The result had more than 1,000 rows | Ask a narrower question; the CSV holds the same 1,000 rows |
| No chart, only a table | The result's shape does not fit a chart (for example several text columns) | Expected; the table and CSV have the full answer |
| The first answer after the server starts is a few seconds slower | The dataset is loaded on its first use | Expected; later questions are faster |

**Rephrasings that pass the gate** (checked against the deployed gate):

| Refused | Answered |
|---|---|
| How many matches were played in each season? | How many matches were there in each season? |
| IPL 2019 ka final kisne jeeta? | Which team won the IPL final in 2019? |
| List the IPL champion of every season. | Which team was the winner of the final in each season? |
| Where was the IPL 2024 final played? | Which venue hosted the final match in 2024? |
| How many Grand Prix races has Perez won? | How many Grand Prix races has Sergio Pérez won? |
| kohli ke sixes (borderline, P about 0.5) | How many deliveries by V Kohli had runs_off_bat = 6? |

When you report a problem, include the **request id** from the grey line under the answer.

## 10. FAQ

**Can DataCopilot change or delete data?**
No. Only read-only `SELECT` queries run. The checker rejects anything else, the SQLite database is
opened read-only, and the query engine for the CSV datasets has file access switched off. Requests like "Delete all rows for Kerala" are refused before any SQL is written.

**Where do the numbers come from? Can the AI make them up?**
Every number comes from running the SQL shown under the answer on the dataset. The AI writes only
the SQL; the summary sentence is built from the result table by code, not by the AI.

**How accurate is it?**
On the project's 180 test questions, 87% of the gate's answer-or-refuse decisions were right. For
answerable test questions, the SQL gave exactly the expected rows and values 56% of the time, and the
expected answer columns 73% of the time (Module 6, `docs/results/module6_test_postfreeze.md`).
**Check the SQL** whenever the answer matters.

**Can I upload my own file or connect my own database?**
No. The demo site has the four datasets only, and uploads are not part of the current version.

**Does it remember my previous question?**
No. Each question is answered on its own, so write the full question each time.

**Why was my question refused when a similar one worked?**
The gate decides from the words of the question (matches with column names and stored values, years,
question type), so small wording changes can move it across the threshold. Section 9 has examples;
the `P(answerable)` in the grey line shows how close it was (0.5 is the threshold).

**Which years does each dataset cover?**
crop 1997-2015, ipl 2008-2026, f1 2014-2026, olist 2016-2018 (section 2). A question outside these
years is refused.

**Is my question stored or shared?**
The question and the SQL are logged on the server for 14 days. The question, table and column names
and a few sample values are sent to Groq to write the SQL (section 7). Do not type personal or
confidential information.

**Why is it sometimes slow or rate-limited?**
The AI runs on a free plan with a per-minute token limit. A typical answer takes 1-3 seconds. When
many people ask at once you may need to wait a few seconds (section 6).

**Who do I contact about a problem?**
The project owner. Include the request id from the grey line and the question you asked.
