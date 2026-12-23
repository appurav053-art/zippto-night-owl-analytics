-- Zippto Night Owl - data cleaning (DuckDB SQL)
-- Run from the repo root:   duckdb zippto.duckdb < sql/data_cleaning.sql
-- Produces: orders_clean (one row per real delivered order, IST), refunds_clean, data_quality_log

CREATE OR REPLACE TABLE raw_orders AS
SELECT * FROM read_csv('data/raw/orders.csv.gz', header = true, all_varchar = true);

CREATE OR REPLACE TABLE stores      AS SELECT * FROM read_csv('data/raw/stores.csv', header = true);
CREATE OR REPLACE TABLE customers   AS SELECT * FROM read_csv('data/raw/customers.csv', header = true);
CREATE OR REPLACE TABLE experiment  AS SELECT * FROM read_csv('data/raw/experiment_assignment.csv', header = true);
CREATE OR REPLACE TABLE rider_cost  AS SELECT * FROM read_csv('data/raw/cost_rider_by_hour.csv', header = true);

-- Step 1 + 2: timestamps to IST, city spellings to 4 canonical names ------------------
-- legacy_pos rows are ISO strings ending in 'Z' (UTC); app rows are naive IST.
CREATE OR REPLACE TABLE orders_typed AS
SELECT
    order_id, customer_id, store_id, rider_id,
    city AS city_raw,
    CASE lower(trim(city))
        WHEN 'bengaluru' THEN 'Bengaluru' WHEN 'bangalore' THEN 'Bengaluru' WHEN 'blr' THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'    WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'  WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad' WHEN 'hyd'       THEN 'Hyderabad'
    END AS city,
    created_at AS created_at_raw,
    created_at LIKE '%Z' AS ts_was_utc,
    CASE WHEN created_at LIKE '%Z'
         THEN CAST(replace(replace(created_at, 'T', ' '), 'Z', '') AS TIMESTAMP) + INTERVAL '5 hours 30 minutes'
         ELSE CAST(created_at AS TIMESTAMP)
    END AS created_at_ist,
    source_system, status,
    CAST(gmv AS DOUBLE) AS gmv,
    CAST(discount AS DOUBLE) AS discount,
    CAST(delivery_fee AS DOUBLE) AS delivery_fee,
    NULLIF(promo_code, '') AS promo_code,
    CAST(promised_minutes AS INTEGER) AS promised_minutes,
    TRY_CAST(NULLIF(delivered_minutes, '') AS DOUBLE) AS delivered_minutes,
    lower(is_test) = 'true' AS is_test
FROM raw_orders;

-- Step 3: duplicates. The same order_id appears twice, either as an exact copy or as the
-- same order exported by both systems (UTC copy + IST copy). After step 1 + 2 they are identical.
CREATE OR REPLACE TABLE orders_dedup AS
SELECT * EXCLUDE (rn) FROM (
    SELECT *, row_number() OVER (PARTITION BY order_id ORDER BY source_system) AS rn
    FROM orders_typed
) WHERE rn = 1;

-- Step 4: test orders ---------------------------------------------------------------
CREATE OR REPLACE TABLE orders_real AS
SELECT * FROM orders_dedup
WHERE NOT (is_test OR customer_id = 'C_TEST_QA' OR order_id LIKE 'T%');

-- Step 5: refunds are negative rows; move them to their own table keyed by the original order
CREATE OR REPLACE TABLE refunds_clean AS
SELECT r.order_id AS refund_id,
       regexp_replace(r.order_id, '-R$', '') AS order_id,
       r.created_at_ist AS refunded_at_ist,
       -r.gmv AS refund_amount
FROM orders_real r
WHERE r.status = 'REFUNDED'
  AND regexp_replace(r.order_id, '-R$', '') IN (SELECT order_id FROM orders_real WHERE status = 'DELIVERED');

-- Step 6: delivered orders only, plus derived columns --------------------------------
CREATE OR REPLACE TABLE orders_clean AS
SELECT
    o.order_id, o.customer_id, o.store_id, o.rider_id, o.city, o.created_at_ist,
    CAST(o.created_at_ist AS DATE) AS order_date,
    CAST(floor(date_diff('day', DATE '2026-08-03', CAST(o.created_at_ist AS DATE)) / 7) AS INTEGER) + 1 AS week,
    hour(o.created_at_ist) AS hour,
    hour(o.created_at_ist) < 4 AS is_night,
    o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00' AS since_launch,
    o.source_system, o.gmv, o.discount, o.delivery_fee, o.promo_code,
    o.promised_minutes, o.delivered_minutes,
    o.delivered_minutes <= o.promised_minutes AS on_time,
    COALESCE(rf.refund_amount, 0) AS refund_amount,
    0.22 * (o.gmv - o.discount) + o.delivery_fee AS net_revenue,
    rc.rider_cost_per_order AS rider_cost,
    7.0 AS packaging_cost,
    0.22 * (o.gmv - o.discount) + o.delivery_fee - rc.rider_cost_per_order - 7.0 AS variable_cm
FROM orders_real o
JOIN rider_cost rc ON rc.hour = hour(o.created_at_ist)
LEFT JOIN (SELECT order_id, sum(refund_amount) AS refund_amount FROM refunds_clean GROUP BY 1) rf USING (order_id)
WHERE o.status = 'DELIVERED';

-- Data quality log: rows before / affected / after for each step ----------------------
CREATE OR REPLACE TABLE data_quality_log AS
SELECT 1 AS step, 'UTC timestamps converted to IST' AS issue,
       (SELECT count(*) FROM raw_orders) AS rows_before,
       (SELECT count(*) FROM orders_typed WHERE ts_was_utc) AS rows_affected,
       (SELECT count(*) FROM orders_typed) AS rows_after
UNION ALL SELECT 2, 'City spellings normalised',
       (SELECT count(*) FROM orders_typed),
       (SELECT count(*) FROM orders_typed WHERE city_raw <> city),
       (SELECT count(*) FROM orders_typed)
UNION ALL SELECT 3, 'Duplicate order rows removed',
       (SELECT count(*) FROM orders_typed),
       (SELECT count(*) FROM orders_typed) - (SELECT count(*) FROM orders_dedup),
       (SELECT count(*) FROM orders_dedup)
UNION ALL SELECT 4, 'Test orders removed',
       (SELECT count(*) FROM orders_dedup),
       (SELECT count(*) FROM orders_dedup) - (SELECT count(*) FROM orders_real),
       (SELECT count(*) FROM orders_real)
UNION ALL SELECT 5, 'Refund rows moved to refunds table',
       (SELECT count(*) FROM orders_real),
       (SELECT count(*) FROM orders_real WHERE status = 'REFUNDED'),
       (SELECT count(*) FROM orders_real WHERE status <> 'REFUNDED')
UNION ALL SELECT 6, 'Cancelled orders removed',
       (SELECT count(*) FROM orders_real WHERE status <> 'REFUNDED'),
       (SELECT count(*) FROM orders_real WHERE status = 'CANCELLED'),
       (SELECT count(*) FROM orders_clean)
ORDER BY step;

SELECT * FROM data_quality_log;
