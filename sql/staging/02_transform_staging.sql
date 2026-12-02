-- ============================================================================
-- LOGIPULSE DATA PLATFORM — STAGING TRANSFORMATIONS & QUALITY AUDIT
-- Phase 2: Idempotent Full-Refresh from raw.* to staging.*
-- Truncates child-first (NO CASCADE), loads parent-first, and logs all anomalies.
-- ============================================================================

-- Step 1: Child-first single-statement truncation (NO CASCADE)
-- PostgreSQL requires FK-linked tables to be truncated in a single TRUNCATE statement
-- when CASCADE is omitted, preventing accidental cross-schema truncation.
TRUNCATE TABLE
    staging.data_quality_issues,
    staging.stg_payments,
    staging.stg_order_items,
    staging.stg_orders,
    staging.stg_sellers,
    staging.stg_products,
    staging.stg_customers;

-- Step 2: Populate parent tables
INSERT INTO staging.stg_customers (
    customer_id,
    customer_unique_id,
    customer_zip_code_prefix,
    customer_city,
    customer_state
)
SELECT
    TRIM(customer_id),
    TRIM(customer_unique_id),
    CASE
        WHEN customer_zip_code_prefix BETWEEN 0 AND 99999
            THEN LPAD(customer_zip_code_prefix::TEXT, 5, '0')
        ELSE customer_zip_code_prefix::TEXT
    END AS customer_zip_code_prefix,
    LOWER(TRIM(customer_city)),
    UPPER(TRIM(customer_state))
FROM raw.customers;

INSERT INTO staging.stg_sellers (
    seller_id,
    seller_zip_code_prefix,
    seller_city,
    seller_state
)
SELECT
    TRIM(seller_id),
    CASE
        WHEN seller_zip_code_prefix BETWEEN 0 AND 99999
            THEN LPAD(seller_zip_code_prefix::TEXT, 5, '0')
        ELSE seller_zip_code_prefix::TEXT
    END AS seller_zip_code_prefix,
    LOWER(TRIM(seller_city)),
    UPPER(TRIM(seller_state))
FROM raw.sellers;

INSERT INTO staging.stg_products (
    product_id,
    product_category_name_pt,
    product_category_name_en,
    product_name_length,
    product_description_length,
    product_photos_qty,
    product_weight_g,
    product_length_cm,
    product_height_cm,
    product_width_cm,
    has_quality_flag
)
SELECT
    TRIM(p.product_id),
    LOWER(TRIM(p.product_category_name)) AS product_category_name_pt,
    CASE
        WHEN p.product_category_name IS NULL THEN 'Uncategorized'
        WHEN t.product_category_name_english IS NOT NULL THEN LOWER(TRIM(t.product_category_name_english))
        WHEN LOWER(TRIM(p.product_category_name)) = 'pc_gamer' THEN 'Gaming PCs'
        WHEN LOWER(TRIM(p.product_category_name)) = 'portateis_cozinha_e_preparadores_de_alimentos'
            THEN 'Kitchen appliances and food processors'
        ELSE LOWER(TRIM(p.product_category_name))
    END AS product_category_name_en,
    CASE
        WHEN p.product_name_lenght IS NOT NULL
         AND p.product_name_lenght = TRUNC(p.product_name_lenght)
         AND p.product_name_lenght >= 0
            THEN p.product_name_lenght::INTEGER
        ELSE NULL
    END AS product_name_length,
    CASE
        WHEN p.product_description_lenght IS NOT NULL
         AND p.product_description_lenght = TRUNC(p.product_description_lenght)
         AND p.product_description_lenght >= 0
            THEN p.product_description_lenght::INTEGER
        ELSE NULL
    END AS product_description_length,
    CASE
        WHEN p.product_photos_qty IS NOT NULL
         AND p.product_photos_qty = TRUNC(p.product_photos_qty)
         AND p.product_photos_qty >= 0
            THEN p.product_photos_qty::INTEGER
        ELSE NULL
    END AS product_photos_qty,
    p.product_weight_g,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm,
    COALESCE(
        p.product_category_name IS NULL
        OR p.product_name_lenght IS NULL
        OR p.product_description_lenght IS NULL
        OR p.product_photos_qty IS NULL
        OR p.product_weight_g IS NULL
        OR p.product_length_cm IS NULL
        OR p.product_height_cm IS NULL
        OR p.product_width_cm IS NULL
        OR p.product_weight_g <= 0
        OR (p.product_category_name IS NOT NULL AND t.product_category_name_english IS NULL),
        FALSE
    ) AS has_quality_flag
FROM raw.products p
LEFT JOIN raw.product_category_translation t
  ON LOWER(TRIM(p.product_category_name)) = LOWER(TRIM(t.product_category_name));

-- Step 3: Populate child tables
INSERT INTO staging.stg_orders (
    order_id,
    customer_id,
    order_status,
    order_purchase_timestamp,
    order_approved_at,
    order_delivered_carrier_date,
    order_delivered_customer_date,
    order_estimated_delivery_date,
    is_delivered,
    has_delivery_timestamp,
    has_quality_flag
)
SELECT
    TRIM(order_id),
    TRIM(customer_id),
    LOWER(TRIM(order_status)) AS order_status,
    order_purchase_timestamp,
    order_approved_at,
    order_delivered_carrier_date,
    order_delivered_customer_date,
    order_estimated_delivery_date,
    (LOWER(TRIM(order_status)) = 'delivered') AS is_delivered,
    (order_delivered_customer_date IS NOT NULL) AS has_delivery_timestamp,
    COALESCE(
        (LOWER(TRIM(order_status)) = 'delivered' AND order_delivered_customer_date IS NULL)
        OR (order_approved_at < order_purchase_timestamp)
        OR (order_delivered_carrier_date < order_approved_at)
        OR (order_delivered_customer_date < order_delivered_carrier_date)
        OR (order_delivered_customer_date < order_purchase_timestamp),
        FALSE
    ) AS has_quality_flag
FROM raw.orders;

INSERT INTO staging.stg_order_items (
    order_id,
    order_item_id,
    product_id,
    seller_id,
    shipping_limit_date,
    price,
    freight_value,
    total_item_value
)
SELECT
    TRIM(order_id),
    order_item_id,
    TRIM(product_id),
    TRIM(seller_id),
    shipping_limit_date,
    price,
    freight_value,
    (price + freight_value) AS total_item_value
FROM raw.order_items;

INSERT INTO staging.stg_payments (
    order_id,
    payment_sequential,
    payment_type,
    payment_installments,
    payment_value,
    has_quality_flag
)
SELECT
    TRIM(order_id),
    payment_sequential,
    LOWER(TRIM(payment_type)) AS payment_type,
    payment_installments,
    payment_value,
    (
        LOWER(TRIM(payment_type)) = 'not_defined'
        OR payment_value = 0
        OR payment_installments = 0
    ) AS has_quality_flag
FROM raw.payments;

-- Step 4: Populate staging.data_quality_issues (1 row per record_key + issue_type)
INSERT INTO staging.data_quality_issues (source_table, record_key, issue_type, severity, issue_detail)
-- Orders: delivered status with NULL customer delivery timestamp (8)
SELECT 'raw.orders', order_id, 'DELIVERED_NULL_DATE', 'WARNING',
       'Order has status=delivered but order_delivered_customer_date is NULL'
FROM raw.orders
WHERE LOWER(TRIM(order_status)) = 'delivered' AND order_delivered_customer_date IS NULL

UNION ALL
-- Orders: carrier handoff timestamp earlier than approval timestamp (1,359)
SELECT 'raw.orders', order_id, 'CARRIER_BEFORE_APPROVED', 'WARNING',
       'order_delivered_carrier_date (' || order_delivered_carrier_date || ') < order_approved_at (' || order_approved_at || ')'
FROM raw.orders
WHERE order_delivered_carrier_date < order_approved_at

UNION ALL
-- Orders: customer delivery timestamp earlier than carrier handoff timestamp (23)
SELECT 'raw.orders', order_id, 'CUSTOMER_BEFORE_CARRIER', 'WARNING',
       'order_delivered_customer_date (' || order_delivered_customer_date || ') < order_delivered_carrier_date (' || order_delivered_carrier_date || ')'
FROM raw.orders
WHERE order_delivered_customer_date < order_delivered_carrier_date

UNION ALL
-- Products: missing category name (610)
SELECT 'raw.products', product_id, 'MISSING_CATEGORY', 'WARNING',
       'product_category_name is NULL; mapped to uncategorized'
FROM raw.products
WHERE product_category_name IS NULL

UNION ALL
-- Products: missing name length (610)
SELECT 'raw.products', product_id, 'MISSING_NAME_LENGTH', 'WARNING',
       'product_name_lenght is NULL'
FROM raw.products
WHERE product_name_lenght IS NULL

UNION ALL
-- Products: missing description length (610)
SELECT 'raw.products', product_id, 'MISSING_DESCRIPTION_LENGTH', 'WARNING',
       'product_description_lenght is NULL'
FROM raw.products
WHERE product_description_lenght IS NULL

UNION ALL
-- Products: missing photos quantity (610)
SELECT 'raw.products', product_id, 'MISSING_PHOTOS_QTY', 'WARNING',
       'product_photos_qty is NULL'
FROM raw.products
WHERE product_photos_qty IS NULL

UNION ALL
-- Products: missing weight (2)
SELECT 'raw.products', product_id, 'MISSING_WEIGHT', 'WARNING',
       'product_weight_g is NULL'
FROM raw.products
WHERE product_weight_g IS NULL

UNION ALL
-- Products: missing length (2)
SELECT 'raw.products', product_id, 'MISSING_LENGTH', 'WARNING',
       'product_length_cm is NULL'
FROM raw.products
WHERE product_length_cm IS NULL

UNION ALL
-- Products: missing height (2)
SELECT 'raw.products', product_id, 'MISSING_HEIGHT', 'WARNING',
       'product_height_cm is NULL'
FROM raw.products
WHERE product_height_cm IS NULL

UNION ALL
-- Products: missing width (2)
SELECT 'raw.products', product_id, 'MISSING_WIDTH', 'WARNING',
       'product_width_cm is NULL'
FROM raw.products
WHERE product_width_cm IS NULL

UNION ALL
-- Products: non-positive weight (4)
SELECT 'raw.products', product_id, 'NONPOSITIVE_WEIGHT', 'WARNING',
       'product_weight_g <= 0 (' || product_weight_g || ')'
FROM raw.products
WHERE product_weight_g IS NOT NULL AND product_weight_g <= 0

UNION ALL
-- Products: untranslated Portuguese category (13)
SELECT 'raw.products', p.product_id, 'UNTRANSLATED_CATEGORY', 'WARNING',
       'Category "' || p.product_category_name || '" absent in raw.product_category_translation; fallback applied'
FROM raw.products p
LEFT JOIN raw.product_category_translation t
  ON LOWER(TRIM(p.product_category_name)) = LOWER(TRIM(t.product_category_name))
WHERE p.product_category_name IS NOT NULL
  AND t.product_category_name_english IS NULL

UNION ALL
-- Payments: undefined payment type (3)
SELECT 'raw.payments', order_id || ':' || payment_sequential, 'UNDEFINED_PAYMENT_TYPE', 'WARNING',
       'payment_type is not_defined'
FROM raw.payments
WHERE LOWER(TRIM(payment_type)) = 'not_defined'

UNION ALL
-- Payments: zero payment value (9)
SELECT 'raw.payments', order_id || ':' || payment_sequential, 'ZERO_PAYMENT_VALUE', 'WARNING',
       'payment_value = 0.00 (payment_type=' || payment_type || ')'
FROM raw.payments
WHERE payment_value = 0

UNION ALL
-- Payments: zero payment installments (2)
SELECT 'raw.payments', order_id || ':' || payment_sequential, 'ZERO_INSTALLMENTS', 'WARNING',
       'payment_installments = 0 (payment_type=' || payment_type || ')'
FROM raw.payments
WHERE payment_installments = 0

UNION ALL
-- Defensive: out-of-range customer ZIP prefixes (expected 0)
SELECT 'raw.customers', customer_id, 'INVALID_ZIP_RANGE', 'WARNING',
       'customer_zip_code_prefix out of [0, 99999]: ' || customer_zip_code_prefix
FROM raw.customers
WHERE customer_zip_code_prefix < 0 OR customer_zip_code_prefix > 99999

UNION ALL
-- Defensive: out-of-range seller ZIP prefixes (expected 0)
SELECT 'raw.sellers', seller_id, 'INVALID_ZIP_RANGE', 'WARNING',
       'seller_zip_code_prefix out of [0, 99999]: ' || seller_zip_code_prefix
FROM raw.sellers
WHERE seller_zip_code_prefix < 0 OR seller_zip_code_prefix > 99999;
