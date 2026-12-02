-- ============================================================================
-- LOGIPULSE ANALYTICAL SQL — MODULE 1: MONTHLY REVENUE AND ORDER TRENDS
-- Grain: 1 row per calendar month across continuous 25-month series (2016-09..2018-09).
-- Status Filter: Excludes 'canceled' and 'unavailable' orders (Active-order GMV).
-- ============================================================================

WITH calendar_months AS (
    SELECT
        TO_CHAR(m, 'YYYY-MM') AS year_month,
        EXTRACT(YEAR FROM m)::INTEGER AS year,
        EXTRACT(MONTH FROM m)::INTEGER AS month,
        TRIM(TO_CHAR(m, 'Month')) AS month_name,
        CASE
            WHEN m = '2016-09-01'::DATE THEN 'Partial First Month'
            WHEN m = '2018-09-01'::DATE THEN 'Partial Last Month'
            ELSE 'Full Month'
        END AS month_coverage_status
    FROM generate_series('2016-09-01'::DATE, '2018-09-01'::DATE, '1 month'::INTERVAL) AS m
),
monthly_agg AS (
    SELECT
        d.year,
        d.month,
        COUNT(DISTINCT f.order_id) AS order_count,
        COUNT(*) AS item_count,
        ROUND(SUM(f.price)::NUMERIC, 2) AS item_revenue,
        ROUND(SUM(f.freight_value)::NUMERIC, 2) AS freight_revenue,
        ROUND(SUM(f.total_item_value)::NUMERIC, 2) AS active_order_gmv
    FROM warehouse.fact_order_items f
    INNER JOIN warehouse.dim_date d
        ON f.order_purchase_date_key = d.date_key
    WHERE d.date_key > 0
      AND f.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY d.year, d.month
),
continuous_series AS (
    SELECT
        cm.year_month,
        cm.year,
        cm.month,
        cm.month_name,
        CASE
            WHEN COALESCE(ma.order_count, 0) = 0 THEN 'Zero Active-Order Month'
            ELSE cm.month_coverage_status
        END AS month_coverage_status,
        (COALESCE(ma.order_count, 0) = 0) AS is_zero_active_order_month,
        COALESCE(ma.order_count, 0) AS order_count,
        COALESCE(ma.item_count, 0) AS item_count,
        COALESCE(ma.item_revenue, 0.00::NUMERIC(12, 2)) AS item_revenue,
        COALESCE(ma.freight_revenue, 0.00::NUMERIC(12, 2)) AS freight_revenue,
        COALESCE(ma.active_order_gmv, 0.00::NUMERIC(12, 2)) AS active_order_gmv,
        COALESCE(
            ROUND((ma.active_order_gmv / NULLIF(ma.order_count, 0))::NUMERIC, 2),
            0.00::NUMERIC(12, 2)
        ) AS avg_order_value
    FROM calendar_months cm
    LEFT JOIN monthly_agg ma
        ON cm.year = ma.year
       AND cm.month = ma.month
)
SELECT
    year_month,
    year,
    month,
    month_name,
    month_coverage_status,
    is_zero_active_order_month,
    order_count,
    item_count,
    item_revenue,
    freight_revenue,
    active_order_gmv,
    avg_order_value,
    LAG(active_order_gmv) OVER (ORDER BY year, month) AS prev_month_gmv,
    ROUND(
        (
            (active_order_gmv - LAG(active_order_gmv) OVER (ORDER BY year, month))
            / NULLIF(LAG(active_order_gmv) OVER (ORDER BY year, month), 0)
        ) * 100.0,
        2
    ) AS mom_growth_pct,
    SUM(active_order_gmv) OVER (
        ORDER BY year, month
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_gmv,
    RANK() OVER (ORDER BY active_order_gmv DESC) AS revenue_rank
FROM continuous_series
ORDER BY year, month;

