# LogiPulse — Data Dictionary

## 1. Key Semantic Definitions
- **Fact Grain:** 1 row per `(order_id, order_item_id)` in `warehouse.fact_order_items` (`112,650` rows).
- **`customer_id` vs. `customer_unique_id`:** `customer_id` is an order-specific customer token (unique in `dim_customer`, `99,441` rows); `customer_unique_id` identifies the recurring buyer entity (`96,096` distinct).
- **GMV Definitions:**
  - **Total GMV:** All `fact_order_items` (`15,848,243.14` across `98,666` orders).
  - **Active-order GMV:** Excludes `canceled` and `unavailable` orders (`15,740,216.93` across `98,199` orders).
  - **Delivered GMV:** `is_delivered = TRUE` orders (`15,424,463.65` across `96,478` orders).
- **Itemless Orders:** `775` orders in `raw.orders`/`staging.stg_orders` have zero items in `order_items` and are absent from `fact_order_items`.
- **Delivery Metrics & Special Date Keys:** `delivery_duration_days = delivered - purchase` and `delivery_delay_days = delivered - estimated` are computed only when `is_delivered AND has_delivery_timestamp` (`110,189` items / `96,470` orders); `2,461` items are `NULL`. Date FKs use `-1` (`Unknown`) for missing expected timestamps and `-2` (`Not Applicable`) when a lifecycle stage does not apply.

---

## 2. Raw Schema (`raw.*`)
Source-fidelity tables populated 1:1 via `COPY` from the 7 Olist CSVs:
- `raw.customers` (`99,441` rows): `customer_id` (PK), `customer_unique_id`, `customer_zip_code_prefix` (`INTEGER`), `customer_city`, `customer_state`.
- `raw.orders` (`99,441` rows): `order_id` (PK), `customer_id`, `order_status`, `order_purchase_timestamp`, `order_approved_at` (NULL), `order_delivered_carrier_date` (NULL), `order_delivered_customer_date` (NULL), `order_estimated_delivery_date`.
- `raw.order_items` (`112,650` rows): `order_id`, `order_item_id` (PK composite), `product_id`, `seller_id`, `shipping_limit_date`, `price` (`NUMERIC(10,2)`), `freight_value` (`NUMERIC(10,2)`).
- `raw.products` (`32,951` rows): `product_id` (PK), `product_category_name` (NULL), `product_name_lenght` (NULL), `product_description_lenght` (NULL), `product_photos_qty` (NULL), `product_weight_g` (NULL), `product_length_cm` (NULL), `product_height_cm` (NULL), `product_width_cm` (NULL).
- `raw.payments` (`103,886` rows): `order_id`, `payment_sequential` (PK composite), `payment_type`, `payment_installments`, `payment_value` (`NUMERIC(10,2)`).
- `raw.sellers` (`3,095` rows): `seller_id` (PK), `seller_zip_code_prefix` (`INTEGER`), `seller_city`, `seller_state`.
- `raw.product_category_translation` (`71` rows): `product_category_name` (PK), `product_category_name_english`.

---

## 3. Staging Schema (`staging.*`)
- `staging.stg_customers` (`99,441`): `customer_id` (PK), `customer_unique_id`, `customer_zip_code_prefix` (`VARCHAR(10)`, `LPAD` 5-char), `customer_city` (`LOWER(TRIM)`), `customer_state` (`VARCHAR(2) UPPER`), `loaded_at`.
- `staging.stg_sellers` (`3,095`): `seller_id` (PK), `seller_zip_code_prefix` (`VARCHAR(10)`, `LPAD` 5-char), `seller_city`, `seller_state` (`VARCHAR(2)`), `loaded_at`.
- `staging.stg_products` (`32,951`): `product_id` (PK), `product_category_name_pt` (NULL), `product_category_name_en` (`NOT NULL`, fallbacks: `'Uncategorized'`, `'Gaming PCs'`, `'Kitchen appliances and food processors'`), `product_name_length` (`INTEGER` NULL), `product_description_length` (`INTEGER` NULL), `product_photos_qty` (`INTEGER` NULL), `product_weight_g`/`length`/`height`/`width` (`NUMERIC(10,2)` NULL), `has_quality_flag` (`BOOLEAN`), `loaded_at`.
- `staging.stg_orders` (`99,441`): `order_id` (PK), `customer_id` (FK), `order_status`, 5 naive `TIMESTAMP` columns, `is_delivered` (`order_status = 'delivered'`), `has_delivery_timestamp` (`order_delivered_customer_date IS NOT NULL`), `has_quality_flag`, `loaded_at`.
- `staging.stg_order_items` (`112,650`): `order_id` (FK), `order_item_id`, `product_id` (FK), `seller_id` (FK), `shipping_limit_date`, `price > 0`, `freight_value >= 0`, `total_item_value` (`price + freight_value`), `loaded_at` (`PK: (order_id, order_item_id)`).
- `staging.stg_payments` (`103,886`): `order_id` (FK), `payment_sequential`, `payment_type`, `payment_installments >= 0`, `payment_value >= 0`, `has_quality_flag`, `loaded_at` (`PK: (order_id, payment_sequential)`).
- `staging.data_quality_issues` (`3,869` `WARNING` rows): `issue_id` (PK), `source_table`, `record_key` (composite keys joined with `:`), `issue_type`, `severity` (`WARNING`/`REJECTED`), `issue_detail`, `detected_at`.

---

## 4. Warehouse Schema (`warehouse.*`)
- `warehouse.dim_customer` (`99,441`): `customer_key` (`BIGINT` PK), `customer_id` (UK), `customer_unique_id` (indexed), `customer_zip_code_prefix`, `customer_city`, `customer_state`, `loaded_at`.
- `warehouse.dim_product` (`32,951`): `product_key` (`BIGINT` PK), `product_id` (UK), `product_category_name_pt`, `product_category_name_en` (indexed), `product_name_length`, `product_description_length`, `product_photos_qty`, `product_weight_g`, `product_length_cm`, `product_height_cm`, `product_width_cm`, `loaded_at`.
- `warehouse.dim_seller` (`3,095`): `seller_key` (`BIGINT` PK), `seller_id` (UK), `seller_zip_code_prefix`, `seller_city`, `seller_state` (indexed), `loaded_at`.
- `warehouse.dim_date` (`1,829`): `date_key` (`INTEGER` PK: `YYYYMMDD`, `-1`, `-2`), `calendar_date` (`DATE` UK NULL), `year`, `quarter`, `month`, `month_name`, `day_of_month`, `day_of_week`, `day_name`, `is_weekend`.
- `warehouse.fact_order_items` (`112,650`): `order_item_fact_key` (`BIGINT` PK), `(order_id, order_item_id)` (UK), `customer_key` (FK), `product_key` (FK), `seller_key` (FK), 5 role-playing `dim_date` FKs (`order_purchase_date_key`, `order_approved_date_key`, `delivered_carrier_date_key`, `delivered_customer_date_key`, `estimated_delivery_date_key`), `order_status`, `is_delivered`, `price`, `freight_value`, `total_item_value`, `delivery_duration_days` (NULL), `delivery_delay_days` (NULL), `loaded_at`.

---

## 5. Analytical Outputs (`data/parquet/analytics/*.parquet`)
- `monthly_revenue_trends.parquet` (`25` rows): `year_month`, `year`, `month`, `month_name`, `month_coverage_status`, `is_zero_active_order_month`, `order_count`, `item_count`, `item_revenue`, `freight_revenue`, `active_order_gmv`, `avg_order_value`, `prev_month_gmv`, `mom_growth_pct`, `cumulative_gmv`, `revenue_rank`.
- `regional_delivery_performance.parquet` (`27` rows): `customer_state`, `delivered_orders`, `avg_delivery_days`, `avg_delay_days`, `late_orders`, `on_time_orders`, `late_delivery_pct`, `sla_tier`, `slowest_rank`, `late_rate_row_num`.
- `repeat_customer_analysis.parquet` (`3` rows): `buyer_segment`, `unique_buyers`, `total_orders`, `segment_active_gmv`, `avg_orders_per_buyer`, `avg_lifetime_active_gmv`, `pct_of_buyers`, `pct_of_gmv`, `gmv_rank`.
- `product_category_performance.parquet` (`74` rows): `product_category_name_en`, `order_count`, `item_count`, `item_revenue`, `freight_revenue`, `active_order_gmv`, `avg_item_price`, `freight_share_pct`, `gmv_share_pct`, `cumulative_gmv`, `gmv_row_num`, `volume_rank`.

