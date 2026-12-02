-- ============================================================================
-- LOGIPULSE DATA PLATFORM — DIMENSIONAL DATA WAREHOUSE DDL
-- Phase 3: Star Schema (4 Dimensions + 1 Fact Table)
-- SCD Type 1 Dimensions; Surrogate Keys; 5 Role-Playing Date Foreign Keys.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS warehouse;

-- 1. warehouse.dim_date
-- Grain: 1 row per calendar day (2016-01-01 to 2020-12-31) + 2 special members (-1, -2).
CREATE TABLE IF NOT EXISTS warehouse.dim_date (
    date_key INTEGER PRIMARY KEY,
    calendar_date DATE UNIQUE NULL,
    year INTEGER NULL,
    quarter INTEGER NULL,
    month INTEGER NULL,
    month_name VARCHAR(20) NOT NULL,
    day_of_month INTEGER NULL,
    day_of_week INTEGER NULL,
    day_name VARCHAR(20) NOT NULL,
    is_weekend BOOLEAN NULL
);

-- 2. warehouse.dim_customer (SCD Type 1)
-- Grain: 1 row per customer_id (order-specific customer record).
-- Preserves non-unique customer_unique_id for recurring buyer analytics.
CREATE TABLE IF NOT EXISTS warehouse.dim_customer (
    customer_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    customer_id VARCHAR(32) NOT NULL UNIQUE,
    customer_unique_id VARCHAR(32) NOT NULL,
    customer_zip_code_prefix VARCHAR(10) NOT NULL,
    customer_city VARCHAR(100) NOT NULL,
    customer_state VARCHAR(2) NOT NULL,
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_dim_customer_unique_id ON warehouse.dim_customer (customer_unique_id);
CREATE INDEX IF NOT EXISTS idx_dim_customer_state ON warehouse.dim_customer (customer_state);

-- 3. warehouse.dim_product (SCD Type 1)
-- Grain: 1 row per product_id.
CREATE TABLE IF NOT EXISTS warehouse.dim_product (
    product_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id VARCHAR(32) NOT NULL UNIQUE,
    product_category_name_pt VARCHAR(100) NULL,
    product_category_name_en VARCHAR(100) NOT NULL,
    product_name_length INTEGER NULL,
    product_description_length INTEGER NULL,
    product_photos_qty INTEGER NULL,
    product_weight_g NUMERIC(10, 2) NULL,
    product_length_cm NUMERIC(10, 2) NULL,
    product_height_cm NUMERIC(10, 2) NULL,
    product_width_cm NUMERIC(10, 2) NULL,
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_dim_product_category_en ON warehouse.dim_product (product_category_name_en);

-- 4. warehouse.dim_seller (SCD Type 1)
-- Grain: 1 row per seller_id.
CREATE TABLE IF NOT EXISTS warehouse.dim_seller (
    seller_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    seller_id VARCHAR(32) NOT NULL UNIQUE,
    seller_zip_code_prefix VARCHAR(10) NOT NULL,
    seller_city VARCHAR(100) NOT NULL,
    seller_state VARCHAR(2) NOT NULL,
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_dim_seller_state ON warehouse.dim_seller (seller_state);

-- 5. warehouse.fact_order_items
-- Grain: 1 row per individual item in an order, enforced via UNIQUE(order_id, order_item_id).
-- Analytical Safeguard:
--   * price, freight_value, total_item_value are item-level additive measures.
--   * delivery_duration_days and delivery_delay_days are order-level measures repeated across items;
--     analytical queries must deduplicate by order_id when aggregating delivery SLAs.
--   * Payments remain outside this fact table at payment grain to prevent Cartesian multiplication.
CREATE TABLE IF NOT EXISTS warehouse.fact_order_items (
    order_item_fact_key BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    order_id VARCHAR(32) NOT NULL,
    order_item_id INTEGER NOT NULL,
    customer_key BIGINT NOT NULL REFERENCES warehouse.dim_customer(customer_key),
    product_key BIGINT NOT NULL REFERENCES warehouse.dim_product(product_key),
    seller_key BIGINT NOT NULL REFERENCES warehouse.dim_seller(seller_key),
    order_purchase_date_key INTEGER NOT NULL REFERENCES warehouse.dim_date(date_key),
    order_approved_date_key INTEGER NOT NULL REFERENCES warehouse.dim_date(date_key),
    delivered_carrier_date_key INTEGER NOT NULL REFERENCES warehouse.dim_date(date_key),
    delivered_customer_date_key INTEGER NOT NULL REFERENCES warehouse.dim_date(date_key),
    estimated_delivery_date_key INTEGER NOT NULL REFERENCES warehouse.dim_date(date_key),
    order_status VARCHAR(20) NOT NULL,
    is_delivered BOOLEAN NOT NULL,
    price NUMERIC(10, 2) NOT NULL CHECK (price > 0),
    freight_value NUMERIC(10, 2) NOT NULL CHECK (freight_value >= 0),
    total_item_value NUMERIC(10, 2) NOT NULL CHECK (total_item_value > 0),
    delivery_duration_days NUMERIC(10, 2) NULL,
    delivery_delay_days NUMERIC(10, 2) NULL,
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (order_id, order_item_id)
);

CREATE INDEX IF NOT EXISTS idx_fact_order_items_order_id ON warehouse.fact_order_items (order_id);
CREATE INDEX IF NOT EXISTS idx_fact_order_items_customer_key ON warehouse.fact_order_items (customer_key);
CREATE INDEX IF NOT EXISTS idx_fact_order_items_product_key ON warehouse.fact_order_items (product_key);
CREATE INDEX IF NOT EXISTS idx_fact_order_items_seller_key ON warehouse.fact_order_items (seller_key);
CREATE INDEX IF NOT EXISTS idx_fact_order_items_purchase_date ON warehouse.fact_order_items (order_purchase_date_key);
CREATE INDEX IF NOT EXISTS idx_fact_order_items_approved_date ON warehouse.fact_order_items (order_approved_date_key);
CREATE INDEX IF NOT EXISTS idx_fact_order_items_carrier_date ON warehouse.fact_order_items (delivered_carrier_date_key);
CREATE INDEX IF NOT EXISTS idx_fact_order_items_delivered_date ON warehouse.fact_order_items (delivered_customer_date_key);
CREATE INDEX IF NOT EXISTS idx_fact_order_items_estimated_date ON warehouse.fact_order_items (estimated_delivery_date_key);

