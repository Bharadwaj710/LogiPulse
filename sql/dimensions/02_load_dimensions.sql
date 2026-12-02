-- ============================================================================
-- LOGIPULSE DATA PLATFORM — WAREHOUSE DIMENSION LOADER
-- Phase 3: Truncates fact before dimensions (NO CASCADE, RESTART IDENTITY),
-- then loads all 4 dimensions in deterministic order.
-- ============================================================================

-- Step 1: Single-statement truncation (fact before dimensions, NO CASCADE)
TRUNCATE TABLE
    warehouse.fact_order_items,
    warehouse.dim_customer,
    warehouse.dim_product,
    warehouse.dim_seller,
    warehouse.dim_date
RESTART IDENTITY;

-- Step 2: Load dim_date special members (-1 Unknown, -2 Not Applicable) + calendar series
INSERT INTO warehouse.dim_date (
    date_key, calendar_date, year, quarter, month, month_name,
    day_of_month, day_of_week, day_name, is_weekend
)
VALUES
    (-1, NULL, NULL, NULL, NULL, 'Unknown', NULL, NULL, 'Unknown', NULL),
    (-2, NULL, NULL, NULL, NULL, 'Not Applicable', NULL, NULL, 'Not Applicable', NULL);

INSERT INTO warehouse.dim_date (
    date_key, calendar_date, year, quarter, month, month_name,
    day_of_month, day_of_week, day_name, is_weekend
)
SELECT
    TO_CHAR(d, 'YYYYMMDD')::INTEGER AS date_key,
    d::DATE AS calendar_date,
    EXTRACT(YEAR FROM d)::INTEGER AS year,
    EXTRACT(QUARTER FROM d)::INTEGER AS quarter,
    EXTRACT(MONTH FROM d)::INTEGER AS month,
    TRIM(TO_CHAR(d, 'Month')) AS month_name,
    EXTRACT(DAY FROM d)::INTEGER AS day_of_month,
    EXTRACT(ISODOW FROM d)::INTEGER AS day_of_week,
    TRIM(TO_CHAR(d, 'Day')) AS day_name,
    (EXTRACT(ISODOW FROM d) IN (6, 7)) AS is_weekend
FROM generate_series('2016-01-01'::DATE, '2020-12-31'::DATE, '1 day'::INTERVAL) AS d
ORDER BY d;

-- Step 3: Load dim_customer deterministically ordered by customer_id
INSERT INTO warehouse.dim_customer (
    customer_id,
    customer_unique_id,
    customer_zip_code_prefix,
    customer_city,
    customer_state
)
SELECT
    customer_id,
    customer_unique_id,
    customer_zip_code_prefix,
    customer_city,
    customer_state
FROM staging.stg_customers
ORDER BY customer_id;

-- Step 4: Load dim_product deterministically ordered by product_id
INSERT INTO warehouse.dim_product (
    product_id,
    product_category_name_pt,
    product_category_name_en,
    product_name_length,
    product_description_length,
    product_photos_qty,
    product_weight_g,
    product_length_cm,
    product_height_cm,
    product_width_cm
)
SELECT
    product_id,
    product_category_name_pt,
    product_category_name_en,
    product_name_length,
    product_description_length,
    product_photos_qty,
    product_weight_g,
    product_length_cm,
    product_height_cm,
    product_width_cm
FROM staging.stg_products
ORDER BY product_id;

-- Step 5: Load dim_seller deterministically ordered by seller_id
INSERT INTO warehouse.dim_seller (
    seller_id,
    seller_zip_code_prefix,
    seller_city,
    seller_state
)
SELECT
    seller_id,
    seller_zip_code_prefix,
    seller_city,
    seller_state
FROM staging.stg_sellers
ORDER BY seller_id;

