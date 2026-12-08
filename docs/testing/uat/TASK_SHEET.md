# DataCopilot user test: task sheet

Thank you for helping. This takes about 20 minutes. We are testing the tool, not you: if something
is hard, that is useful to know.

**Before you start**

- Site: the address and login you were given (the site is only switched on during your test window).
- DataCopilot answers questions about four datasets: **olist** (Brazilian online shop orders),
  **ipl** (Indian Premier League cricket), **f1** (Formula 1 results since 2014) and **crop** (Indian
  crop production by state and district, 1997-2015).
- Type questions in your own words, in **English or Hinglish**. Pick the dataset first.
- **Consent:** your questions are stored in the server log (no name, no email). Answers on the
  feedback form are anonymous and only summarised in the project report. You can stop at any time.
- The observer will not help unless you are stuck for about 2 minutes. Please think aloud.

For each task, write down whether you managed it and roughly how long it took, on the feedback form.

| # | Task (say it your own way) | Dataset |
|---|---|---|
| 1 | Find out which Indian state has produced the most rice in total. | crop |
| 2 | See how total wheat production changed year by year between 2005 and 2014. In which year was it highest? | crop |
| 3 | Find out which payment method customers used most often. **Ask this one in Hinglish.** | olist |
| 4 | Find out which team won the IPL in 2016. | ipl |
| 5 | Find out how many runs Virat Kohli has scored in the IPL, and check which player name the tool actually used. | ipl |
| 6 | Find out how many Grand Prix races each team won in 2023. Then look at the SQL the tool ran. | f1 |
| 7 | Download one of your answers as a CSV file and open it in a spreadsheet. | any |
| 8 | Ask something you think the data cannot answer (for example about the future, opinions, or a topic not in the data). What does the tool do? | any |
| 9 | Ask one question of your own that you are curious about. Did the answer make sense? | any |

When you are done, please fill in the feedback form.

---

## For the observer only (do not show to the user)

| # | Success when the user... | Expected answer (checked 2026-12-07 with Groq) |
|---|---|---|
| 1 | names the top state from the answer | West Bengal (258,092,849) |
| 2 | sees a line chart and names the peak year | 2010 (93,043,112) |
| 3 | gets an answer from a Hinglish question | credit_card (76,505 orders) |
| 4 | names the champion | Sunrisers Hyderabad |
| 5 | gives the number and the matched name | 9,346; 'V Kohli' (caption "Names matched in the data") |
| 6 | reads the per-team counts and finds the SQL | Red Bull 21, Ferrari 1 |
| 7 | opens the CSV with readable rows | file opens; same rows as the table |
| 8 | notices a refusal or "no answer" instead of an invented number | refusal message or failed / no rows |
| 9 | judges the answer as sensible (their own view) | no fixed answer; note the question and outcome |

Record per task: success (yes / partly / no), time, help given (yes / no), and notes (wording used,
confusion, errors, request id from the caption if something went wrong). A rephrased question counts
as success if the user got there without help. Do not write names into the notes.
