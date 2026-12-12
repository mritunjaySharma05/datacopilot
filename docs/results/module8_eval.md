# Module 8: tie rule (I-11) and olist category note (I-12), before / after (Groq)

SQL step only (no gate), as in the Module 6 dev evaluation; dev, demo, e2e and UAT questions only.

Mode **after-first** (Groq free-plan daily token cap): every question ran with the Module 8 prompt; the Module 7 prompt ran only where that answer was wrong, plus the questions that had already run both arms before the cap stopped the first run. "before" totals therefore cover fewer questions than "after".

| | before (Module 7) | after (Module 8) |
|---|---|---|
| Dev questions run | 37 | 78 |
| ... strict correct | 18 | 57 |
| ... relaxed correct | 28 | 68 |
| Probes run / passed | 0 / 0 | 13 / 13 |

- Right before, wrong after (strict): **gdev-002, gdev-048**
- Wrong before, right after (strict): none
- Wrong after with no before run yet (unresolved): none
- Not yet run with the new prompt: none
- Tie probe (UAT "most trophies" returns MI and CSK): **pass**
- Ship rule (no regression, nothing unresolved, tie probe passes): **NOT met**

## Probes

| Probe | before | after | after SQL |
|---|---|---|---|
| tie: most titles (UAT P1) | - | ok | `WITH finals AS (     SELECT         season,         date,         winner,         eliminator,         COALESCE(winner, eliminator) AS champion     FROM ipl_matches im     WHERE date = (         SELECT MAX(date)         FROM ipl_matches im2         WHERE im2.season = im.season     ) ) SELECT     champion AS team,     COUNT(*) AS trophies FROM finals GROUP BY champion HAVING COUNT(*) = (     SELECT MAX(cnt)     FROM (         SELECT COUNT(*) AS cnt         FROM finals         GROUP BY champion     ) t )` |
| category: top by products (UAT P2) | - | ok | `WITH category_counts AS (     SELECT         p.product_category_name,         COALESCE(t.product_category_name_english, p.product_category_name) AS category_name,         COUNT(*) AS product_count     FROM products p     LEFT JOIN product_category_name_translation t USING (product_category_name)     GROUP BY p.product_category_name ) SELECT     category_name,     product_count FROM category_counts WHERE product_count = (SELECT MAX(product_count) FROM category_counts)` |
| category: orders per category | - | ok | `WITH order_category AS (     SELECT oi.order_id,            p.product_category_name     FROM order_items AS oi     JOIN products AS p       ON oi.product_id = p.product_id ) SELECT COALESCE(pct.product_category_name_english, oc.product_category_name) AS category,        COUNT(DISTINCT oc.order_id) AS order_count FROM order_category AS oc LEFT JOIN product_category_name_translation AS pct        ON oc.product_category_name = pct.product_category_name GROUP BY category ORDER BY order_count DESC` |
| demo: rice top 5 | - | ok | `SELECT     state_name,     SUM(production) AS total_production FROM crop_production WHERE crop = 'Rice' GROUP BY state_name ORDER BY total_production DESC LIMIT 5` |
| demo: payment types (Hinglish) | - | ok | `SELECT     payment_type,     COUNT(DISTINCT order_id) AS order_count FROM order_payments GROUP BY payment_type` |
| demo: wheat by year | - | ok | `SELECT     crop_year,     SUM(production) AS total_production FROM crop_production WHERE crop = 'Wheat'   AND crop_year BETWEEN 2005 AND 2014 GROUP BY crop_year ORDER BY crop_year` |
| demo: IPL 2016 | - | ok | `WITH final_match AS (     SELECT *     FROM ipl_matches     WHERE season = 2016       AND date = (SELECT MAX(date) FROM ipl_matches WHERE season = 2016) ) SELECT COALESCE(winner, eliminator) AS champion FROM final_match` |
| demo: Kohli runs (Hinglish) | - | ok | `SELECT SUM(runs_off_bat) AS total_runs FROM ipl_deliveries WHERE striker = 'V Kohli'` |
| demo: most used payment (Hinglish) | - | ok | `WITH payment_counts AS (     SELECT         payment_type,         COUNT(DISTINCT order_id) AS order_cnt     FROM order_payments     GROUP BY payment_type ) SELECT     payment_type,     order_cnt FROM payment_counts WHERE order_cnt = (SELECT MAX(order_cnt) FROM payment_counts)` |
| demo: F1 team wins 2023 | - | ok | `SELECT     team_name,     COUNT(*) AS wins FROM f1_session_results WHERE season = 2023   AND session_type = 'R'   AND position = 1 GROUP BY team_name ORDER BY wins DESC` |
| demo: orders per month 2017 | - | ok | `SELECT      strftime('%Y-%m', order_purchase_timestamp) AS month,     COUNT(*) AS orders_count FROM orders WHERE strftime('%Y', order_purchase_timestamp) = '2017' GROUP BY month ORDER BY month` |
| e2e: distinct states | - | ok | `SELECT COUNT(DISTINCT state_name) AS distinct_state_count FROM crop_production` |
| e2e: Kohli runs | - | ok | `SELECT SUM(runs_off_bat) AS total_runs FROM ipl_deliveries WHERE striker = 'V Kohli'` |

## Dev questions whose strict result changed

| id | before | after |
|---|---|---|
| gdev-002 | True | False |
| gdev-048 | True | False |

Raw results: `data/results/module8_eval.csv` (gitignored).
