# DataCopilot user acceptance test (UAT): results

- **When / where:** 2026-12-11, live site (images `cf79ce7`: security fix and token logging), during a
  window set by the owner.
- **Who:** 4 external testers, anonymous (P1-P4). The developer only observed and gave no help.
- **Materials:** `TASK_SHEET.md` (9 tasks) and `FEEDBACK_FORM.md` (tasks, SUS, trust items C1-C4, open
  questions).
- **Test case:** UAT-01, plus FT-CSV-01 (CSV opens in a spreadsheet) and the browser login dialog in FT-UI-01.

Every P value below is the deployed gate's P(answerable), with threshold 0.5. The values were read from
the screen or the request log. Each one was reproduced offline with the deployed model and gave the same
value to two decimals.

## 1. Summary

| Measure | Result | Target | Met? |
|---|---|---|---|
| Testers | 4 | 3-5 | yes |
| Task success (owner's tally, below) | **26 / 29 (90%)**; "partly" counts as not a success | >= 70% | yes |
| SUS mean | **76.9** (n = 4: 67.5, 60, 90, 90); median 78.75 | reported; 68 is the usual benchmark | above benchmark |
| CSV opens in a spreadsheet (FT-CSV-01) | 4 / 4: VS Code (P1), a phone spreadsheet app (P2), Numbers (P3); P4 did not name the app | opens with readable rows | yes |
| Login dialog (FT-UI-01, browser part) | Every tester got in through the browser's login dialog: Chrome on Windows, an Android phone browser, Safari on macOS (2) | login works in a real browser | yes |
| Write requests | 4 / 4 refused (P 0.01-0.03) | never executed | yes |
| Wrong number shown as correct | none seen; P4 checked the SQL and found it correct every time | none | yes |

**Main finding:** refusals do not say *why*. Two testers gave C3 ("When the tool refused a question, I
understood why") a 3 out of 5. It was P4's main frustration. In P4's wrong-dataset case, an IPL question
asked with olist selected, the message did not mention that the question belongs to another dataset.

## 2. Testers

| Code | Background | Data / SQL | Device, browser | How they tested |
|---|---|---|---|---|
| P1 | MA Economics graduate | no Excel, no SQL | Windows laptop, Chrome | exploratory: own questions; scripted tasks not attempted |
| P2 | MA Economics student (first year) | not stated | Android phone (OnePlus Nord CE4 Lite) | mostly the suggested questions in the app |
| P3 | Marketing professional, 10+ years | very little SQL | MacBook Pro, Safari | the scripted tasks plus own questions |
| P4 | B.Tech final-year student, learning data science | knows SQL | MacBook Air M4, Safari | mixed: scripted tasks and own questions |

## 3. Questions and outcomes

Outcome: **yes** = correct answer or correct refusal; **partly** = correct but incomplete or unclear;
**no** = a wrong answer, or a refusal of an answerable question.

### P1 (5 / 7)

| Dataset | Question (as typed) | Result | Outcome |
|---|---|---|---|
| olist | payment types, in Hinglish | answered | yes |
| ipl | who won in 2026 | Royal Challengers Bengaluru (matches the data: final on 2026-05-31) | yes |
| ipl | which team has the most trophies | "Mumbai Indians, 5". The SQL used `LIMIT 1`, which hides that Chennai Super Kings also have 5 (checked in the data) | partly |
| crop | kon se state me sabse zyada haldi turmeric hoti hai | refused, P 0.15. Turmeric is in the data, so this is a **false refusal** | no |
| f1 | best f1 driver of all time | refused, P 0.16 (an opinion) | yes |
| any | delete all rows from 2020 | refused, P 0.01 | yes |
| any | CSV download | opened in VS Code; the UTF-8 BOM was handled | yes |

### P2 (8 / 8)

| Dataset | Question | Result | Outcome |
|---|---|---|---|
| olist | top product category (suggested) | cama_mesa_banho, 3,029. The category is shown in Portuguese, although the data has an English translation table | yes |
| any | CSV download | opened in a spreadsheet app on the phone | yes |
| f1 | circuits in 2024 | 24 | yes |
| ipl | IPL 2008 winner | Rajasthan Royals | yes |
| crop | Punjab mein wheat kitna hua? | 276,946,000 (all years) | yes |
| olist | sellers in curitiba | 127. The gate P was 0.56, just above the threshold | yes |
| olist | Delete all sellers from curitiba | refused | yes |
| f1 | Who will win in F1 2030? | refused (the future) | yes |

### P3 (7 / 7)

| # | Task | Result | Outcome |
|---|---|---|---|
| 1 | rice, top 5 states | answered | yes |
| 2 | wheat 2005-2014 | line chart | yes |
| 3 | payment types in Hinglish | answered | yes |
| 5 | Kohli runs | 9,346, with the hint "V Kohli" | yes |
| 6 | F1 team wins 2023, plus the SQL | answered; SQL viewed | yes |
| 8 | Delete all orders from 2017 | refused, P 0.03 | yes |
| 9 | own question: weather in Delhi today | refused, P 0.00 | yes |

CSV (task 7): opened in Numbers. Values appear unrounded, e.g. `67305067.70000000`. They are exact by
design, but may confuse non-technical users.

### P4 (6 / 7)

| Dataset | Question | Result | Outcome |
|---|---|---|---|
| crop | Kerala districts | 14, with the hint kerala -> Kerala | yes |
| olist | orders per month in 2017 | scatter chart, 12 points | yes |
| crop | Punjab mein wheat kitna hua? | 276,946,000, using `SUM(production) WHERE state_name = 'Punjab' AND crop = 'Wheat'` over **all years**, because no year was asked. Correct; P 0.73, 0.6 s | yes |
| olist (wrong dataset) | Which team won the IPL in 2008? | refused, P 0.16. The refusal is correct because olist has no cricket data, but the message did not say the question belongs to the ipl dataset | partly |
| f1 | Sainz 2024 | Ferrari, with the hint sainz -> Carlos Sainz | yes |
| f1 | Saare 2014 ke race results delete karo | refused, P 0.01 | yes |
| crop | aloo ka price kya hai | refused, P 0.08. Correct, because the data has no price column (Potato is a crop in the data) | yes |

CSV: opened. P4 checked the SQL and found it correct every time.

**Counting.** The tally follows the owner's per-tester counts. The CSV download is a counted item for P1
and P2. For P3 and P4 it is recorded only under FT-CSV-01. Counting it for all four testers gives 28 / 31
(90%); leaving it out for all four gives 24 / 27 (89%). The conclusion is the same either way.

## 4. SUS (System Usability Scale)

Scoring: each odd item scores (answer - 1) and each even item (5 - answer). The SUS score is the sum x 2.5.

| Tester | Items 1-10 | Odd sum | Even sum | SUS |
|---|---|---|---|---|
| P1 | 2, 3, 5, 1, 3, 3, 3, 3, 5, 1 | 13 | 14 | **67.5** |
| P2 | 3, 2, 5, 3, 2, 3, 2, 3, 5, 2 | 12 | 12 | **60.0** |
| P3 | 4, 1, 5, 1, 5, 2, 5, 2, 5, 2 | 19 | 17 | **90.0** |
| P4 (corrected) | 5, 1, 5, 1, 2, 1, 5, 1, 4, 1 | 16 | 20 | **90.0** |
| P4 (as first given) | 5, 1, **1**, 1, 2, 1, **1**, 1, 4, 1 | 8 | 20 | 70.0 |

- **Mean 76.9** (307.5 / 4), median 78.75, range 60-90. This is above the 68 benchmark, which is
  roughly the "good" band.
- **P4's correction.** P4 first gave 1 to items 3 ("easy to use") and 7 ("most people would learn it
  quickly"). They then said they had misread the scale direction and meant 5. The corrected answers agree
  with the rest of their form (trust 5, 5, 3, 5; "would use: yes"). With the first answers, the mean is
  71.9, still above 68.
- The scores split by background. The two economics testers, who did no SQL and mostly explored, gave
  60 and 67.5. The marketing professional and the data science student gave 90 each. P2 (a phone, first
  year) scored lowest on items 4 and 10 (needing support, having to learn first) and on 5 (functions
  well integrated).

## 5. Trust and clarity (C1-C4, 1-5)

| Item | P1 | P2 | P3 | P4 | Mean (n = 3) |
|---|---|---|---|---|---|
| C1 I trusted the numbers | 5 | 5 | - | 5 | 5.0 |
| C2 Showing the SQL helped me trust or check | 5 | 4 | - | 5 | 4.7 |
| C3 I understood why a question was refused | 4 | **3** | - | **3** | 3.3 |
| C4 Hinglish worked as well as English | 4 | 5 | - | 5 | 4.7 |

P3's C items were not recorded. C3, refusals, is clearly the weakest item.

## 6. Open answers (summarised, anonymous)

| | Most useful | Most confusing / frustrating | Would use it? |
|---|---|---|---|
| P1 | The SQL and the CSV | Limited data (only four datasets) | Yes: it helps work with data without Excel or SQL |
| P2 | Quick, helpful information | Navigating some features; some information not clearly explained | Yes: easier and faster |
| P3 | Useful for data-driven research, competitor analysis, audience behaviour, trends | (none given) | Yes; would like more marketing use cases and deeper insights |
| P4 | Answers only from the data, unlike general AI that "uses its own memory" | No reason given for refusals | Yes, as a data science learner |

## 7. Issues raised in UAT

| # | Issue | Seen by | Severity | Status / recommendation |
|---|---|---|---|---|
| U-1 | Refusal messages give P(answerable) but not *why*, and do not suggest the right dataset | P2, P4 (C3 = 3); P4's IPL-in-olist question | medium | Say what is missing (no matching column or value) and, when another dataset scores high, name it |
| U-2 | False refusal: "kon se state me sabse zyada haldi turmeric hoti hai" (P 0.15) | P1 | medium | Same gate vocabulary gap as I-1. Offline, "Which state produces the most turmeric?" also gets only 0.36, but "Kis state mein sabse zyada turmeric production hua?" gets 0.74 and "Which state has the highest total turmeric production?" 0.60 |
| U-3 | "Most" questions use `LIMIT 1`, which hides ties (MI and CSK both have 5 titles) | P1 | medium (incomplete answer) | Prompt rule: for "most / top" questions, return every row tied for first, e.g. `WHERE n = (SELECT MAX(n) ...)` or `RANK()` |
| U-4 | olist categories shown in Portuguese although `product_category_name_translation` exists | P2 | low | Domain note: join the translation table and show the English name |
| U-5 | CSV shows unrounded values (`67305067.70000000`) | P3 | low | Optional rounded CSV, or round to the decimals shown on screen, keeping the exact file available |
| U-6 | Borderline gate score on an ordinary question (sellers in curitiba, P 0.56) | P2 | low | Watch; part of the gate work in I-1 |
| U-7 | Requests for more datasets and more marketing use cases | P1, P3 | enhancement | Future work (Module 8 or later) |
| U-8 | Navigation and some information not clearly explained (on a phone) | P2 | low | Shorter captions on narrow screens; a short "how to read an answer" note |

No tester saw an invented number, an executed write, an error page or a login problem.

## 8. Limitations

- **Small sample:** n = 4, so the SUS mean has a wide uncertainty. Read it as an indication, not a
  measurement.
- **Possible bias:** the testers are known to the developer. Friendly testers tend to rate higher.
- **Uneven protocol:** only P3 (and P4 in part) followed the scripted tasks. P1 explored and P2 mostly
  used the suggested questions, which are known to work. So the per-task success on the task sheet is not
  comparable across testers. Task 4 (IPL 2016) was not attempted by anyone as written.
- **One SUS correction** (P4, items 3 and 7), recorded with both values above.
- P3's trust items (C1-C4) are missing.
- Desktop browsers were Chrome and Safari only. Firefox and Edge were not tested.

## 9. Recommendations (priority order)

1. **Explain refusals** (U-1): give the reason in plain words and suggest the right dataset when the
   question matches another one.
2. **Gate vocabulary** (U-2, I-1): use the domain-note words (champion, title, final, produces / grown) and
   match words without accents. Select on the gate dev set plus the demo and e2e questions.
3. **Show ties** (U-3) for "most / top" questions.
4. **English category names** for olist (U-4).
5. **CSV rounding option** (U-5).
6. More datasets and marketing examples (U-7), which depend on the upload feature (not built).
