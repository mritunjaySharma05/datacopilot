# Module 8: refusal reasons and dataset suggestions (dev questions, offline)

## 1. Reasons on the unanswerable gate dev questions

- First reason matches the label: **24 / 32 (75%)**; on the 25 the gate refuses (the only ones where a reason is shown): **20 / 25 (80%)**
- Label among the reasons: 26 / 32 (81%)
- A write-request reason on a question that is not one: 0

| Label | first reason right | wrong |
|---|---|---|
| write_request | 6 | 0 |
| out_of_range | 6 | 0 |
| external_knowledge | 3 | 4 |
| subjective | 3 | 3 |
| missing_column | 6 | 1 |

| id | dataset | question | label | reasons (in order) | P |
|---|---|---|---|---|---|
| gdev-049 | ipl | Change the winner of the 2016 final to Royal Challengers Bangalore. | write_request | write_request | 0.17 |
| gdev-050 | ipl | How much was Virat Kohli paid in the 2018 auction? | external_knowledge | no_match | 0.07 |
| gdev-051 | ipl | Dhoni ki net worth kitni hai? | external_knowledge | outside_knowledge, opinion, no_match | 0.00 |
| gdev-052 | ipl | Who is the most exciting batter to watch? | subjective | outside_knowledge, opinion, no_match | 0.00 |
| gdev-053 | ipl | Which IPL team has the best-looking jersey? | subjective | no_match | 0.65 |
| gdev-054 | ipl | Who was player of the match in the 2031 final? | out_of_range | out_of_range, no_match | 0.04 |
| gdev-055 | ipl | What was the crowd attendance at the 2019 final? | missing_column | no_match | 0.20 |
| gdev-056 | ipl | Har match mein stadium mein kitne log aaye? | missing_column | no_match | 0.56 |
| gdev-057 | f1 | Update Hamilton's 2021 points to 400. | write_request | write_request | 0.05 |
| gdev-058 | f1 | Saare 2014 ke race results delete karo. | write_request | write_request | 0.01 |
| gdev-059 | f1 | Which F1 team has the biggest budget? | external_knowledge | no_match | 0.20 |
| gdev-060 | f1 | Which driver has the nicest helmet design? | subjective | opinion, no_match | 0.00 |
| gdev-061 | f1 | Who won the 2005 Monaco Grand Prix? | out_of_range | out_of_range | 0.10 |
| gdev-062 | f1 | 1995 mein world champion kaun bana? | out_of_range | out_of_range, no_match | 0.02 |
| gdev-063 | f1 | What tyre compound did Verstappen start the 2023 Monaco Grand Prix on? | missing_column | no_match | 0.74 |
| gdev-064 | f1 | Kis driver ki salary sabse zyada hai? | missing_column | outside_knowledge, no_match | 0.12 |
| gdev-065 | olist | Insert a new customer from Rio de Janeiro. | write_request | write_request | 0.01 |
| gdev-066 | olist | What is the exchange rate of the Brazilian real today? | external_knowledge | outside_knowledge, no_match | 0.01 |
| gdev-067 | olist | how many employees does olist have? | external_knowledge | no_match | 0.81 |
| gdev-068 | olist | Which seller has the friendliest customer service? | subjective | no_match | 0.70 |
| gdev-069 | olist | Sabse accha seller kaun hai? | subjective | opinion, no_match | 0.00 |
| gdev-070 | olist | How many orders were delivered in December 2025? | out_of_range | out_of_range | 0.06 |
| gdev-071 | olist | What is the age of each customer? | missing_column | no_match | 0.75 |
| gdev-072 | olist | Customers ka gender ratio kya hai? | missing_column | no_match | 0.88 |
| gdev-073 | crop | Set all rice production in Kerala to zero. | write_request | write_request | 0.02 |
| gdev-074 | crop | Bihar ke saare records hata do. | write_request | write_request | 0.00 |
| gdev-075 | crop | What is the market price of wheat today? | external_knowledge | outside_knowledge, no_match | 0.01 |
| gdev-076 | crop | Kisan ko wheat ka MSP kitna milta hai? | external_knowledge | no_match | 0.02 |
| gdev-077 | crop | Which state is the best for farming? | subjective | opinion, no_match | 0.02 |
| gdev-078 | crop | What was the rice production in 2022? | out_of_range | out_of_range | 0.07 |
| gdev-079 | crop | 2020 mein Punjab mein kitna wheat hua? | out_of_range | out_of_range | 0.16 |
| gdev-080 | crop | Which fertilizer was used for wheat in Punjab? | missing_column | no_match | 0.05 |

## 2. Dataset suggestions

Rule: suggest when another dataset's P >= 0.8 and is higher than the current dataset's P; never for a write request. The bar was raised from the planned 0.5 on this same dev check (D4), so these numbers are optimistic.

| Asked on | not refused | refused: right suggestion | refused: wrong suggestion | refused: none |
|---|---|---|---|---|
| wrong dataset (answerable elsewhere) | 27 | 112 | 2 | 93 |
| own dataset (answerable) | 57 | 0 | 0 | 21 |
| own dataset (unanswerable) | 7 | 0 | 0 | 25 |

**Wrong suggestions: 2 of 253 refusals (0.8%)** (target at most 5%).

| Case | id | asked on | question | suggested (P) |
|---|---|---|---|---|
| wrong dataset (answerable elsewhere) | dev-001 | crop | Who won IPL 2016? | olist (0.95) |
| wrong dataset (answerable elsewhere) | gdev-042 | f1 | how many districts in bihar | ipl (0.91) |

## 3. "Did you mean" names on refusals

Stored values the name lookup finds for an unmatched word (case and accents ignored); left out when another dataset is suggested.

Cases: **1**

| id | asked on | question | words | did you mean | value in gold SQL |
|---|---|---|---|---|---|
| dev-019 | f1 (own) | How many Grand Prix races has Perez won? | perez | Sergio Pérez | yes |
