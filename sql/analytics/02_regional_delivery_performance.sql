-- ============================================================================
-- LOGIPULSE ANALYTICAL SQL — MODULE 2: REGIONAL DELIVERY PERFORMANCE
-- Grain: 1 row per customer_state (27 states), aggregated from distinct order_id grain.
-- Status Filter: Delivered orders with valid delivery timestamps (is_delivered = TRUE,
--                delivered_customer_date_key > 0, delivery_duration_days IS NOT NULL).
-- ============================================================================

WITH order_level_delivery AS (
    SELECT DISTINCT
        f.order_id,
        c.customer_state,
        f.delivery_duration_days,
        f.delivery_delay_days
    FROM warehouse.fact_order_items f
    INNER JOIN warehouse.dim_customer c
        ON f.customer_key = c.customer_key
    WHERE f.is_delivered = TRUE
      AND f.delivered_customer_date_key > 0
      AND f.delivery_duration_days IS NOT NULL
),
state_metrics AS (
    SELECT
        customer_state,
        COUNT(*) AS delivered_orders,
        ROUND(AVG(delivery_duration_days)::NUMERIC, 2) AS avg_delivery_days,
        ROUND(AVG(delivery_delay_days)::NUMERIC, 2) AS avg_delay_days,
        SUM(CASE WHEN delivery_delay_days > 0 THEN 1 ELSE 0 END) AS late_orders,
        SUM(CASE WHEN delivery_delay_days <= 0 THEN 1 ELSE 0 END) AS on_time_orders,
        ROUND(
            (
                SUM(CASE WHEN delivery_delay_days > 0 THEN 1 ELSE 0 END)::NUMERIC
                / NULLIF(COUNT(*), 0)
            ) * 100.0,
            2
        ) AS late_delivery_pct
    FROM order_level_delivery
    GROUP BY customer_state
    HAVING COUNT(*) >= 1
)
SELECT
    customer_state,
    delivered_orders,
    avg_delivery_days,
    avg_delay_days,
    late_orders,
    on_time_orders,
    late_delivery_pct,
    CASE
        WHEN late_delivery_pct > 15.00 THEN 'High Risk (>15% Late)'
        WHEN late_delivery_pct >= 8.00 THEN 'Moderate (8-15% Late)'
        ELSE 'Healthy (<8% Late)'
    END AS sla_tier,
    RANK() OVER (ORDER BY avg_delivery_days DESC) AS slowest_rank,
    ROW_NUMBER() OVER (ORDER BY late_delivery_pct DESC, delivered_orders DESC) AS late_rate_row_num
FROM state_metrics
ORDER BY avg_delivery_days DESC;

