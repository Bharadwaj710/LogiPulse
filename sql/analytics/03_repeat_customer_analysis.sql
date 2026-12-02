-- ============================================================================
-- LOGIPULSE ANALYTICAL SQL — MODULE 3: REPEAT CUSTOMER ANALYSIS
-- Grain: 1 row per buyer_segment across recurring-buyer identity (customer_unique_id).
-- Status Filter: Excludes 'canceled' and 'unavailable' orders (active-order history).
-- ============================================================================

WITH customer_orders AS (
    SELECT
        c.customer_unique_id,
        f.order_id,
        ROUND(SUM(f.total_item_value)::NUMERIC, 2) AS order_active_gmv,
        MIN(d.calendar_date) AS purchase_date
    FROM warehouse.fact_order_items f
    INNER JOIN warehouse.dim_customer c
        ON f.customer_key = c.customer_key
    INNER JOIN warehouse.dim_date d
        ON f.order_purchase_date_key = d.date_key
    WHERE d.date_key > 0
      AND f.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY c.customer_unique_id, f.order_id
),
buyer_summary AS (
    SELECT
        customer_unique_id,
        COUNT(*) AS total_orders,
        ROUND(SUM(order_active_gmv)::NUMERIC, 2) AS lifetime_active_gmv,
        MIN(purchase_date) AS first_order_date,
        MAX(purchase_date) AS last_order_date,
        CASE
            WHEN COUNT(*) = 1 THEN 'One-Time Buyer'
            WHEN COUNT(*) = 2 THEN 'Repeat (2 Orders)'
            ELSE 'Loyal (3+ Orders)'
        END AS buyer_segment
    FROM customer_orders
    GROUP BY customer_unique_id
),
segment_summary AS (
    SELECT
        buyer_segment,
        COUNT(*) AS unique_buyers,
        SUM(total_orders)::INTEGER AS total_orders,
        ROUND(SUM(lifetime_active_gmv)::NUMERIC, 2) AS segment_active_gmv,
        ROUND(AVG(total_orders)::NUMERIC, 2) AS avg_orders_per_buyer,
        ROUND(AVG(lifetime_active_gmv)::NUMERIC, 2) AS avg_lifetime_active_gmv
    FROM buyer_summary
    GROUP BY buyer_segment
    HAVING COUNT(*) >= 1
)
SELECT
    buyer_segment,
    unique_buyers,
    total_orders,
    segment_active_gmv,
    avg_orders_per_buyer,
    avg_lifetime_active_gmv,
    ROUND(
        (unique_buyers::NUMERIC / NULLIF(SUM(unique_buyers) OVER (), 0)) * 100.0,
        2
    ) AS pct_of_buyers,
    ROUND(
        (segment_active_gmv / NULLIF(SUM(segment_active_gmv) OVER (), 0)) * 100.0,
        2
    ) AS pct_of_gmv,
    RANK() OVER (ORDER BY segment_active_gmv DESC) AS gmv_rank
FROM segment_summary
ORDER BY gmv_rank;

