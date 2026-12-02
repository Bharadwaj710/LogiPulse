-- ============================================================================
-- LOGIPULSE ANALYTICAL SQL — MODULE 4: PRODUCT CATEGORY PERFORMANCE
-- Grain: 1 row per product_category_name_en.
-- Status Filter: Excludes 'canceled' and 'unavailable' orders (Active-order GMV).
-- Preserves fallback categories ('Gaming PCs', 'Kitchen appliances and food processors', 'Uncategorized').
-- ============================================================================

WITH category_metrics AS (
    SELECT
        p.product_category_name_en,
        COUNT(DISTINCT f.order_id) AS order_count,
        COUNT(*) AS item_count,
        ROUND(SUM(f.price)::NUMERIC, 2) AS item_revenue,
        ROUND(SUM(f.freight_value)::NUMERIC, 2) AS freight_revenue,
        ROUND(SUM(f.total_item_value)::NUMERIC, 2) AS active_order_gmv,
        ROUND(AVG(f.price)::NUMERIC, 2) AS avg_item_price,
        ROUND(
            (SUM(f.freight_value)::NUMERIC / NULLIF(SUM(f.total_item_value)::NUMERIC, 0)) * 100.0,
            2
        ) AS freight_share_pct
    FROM warehouse.fact_order_items f
    INNER JOIN warehouse.dim_product p
        ON f.product_key = p.product_key
    WHERE f.order_status NOT IN ('canceled', 'unavailable')
    GROUP BY p.product_category_name_en
    HAVING COUNT(DISTINCT f.order_id) >= 1
)
SELECT
    product_category_name_en,
    order_count,
    item_count,
    item_revenue,
    freight_revenue,
    active_order_gmv,
    avg_item_price,
    freight_share_pct,
    ROUND(
        (active_order_gmv / NULLIF(SUM(active_order_gmv) OVER (), 0)) * 100.0,
        2
    ) AS gmv_share_pct,
    SUM(active_order_gmv) OVER (
        ORDER BY active_order_gmv DESC, product_category_name_en ASC
        ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
    ) AS cumulative_gmv,
    ROW_NUMBER() OVER (ORDER BY active_order_gmv DESC, product_category_name_en ASC) AS gmv_row_num,
    RANK() OVER (ORDER BY item_count DESC) AS volume_rank
FROM category_metrics
ORDER BY gmv_row_num;

