-- ============================================================================
-- LOGIPULSE DATA PLATFORM — DATABASE DDL SPECIFICATION
-- Schema: raw
-- Phase 1: Raw Layer Schema Creation
-- ============================================================================

CREATE SCHEMA IF NOT EXISTS raw;

-- 1. raw.customers
-- Grain: 1 row per order-specific customer token (customer_id).
-- customer_unique_id represents the recurring buyer entity.
CREATE TABLE IF NOT EXISTS raw.customers (
    customer_id VARCHAR(32) PRIMARY KEY,
    customer_unique_id VARCHAR(32) NOT NULL,
    customer_zip_code_prefix INTEGER NOT NULL,
    customer_city VARCHAR(100) NOT NULL,
    customer_state VARCHAR(10) NOT NULL
);

-- 2. raw.orders
-- Grain: 1 row per order.
-- Legitimate nulls exist for unapproved, undelivered, or in-transit orders.
CREATE TABLE IF NOT EXISTS raw.orders (
    order_id VARCHAR(32) PRIMARY KEY,
    customer_id VARCHAR(32) NOT NULL,
    order_status VARCHAR(20) NOT NULL,
    order_purchase_timestamp TIMESTAMP NOT NULL,
    order_approved_at TIMESTAMP NULL,
    order_delivered_carrier_date TIMESTAMP NULL,
    order_delivered_customer_date TIMESTAMP NULL,
    order_estimated_delivery_date TIMESTAMP NOT NULL
);

-- 3. raw.order_items
-- Grain: 1 row per individual item in an order.
-- Primary Key: composite (order_id, order_item_id).
-- Analytical Safeguard: delivery duration/delay are order-level measures.
-- When analyzed at this grain, distinct-order aggregation must be used to prevent double-counting.
CREATE TABLE IF NOT EXISTS raw.order_items (
    order_id VARCHAR(32) NOT NULL,
    order_item_id INTEGER NOT NULL,
    product_id VARCHAR(32) NOT NULL,
    seller_id VARCHAR(32) NOT NULL,
    shipping_limit_date TIMESTAMP NOT NULL,
    price NUMERIC(10, 2) NOT NULL,
    freight_value NUMERIC(10, 2) NOT NULL,
    PRIMARY KEY (order_id, order_item_id)
);

-- 4. raw.products
-- Grain: 1 row per product.
-- Legitimate nulls exist for unclassified products (category, descriptions, dimensions).
CREATE TABLE IF NOT EXISTS raw.products (
    product_id VARCHAR(32) PRIMARY KEY,
    product_category_name VARCHAR(100) NULL,
    product_name_lenght NUMERIC(10, 2) NULL,
    product_description_lenght NUMERIC(10, 2) NULL,
    product_photos_qty NUMERIC(10, 2) NULL,
    product_weight_g NUMERIC(10, 2) NULL,
    product_length_cm NUMERIC(10, 2) NULL,
    product_height_cm NUMERIC(10, 2) NULL,
    product_width_cm NUMERIC(10, 2) NULL
);

-- 5. raw.payments
-- Grain: 1 row per payment installment/method for an order.
-- Primary Key: composite (order_id, payment_sequential).
-- Payments must stay at payment grain to prevent Cartesian explosion with order items.
CREATE TABLE IF NOT EXISTS raw.payments (
    order_id VARCHAR(32) NOT NULL,
    payment_sequential INTEGER NOT NULL,
    payment_type VARCHAR(30) NOT NULL,
    payment_installments INTEGER NOT NULL,
    payment_value NUMERIC(10, 2) NOT NULL,
    PRIMARY KEY (order_id, payment_sequential)
);

-- 6. raw.sellers
-- Grain: 1 row per registered marketplace merchant.
CREATE TABLE IF NOT EXISTS raw.sellers (
    seller_id VARCHAR(32) PRIMARY KEY,
    seller_zip_code_prefix INTEGER NOT NULL,
    seller_city VARCHAR(100) NOT NULL,
    seller_state VARCHAR(10) NOT NULL
);

-- 7. raw.product_category_translation
-- Grain: 1 row per Portuguese category name translation.
CREATE TABLE IF NOT EXISTS raw.product_category_translation (
    product_category_name VARCHAR(100) PRIMARY KEY,
    product_category_name_english VARCHAR(100) NOT NULL
);

