-- ============================================================================
-- LOGIPULSE DATA PLATFORM — FACT ORDER ITEMS LOADER
-- Phase 3: Resolves surrogate keys, assigns 5 role-playing date keys
-- (using -1 Unknown and -2 Not Applicable), and computes item & delivery metrics.
-- ============================================================================

INSERT INTO warehouse.fact_order_items (
    order_id,
    order_item_id,
    customer_key,
    product_key,
    seller_key,
    order_purchase_date_key,
    order_approved_date_key,
    delivered_carrier_date_key,
    delivered_customer_date_key,
    estimated_delivery_date_key,
    order_status,
    is_delivered,
    price,
    freight_value,
    total_item_value,
    delivery_duration_days,
    delivery_delay_days
)
SELECT
    oi.order_id,
    oi.order_item_id,
    dc.customer_key,
    dp.product_key,
    ds.seller_key,
    TO_CHAR(o.order_purchase_timestamp, 'YYYYMMDD')::INTEGER AS order_purchase_date_key,
    CASE
        WHEN o.order_approved_at IS NOT NULL
            THEN TO_CHAR(o.order_approved_at, 'YYYYMMDD')::INTEGER
        WHEN o.order_status IN ('canceled', 'unavailable', 'created')
            THEN -2
        ELSE -1
    END AS order_approved_date_key,
    CASE
        WHEN o.order_delivered_carrier_date IS NOT NULL
            THEN TO_CHAR(o.order_delivered_carrier_date, 'YYYYMMDD')::INTEGER
        WHEN o.order_status IN ('canceled', 'unavailable', 'invoiced', 'processing', 'created', 'approved')
            THEN -2
        ELSE -1
    END AS delivered_carrier_date_key,
    CASE
        WHEN o.order_delivered_customer_date IS NOT NULL
            THEN TO_CHAR(o.order_delivered_customer_date, 'YYYYMMDD')::INTEGER
        WHEN NOT o.is_delivered
            THEN -2
        ELSE -1
    END AS delivered_customer_date_key,
    TO_CHAR(o.order_estimated_delivery_date, 'YYYYMMDD')::INTEGER AS estimated_delivery_date_key,
    o.order_status,
    o.is_delivered,
    oi.price,
    oi.freight_value,
    oi.total_item_value,
    CASE
        WHEN o.is_delivered AND o.has_delivery_timestamp
            THEN ROUND(EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_purchase_timestamp)) / 86400.0, 2)
        ELSE NULL
    END AS delivery_duration_days,
    CASE
        WHEN o.is_delivered AND o.has_delivery_timestamp
            THEN ROUND(EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_estimated_delivery_date)) / 86400.0, 2)
        ELSE NULL
    END AS delivery_delay_days
FROM staging.stg_order_items oi
INNER JOIN staging.stg_orders o
    ON oi.order_id = o.order_id
INNER JOIN warehouse.dim_customer dc
    ON o.customer_id = dc.customer_id
INNER JOIN warehouse.dim_product dp
    ON oi.product_id = dp.product_id
INNER JOIN warehouse.dim_seller ds
    ON oi.seller_id = ds.seller_id
ORDER BY oi.order_id, oi.order_item_id;

