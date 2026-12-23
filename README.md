# Zippto Night Owl: do night orders burn cash or build a habit?

Zippto, a 10-minute grocery app, launched midnight-to-4 AM delivery in 4 cities and waived the delivery fee for a random half of users. The CFO thinks nights burn cash; Growth says they build a habit. This repo settles it with data: ~340,000 raw order rows over 16 weeks, cleaned, costed and tested.

| Deliverable | Where |
|---|---|
| Report (all 12 answers, with queries) | [`reports/analysis_report.pdf`](reports/analysis_report.pdf) |
| CFO memo (1 page) | [`reports/CFO_memo.pdf`](reports/CFO_memo.pdf) |
| SQL | [`sql/data_cleaning.sql`](sql/data_cleaning.sql), [`sql/business_questions.sql`](sql/business_questions.sql) |
| Notebooks | [`notebooks/`](notebooks) |

## The answer in four lines

- **Nights burn cash today:** a night order loses **Rs 21.52**, a day order earns **Rs 97.17**. Nights lost Rs 6.3 lakh in 8 weeks.
- **But the order itself is fine:** it makes Rs 48.71 before the cost of keeping stores open (Rs 70.23 per order). The problem is orders per store, and it sits in **Hyderabad and Gurugram** (about 23 orders a store-night against 37-47 needed). Bengaluru and Mumbai are near break-even.
- **Free delivery bought orders, not a habit:** +14.9% night orders per user (95% CI 10.0% to 19.7%), no new night users, lift faded from +37% to 0% in 8 weeks, margin per user went down.
- **Decision:** end free delivery, keep nights in Bengaluru and Mumbai, give Hyderabad and Gurugram a 4-week test on fewer night stores with a stop rule.

## Answer table: the 12 business questions

Night = 00:00-04:00 IST. Since launch = on or after 28 Sep 2026 00:00 IST. Cleaned, delivered orders only. Each answer is produced by the query named, and again in Python by `src/metrics.py::twelve_answers`; the two agree on all 12 (checked in `notebooks/03_business_analysis.ipynb`).

| # | Question | Answer | Query |
|---|---|---|---|
| 1 | Delivered orders after cleaning (16 weeks) | **316,981** | `business_questions.sql` Q1 |
| 2 | Net GMV by city since launch, ranked | **1. Bengaluru Rs 32,123,771.74 · 2. Mumbai Rs 29,164,027.49 · 3. Gurugram Rs 17,017,372.66 · 4. Hyderabad Rs 16,815,852.52** | Q2 |
| 3 | Night share of orders since launch | **16.89%** | Q3 |
| 4 | AOV, night / day | **Rs 475.08 / Rs 575.30** | Q4 |
| 5 | On-time %, night / day | **80.31% / 66.58%** | Q5 |
| 6 | Contribution margin per order, night / day | **-Rs 21.52 / Rs 97.17** | Q6 |
| 7 | City with the most negative margin per night order | **Hyderabad (-Rs 52.14)** | Q7 |
| 8 | Night repeat rate | **85.72%** (7,687 of 8,968) | Q8 |
| 9 | Refund rate, night / day | **2.72% / 1.81%** | Q9 |
| 10 | Duplicate order rows removed | **3,702** | Q10 |
| 11 | Raw rows stamped in UTC | **102,224** | Q11 |
| 12 | Night orders per assigned user: free delivery / control / lift | **0.7467 / 0.6501 / +14.85%** | Q12 |

The full query text for each answer is in the report and on the dashboard's "12 answers" page.

## Data quality (M1)

| # | Issue | Rows before | Rows affected | Rows after | Fix |
|---|---|---|---|---|---|
| 1 | UTC timestamps (`legacy_pos`, ISO string ending in `Z`) mixed with IST (`app`) | 340,249 | 102,224 | 340,249 | +05:30 on UTC rows. 16,388 order rows would otherwise sit in the wrong night/day bucket |
| 2 | 13 city spellings for 4 cities | 340,249 | 102,359 | 340,249 | Trim, lower-case, map aliases |
| 3 | Duplicate order rows | 340,249 | 3,702 | 336,547 | One row per `order_id` (1,547 were the same order exported by both systems) |
| 4 | Test orders | 336,547 | 900 | 335,647 | Removed |
| 5 | Refunds as negative rows | 335,647 | 10,005 | 325,642 | Moved to a refunds table linked by `order_id` |
| 6 | Cancelled orders | 325,642 | 8,661 | 316,981 | Removed (delivered only) |

## How margin is computed (M2)

```
net revenue   = 22% x (GMV - discount) + delivery fee
contribution  = net revenue - rider cost (by IST hour) - Rs 7 packaging - night store cost
night store cost = Rs 2,300 x 16 night-enabled stores x 56 nights since launch = Rs 2,060,800
                   (every store-night counted, including any with no orders)
```

## Repository structure

```
zippto-night-owl/
├── data/
│   ├── raw/            original files (orders.csv is gzipped to stay small)
│   └── processed/      orders_clean.csv.gz, refunds_clean.csv, data_quality_log.csv, results.json
├── notebooks/
│   ├── 01_data_understanding.ipynb   every issue in the raw data, with counts
│   ├── 02_data_cleaning.ipynb        the fixes, before/after counts, checks
│   ├── 03_business_analysis.ipynb    the 12 answers, Python vs SQL cross-check
│   ├── 04_unit_economics.ipynb       margin build-up by hour band and city
│   └── 05_ab_testing.ipynb           experiment readout, novelty, bonus analysis
├── sql/
│   ├── data_cleaning.sql             DuckDB: raw -> orders_clean, refunds_clean
│   └── business_questions.sql        one query per question
├── dashboard/
│   ├── app.py                        Streamlit dashboard
│   └── export_web_data.py            data export for the live web dashboard
├── reports/
│   ├── CFO_memo.pdf
│   └── analysis_report.pdf
├── src/
│   ├── preprocessing.py              cleaning pipeline
│   ├── metrics.py                    every metric, the experiment and the forecast
│   ├── report_content.py             memo wording built from the results
│   └── reports.py                    PDF builder
├── requirements.txt
└── README.md
```

## Run it

```bash
pip install -r requirements.txt
python -m src.preprocessing        # raw -> data/processed (prints the data quality log)
python -m src.metrics              # 12 answers, unit economics, experiment -> results.json
python -m src.report_content && python -m src.reports   # rebuild the PDFs
streamlit run dashboard/app.py     # dashboard on http://localhost:8501

# SQL route (DuckDB CLI)
duckdb zippto.duckdb < sql/data_cleaning.sql
duckdb zippto.duckdb < sql/business_questions.sql
```

## Experiment readout (M4), in short

- **Randomisation:** 21,098 vs 20,902 users (p = 0.34), balanced on city and pre-launch orders and GMV. Signup tenure differs by 3 days (p = 0.009); adjusting for it does not change the result.
- **Conversion:** 21.5% vs 21.2% placed a night order (p = 0.38): no effect.
- **Frequency:** +0.097 night orders per user (95% CI 0.067 to 0.126), +14.9%.
- **AOV:** Rs 475.54 vs Rs 474.54 (p = 0.74): no effect.
- **Margin:** -Rs 24.73 per night order; total margin per user -Rs 7.47 (95% CI -13.77 to -1.16).
- **Novelty:** lift fell 4.3 points a week, from +37% to 0% by week 8.

## Bonus

- **Do night users order more in the day?** No (difference-in-differences -0.007 orders a week, p = 0.09; experiment p = 0.28). Night orders are extra orders, though: day volume did not drop.
- **4-week night demand forecast:** about 3,500 night orders a week (13,990 in total), back-test error 3.3%.

## AI judgment (M7)

This analysis was built with an AI coding assistant. Where it helped, how each result was checked (two independent builds in SQL and Python, row-count reconciliation, a tested dashboard) and the places it was wrong (the duplicate count, a hard-coded margin, an unverified claim in the memo draft, a statistical shortcut) are written up in section 7 of the report.
