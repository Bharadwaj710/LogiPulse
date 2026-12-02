-- ============================================================================
-- LOGIPULSE DATA PLATFORM — STAGING SCHEMA DDL
-- Phase 2: Cleaned, Standardized, and Validated Staging Tables
-- Parent tables are created before child tables; all FKs are enforced.
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS staging;

-- 1. staging.stg_customers (Parent)
-- Grain: 1 row per customer_id (order-level customer token).
CREATE TABLE IF NOT EXISTS staging.stg_customers (
    customer_id VARCHAR(32) PRIMARY KEY,
    customer_unique_id VARCHAR(32) NOT NULL,
    customer_zip_code_prefix VARCHAR(10) NOT NULL,
    customer_city VARCHAR(100) NOT NULL,
    customer_state VARCHAR(2) NOT NULL CHECK (LENGTH(customer_state) = 2),
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2. staging.stg_sellers (Parent)
-- Grain: 1 row per seller_id.
CREATE TABLE IF NOT EXISTS staging.stg_sellers (
    seller_id VARCHAR(32) PRIMARY KEY,
    seller_zip_code_prefix VARCHAR(10) NOT NULL,
    seller_city VARCHAR(100) NOT NULL,
    seller_state VARCHAR(2) NOT NULL CHECK (LENGTH(seller_state) = 2),
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 3. staging.stg_products (Parent)
-- Grain: 1 row per product_id.
-- Standardizes raw 'lenght' typos and resolves English category translations.
CREATE TABLE IF NOT EXISTS staging.stg_products (
    product_id VARCHAR(32) PRIMARY KEY,
    product_category_name_pt VARCHAR(100) NULL,
    product_category_name_en VARCHAR(100) NOT NULL,
    product_name_length INTEGER NULL CHECK (product_name_length IS NULL OR product_name_length >= 0),
    product_description_length INTEGER NULL CHECK (product_description_length IS NULL OR product_description_length >= 0),
    product_photos_qty INTEGER NULL CHECK (product_photos_qty IS NULL OR product_photos_qty >= 0),
    product_weight_g NUMERIC(10, 2) NULL,
    product_length_cm NUMERIC(10, 2) NULL,
    product_height_cm NUMERIC(10, 2) NULL,
    product_width_cm NUMERIC(10, 2) NULL,
    has_quality_flag BOOLEAN NOT NULL DEFAULT FALSE,
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 4. staging.stg_orders (Child of stg_customers)
-- Grain: 1 row per order_id.
-- Timestamps are naive marketplace timestamps from source CSVs (UTC-3 assumption, not converted).
CREATE TABLE IF NOT EXISTS staging.stg_orders (
    order_id VARCHAR(32) PRIMARY KEY,
    customer_id VARCHAR(32) NOT NULL REFERENCES staging.stg_customers(customer_id),
    order_status VARCHAR(20) NOT NULL,
    order_purchase_timestamp TIMESTAMP NOT NULL,
    order_approved_at TIMESTAMP NULL,
    order_delivered_carrier_date TIMESTAMP NULL,
    order_delivered_customer_date TIMESTAMP NULL,
    order_estimated_delivery_date TIMESTAMP NOT NULL,
    is_delivered BOOLEAN NOT NULL,
    has_delivery_timestamp BOOLEAN NOT NULL,
    has_quality_flag BOOLEAN NOT NULL DEFAULT FALSE,
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 5. staging.stg_order_items (Child of stg_orders, stg_products, stg_sellers)
-- Grain: 1 row per individual item in an order (order_id, order_item_id).
CREATE TABLE IF NOT EXISTS staging.stg_order_items (
    order_id VARCHAR(32) NOT NULL REFERENCES staging.stg_orders(order_id),
    order_item_id INTEGER NOT NULL,
    product_id VARCHAR(32) NOT NULL REFERENCES staging.stg_products(product_id),
    seller_id VARCHAR(32) NOT NULL REFERENCES staging.stg_sellers(seller_id),
    shipping_limit_date TIMESTAMP NOT NULL,
    price NUMERIC(10, 2) NOT NULL CHECK (price > 0),
    freight_value NUMERIC(10, 2) NOT NULL CHECK (freight_value >= 0),
    total_item_value NUMERIC(10, 2) NOT NULL CHECK (total_item_value > 0),
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (order_id, order_item_id)
);

-- 6. staging.stg_payments (Child of stg_orders)
-- Grain: 1 row per payment installment/method for an order (order_id, payment_sequential).
CREATE TABLE IF NOT EXISTS staging.stg_payments (
    order_id VARCHAR(32) NOT NULL REFERENCES staging.stg_orders(order_id),
    payment_sequential INTEGER NOT NULL,
    payment_type VARCHAR(30) NOT NULL,
    payment_installments INTEGER NOT NULL CHECK (payment_installments >= 0),
    payment_value NUMERIC(10, 2) NOT NULL CHECK (payment_value >= 0),
    has_quality_flag BOOLEAN NOT NULL DEFAULT FALSE,
    loaded_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (order_id, payment_sequential)
);

-- 7. staging.data_quality_issues
-- Grain: 1 row per (source_table, record_key, issue_type).
-- Tracks all non-fatal warnings and any rejected records transparently.
CREATE TABLE IF NOT EXISTS staging.data_quality_issues (
    issue_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_table VARCHAR(64) NOT NULL,
    record_key VARCHAR(100) NOT NULL,
    issue_type VARCHAR(64) NOT NULL,
    severity VARCHAR(16) NOT NULL CHECK (severity IN ('WARNING', 'REJECTED')),
    issue_detail TEXT NOT NULL,
    detected_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (source_table, record_key, issue_type)
);

