# DataCopilot user guide

DataCopilot answers questions about four public datasets in **English or Hinglish**. An AI model
writes a SQL query, the query is checked, and the database computes the answer; you see the
answer with a chart, the result table and the exact SQL that produced it.

Before you start, check the system requirements (section 8). If something goes wrong, see
Troubleshooting (section 9) and the FAQ (section 10).

## 1. Sign in

1. Open the address you were given (for the project demo: `https://datacopilot.duckdns.org`).
   The padlock in the address bar shows the connection is encrypted.
2. Your browser asks for a **username and password**. Use the ones the project owner gave you.
   If you type them wrong, the browser asks again.
3. The DataCopilot page opens: the logo and title, three reminders ("SQL shown", "Read-only",
   "CSV export"), then two numbered steps, **1 Pick a dataset** and **2 Ask a question**.

The sidebar starts **collapsed**. Open it with the arrow at the top left to see a short **About**
section; the AI model and server address are under **Technical details** there.

The demo server is sometimes stopped to save cost. If the page does not load at all, ask the
project owner to start it (it takes 2-3 minutes).

## 2. Pick a dataset

Click one of the **four dataset cards**. The selected card has an orange border, and each question
is answered from that dataset only. On a phone the cards are shown two by two. A one-line
description under the cards says what the dataset holds and which years it covers.

| Card | Dataset | What it contains | Example question |
|---|---|---|---|
| Indian crops (1997–2015) | `crop` | Indian crop production by state, district, season and crop, 1997-2015 (33 states and union territories) | Which 5 states had the highest total rice production? |
| IPL cricket (Matches, balls) | `ipl` | Indian Premier League matches and ball-by-ball deliveries, seasons 2008-2026 | Who won IPL 2016? |
| Formula 1 (Races, drivers) | `f1` | Formula 1 races, results, laps, pit stops and standings, seasons 2014-2026 | How many Grand Prix races did each team win in 2023? |
| E-commerce (Olist, Brazil) | `olist` | Brazilian e-commerce (Olist): about 99,000 orders 2016-2018, customers, products and categories, sellers, payments, reviews | Har payment type se kitne orders aaye? |

Changing the dataset clears the previous answer.

## 3. Ask a question

Type the question in the **question bar** (up to 500 characters) and press **Enter** or click
**Ask**. The grey text in the empty bar is an example for the selected dataset.

- **Example chips:** under the bar there are three example questions for the dataset. Clicking one
  puts it in the bar and asks it straight away. Each example was checked against the data.
- **"What's in this data":** a collapsed box under the examples. Open it to see the dataset's tables
  and their columns, which are the words the data uses.
- **English:** "Which venue has hosted the most matches?"
- **Hinglish:** "Kis state mein sabse zyada customers hain?", "Har season mein kitne matches khele gaye?"

Clicking **Ask** with an empty bar sends nothing and shows a short hint.

Tips:
- Ask about what is in the data: counts, totals, averages, top-N, per year / season / state.
- Use names as they appear in the data when you can (for example IPL players are stored like
  "V Kohli"); a different spelling can give an empty answer. "What's in this data" shows the column names.
- One question at a time works best; follow-up questions do not remember the previous one.

## 4. Read the answer

After a few seconds an **answer card** appears under the question bar:

1. **"Answered from <dataset> data"** and your question in small grey text.
2. **The answer in large bold text**, for example "West Bengal has the highest total rice production
   (258,092,849); Odisha has the lowest (119,422,742), across 5 rows." For a single-value answer a big
   number is shown instead. Every number in it is computed from the result table, not written by the AI.
   - If the query returned more than 1,000 rows, the summary starts with "First 1,000 rows shown; the
     query returned more." and describes only those rows.
   - A share of the total ("... is 28.1% of the total") appears only for sums and counts over the
     complete result, never for averages or a top-N list.
   - For a "most / top / highest" question, **every item tied for first is shown**: for example "Which
     team has won the most IPL titles?" returns both Chennai Super Kings and Mumbai Indians (5 each).
3. **Three tabs: Chart, Table and SQL.**
   - **Chart** (shown only when the result has a chart): a bar chart for a category with a number (up to
     30 categories), a line chart for values over years, seasons or months, a scatter plot for two
     numbers. Hover over a bar or point to see its exact value.
   - **Table:** the full result with the row count. Numbers have thousands separators, as in the
     summary, while years and ids are shown as stored. Each column follows one rule, shared by the table,
     the summary and the big number: 2 decimals for every value when some value has a fraction (such as
     averages), and whole numbers otherwise and for large values of 100,000 or more (such as production
     totals). Results stop at 1,000 rows; if the query had more, the row count line says so ("the query
     stopped at 1,000 rows; there are more"), so ask a narrower question for the rest. Under the table,
     **Exact values (CSV)** downloads every value exactly as the database returned it.
   - **SQL:** the query that produced the table. Every number comes from running this query on the data;
     the AI never calculates numbers itself. You can check what was counted, filtered or grouped.
4. **"Names matched in the data"**, when the question names a player, team or place: the exact stored
   value the SQL used and any other matches, e.g. "kohli → V Kohli (used); also in data: T Kohli"
   (the data stores initials). "none used exactly in the SQL" means the query searched another way
   (for example a pattern), so check the SQL.
5. **A footer row:** "Read-only SQL · N s" (how long the whole request took) and the **Download CSV**
   button.
   - **Download CSV** gives the table rounded as shown on screen, as plain numbers without thousands
     separators, so a spreadsheet can still add them up. Use **Exact values (CSV)** in the Table tab for
     unrounded values.
   - Both files open in Excel with Hinglish and accented names intact.
   - Text cells that start with `=`, `+`, `-` or `@` get a leading `'`, so a spreadsheet does not run
     them as formulas.
6. **Details** (collapsed): the gate score `P(answerable)`, how long the AI and the whole request took,
   and a **request id** (useful when reporting a problem).

Read the SQL when an answer looks surprising: the question may have been understood differently
(for example "delivered orders" counted by delivery date instead of order status).

If you see **"No answer: ..."** (yellow), the AI's SQL was rejected by the safety check or failed
twice (one automatic retry); the SQL and the reason are shown. Try rephrasing the question.

## 5. Why a question can be refused

Before any SQL is written, a small classifier (the "answerability gate") checks whether the
question can be answered from the chosen dataset. If not, a **"Not answered from this dataset"**
card explains why. Typical reasons and the message you see:

| Kind of question | Example | Message (shortened) |
|---|---|---|
| Changing data | "Delete all rows for Kerala", "Saare 2014 ke race results delete karo" | DataCopilot only reads data; it can't delete, change or add rows. |
| Outside the data's years | "Rice production in 2022?" (crop) | The crop data covers 1997-2015; 2022 is outside that range. |
| Outside knowledge | "What is the market price of wheat today?" | This needs facts that aren't in the data ('today'). |
| Opinion | "Which is the best IPL team?" | Words like 'best' ask for an opinion; the data can answer measurable questions (for example: most wins, highest total). |
| Words the data doesn't have | "What was the rainfall in Kerala?" (crop) | These words don't match any column or value in the crop data: 'rainfall'. |
| A name written differently | "How many Grand Prix races has Perez won?" (f1) | ... don't match ...: 'perez'. **Did you mean 'Sergio Pérez'?** |

**Wrong dataset:** if the question clearly fits another dataset, the card starts with **"This looks
like a question for the ipl dataset."** A "Why not ..." line gives the reasons, and a **Switch to ipl
and ask again** button changes the dataset and asks the same question there. For example, "Which team
won the IPL in 2008?" asked with E-commerce selected.

The gate score is in the card's **Details**. The gate is right about 87% of the time, so a sensible
question is occasionally refused. Short questions about computed things like "sixes" or "economy" are
the most common case. Rephrase it with the words and names used in the data, for example "How many
deliveries by V Kohli had runs_off_bat = 6?" instead of "kohli ke sixes" (section 9 has more).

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
| Device | A laptop, desktop, tablet or phone. The page adapts to the screen (checked at 1280, 390 and 360 px wide); only a table with many columns scrolls sideways inside its own box |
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
| **"Not answered from this dataset"** for a sensible question | The answerability gate refused it. This happened to about 1 in 8 answerable test questions, and more often to questions about champions, titles or finals, or names written without accents | Read the reason on the card; use its "Did you mean" name or **Switch to ... and ask again** if shown; otherwise rephrase with words that appear in the data (examples below, and "What's in this data") |
| Yellow **"No answer: ..."** | The generated SQL failed the safety check, or failed twice | Rephrase more precisely: name the measure ("total production", "number of matches") and the filter ("in 2019", "for Kerala") |
| Yellow **"No answer: ... Query timed out after 60s"** | The question needed too much computation (for example every ball of every season, combined with another large table) | Narrow it: one season, one team, or a top-10 |
| The answer has **0 rows** | A name or value is spelled differently in the data | Check "Names matched in the data" and the SQL tab; use the stored spelling (IPL players like "V Kohli", "Sergio Pérez" with the accent) |
| A number looks wrong | The question was understood differently | Open the SQL tab: check what was counted, filtered and grouped, then ask again more precisely |
| Red **"HTTP 429 ... Try again in N s"** | The free AI service's per-minute limit | Wait N seconds and click **Ask** again (section 6) |
| Red **"HTTP 503 ..."** | The AI service is unavailable | Try again in a few minutes; the owner gets an alert |
| "First 1,000 rows shown" | The result had more than 1,000 rows | Ask a narrower question; the CSV holds the same 1,000 rows |
| No Chart tab, only Table and SQL | The result's shape does not fit a chart (for example several text columns), or it is a single number | Expected; the table and CSV have the full answer |
| The CSV shows 67305068 but I need the exact value | **Download CSV** is rounded as shown on screen | Use **Exact values (CSV)** under the table in the Table tab |

**Rephrasings that pass the gate** (checked against the deployed gate):

| Refused | Answered |
|---|---|
| How many matches were played in each season? | How many matches were there in each season? |
| IPL 2019 ka final kisne jeeta? | Which team won the IPL final in 2019? |
| List the IPL champion of every season. | Which team was the winner of the final in each season? |
| Where was the IPL 2024 final played? | Which venue hosted the final match in 2024? |
| How many Grand Prix races has Perez won? | How many Grand Prix races has Sergio Pérez won? (the card suggests this name) |
| kohli ke sixes (borderline, P about 0.5) | How many deliveries by V Kohli had runs_off_bat = 6? |

When you report a problem, include the **request id** from **Details** on the answer or refusal card.

## 10. FAQ

**Can DataCopilot change or delete data?**
No. Only read-only `SELECT` queries run. The checker rejects anything else, the SQLite database is
opened read-only, and the query engine for the CSV datasets has file access switched off. Requests like "Delete all rows for Kerala" are refused before any SQL is written, with the reason shown.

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

**Which datasets does a question go to? Can it pick one for me?**
The one whose card is selected. If the question clearly belongs to another dataset, the refusal card
suggests it and offers **Switch to ... and ask again** (section 5).

**Does it remember my previous question?**
No. Each question is answered on its own, so write the full question each time.

**Why was my question refused when a similar one worked?**
The gate decides from the words of the question (matches with column names and stored values, years,
question type), so small wording changes can move it across the threshold. The card says which words
did not match; section 9 has examples. `P(answerable)` in **Details** shows how close it was (0.5 is
the threshold).

**Which years does each dataset cover?**
crop 1997-2015, ipl 2008-2026, f1 2014-2026, olist 2016-2018 (section 2; also under the dataset cards).
A question outside these years is refused, and the card names the covered years.

**Is my question stored or shared?**
The question and the SQL are logged on the server for 14 days. The question, table and column names
and a few sample values are sent to Groq to write the SQL (section 7). Do not type personal or
confidential information.

**Why is it sometimes slow or rate-limited?**
The AI runs on a free plan with a per-minute token limit. A typical answer takes 1-3 seconds. When
many people ask at once you may need to wait a few seconds (section 6).

**Who do I contact about a problem?**
The project owner. Include the request id from **Details** and the question you asked.
