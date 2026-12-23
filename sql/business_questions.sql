-- Zippto Night Owl - the 12 business questions (DuckDB SQL)
-- Run after data_cleaning.sql:   duckdb zippto.duckdb < sql/business_questions.sql
-- Night = 00:00-04:00 IST. Since launch = created_at_ist >= 2026-09-28 00:00.

-- Q1. Delivered orders after cleaning (all 16 weeks)
SELECT 'Q1' AS q, count(*) AS delivered_orders FROM orders_clean;

-- Q2. Net GMV (GMV minus refunds) by city since launch, ranked
SELECT 'Q2' AS q, city,
       round(sum(gmv), 2) AS gmv,
       round(sum(refund_amount), 2) AS refunds,
       round(sum(gmv) - sum(refund_amount), 2) AS net_gmv,
       rank() OVER (ORDER BY sum(gmv) - sum(refund_amount) DESC) AS rnk
FROM orders_clean WHERE since_launch GROUP BY city ORDER BY net_gmv DESC;

-- Q3. Share of orders since launch that are night orders
SELECT 'Q3' AS q, round(100.0 * count(*) FILTER (WHERE is_night) / count(*), 2) AS night_share_pct
FROM orders_clean WHERE since_launch;

-- Q4. Average order value (GMV), night vs day, since launch
SELECT 'Q4' AS q, CASE WHEN is_night THEN 'night' ELSE 'day' END AS period, round(avg(gmv), 2) AS aov
FROM orders_clean WHERE since_launch GROUP BY is_night ORDER BY period DESC;

-- Q5. On-time % (delivered_minutes <= promised_minutes), night vs day, since launch
SELECT 'Q5' AS q, CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
       round(100.0 * avg(CASE WHEN on_time THEN 1 ELSE 0 END), 2) AS on_time_pct
FROM orders_clean WHERE since_launch GROUP BY is_night ORDER BY period DESC;

-- Q6. Contribution margin per order, night vs day, since launch.
--     Night store cost = Rs 2,300 x every night-enabled store x every night since launch,
--     including store-nights with no orders (the store_nights grid below).
CREATE OR REPLACE TABLE store_nights AS
SELECT s.store_id, s.city, CAST(d.night AS DATE) AS night, 2300.0 AS store_cost
FROM stores s
CROSS JOIN generate_series(DATE '2026-09-28',
                           (SELECT max(order_date) FROM orders_clean),
                           INTERVAL 1 DAY) AS d(night)
WHERE s.night_enabled;

SELECT 'Q6' AS q, period, orders,
       round(variable_cm / orders, 2) AS cm_before_store_cost,
       round(store_cost / orders, 2) AS store_cost_per_order,
       round((variable_cm - store_cost) / orders, 2) AS contribution_per_order
FROM (
    SELECT CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
           count(*) AS orders, sum(variable_cm) AS variable_cm,
           CASE WHEN is_night THEN (SELECT sum(store_cost) FROM store_nights) ELSE 0 END AS store_cost
    FROM orders_clean WHERE since_launch GROUP BY is_night
) ORDER BY period DESC;

-- Q7. City with the most negative contribution margin per night order
SELECT 'Q7' AS q, o.city, o.orders,
       round((o.variable_cm - c.store_cost) / o.orders, 2) AS contribution_per_night_order
FROM (SELECT city, count(*) AS orders, sum(variable_cm) AS variable_cm
      FROM orders_clean WHERE since_launch AND is_night GROUP BY city) o
JOIN (SELECT city, sum(store_cost) AS store_cost FROM store_nights GROUP BY city) c USING (city)
ORDER BY contribution_per_night_order;

-- Q8. Night repeat rate: of customers with a night order since launch, % with 2 or more
SELECT 'Q8' AS q, count(*) AS night_customers,
       count(*) FILTER (WHERE n >= 2) AS with_2_plus,
       round(100.0 * count(*) FILTER (WHERE n >= 2) / count(*), 2) AS repeat_rate_pct
FROM (SELECT customer_id, count(*) AS n FROM orders_clean WHERE since_launch AND is_night GROUP BY 1);

-- Q9. Refund rate (refunded GMV as % of GMV), night vs day, since launch
SELECT 'Q9' AS q, CASE WHEN is_night THEN 'night' ELSE 'day' END AS period,
       round(100.0 * sum(refund_amount) / sum(gmv), 2) AS refund_rate_pct
FROM orders_clean WHERE since_launch GROUP BY is_night ORDER BY period DESC;

-- Q10. Duplicate order rows removed
SELECT 'Q10' AS q, count(*) - count(DISTINCT order_id) AS duplicate_rows_removed FROM raw_orders;

-- Q11. Raw rows with timestamps stamped in UTC
SELECT 'Q11' AS q, count(*) AS utc_rows FROM raw_orders WHERE created_at LIKE '%Z';

-- Q12. Experiment: night orders per assigned user since launch, and % lift
WITH users AS (SELECT experiment_group, count(*) AS users FROM experiment GROUP BY 1),
     nights AS (SELECT e.experiment_group, count(*) AS night_orders
                FROM orders_clean o JOIN experiment e USING (customer_id)
                WHERE o.since_launch AND o.is_night GROUP BY 1),
     rates AS (SELECT experiment_group, users, night_orders, night_orders * 1.0 / users AS per_user
               FROM users JOIN nights USING (experiment_group))
SELECT 'Q12' AS q, experiment_group, users, night_orders, round(per_user, 4) AS night_orders_per_user,
       round(100.0 * (per_user / (SELECT per_user FROM rates WHERE experiment_group = 'control') - 1), 2) AS lift_vs_control_pct
FROM rates ORDER BY experiment_group DESC;
