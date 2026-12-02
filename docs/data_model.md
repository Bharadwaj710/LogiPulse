# LogiPulse — Dimensional Data Model

## 1. Star-Schema Entity-Relationship Diagram

```mermaid
erDiagram
    dim_customer ||--o{ fact_order_items : "customer_key"
    dim_product ||--o{ fact_order_items : "product_key"
    dim_seller ||--o{ fact_order_items : "seller_key"
    dim_date ||--o{ fact_order_items : "order_purchase_date_key"
    dim_date ||--o{ fact_order_items : "order_approved_date_key"
    dim_date ||--o{ fact_order_items : "delivered_carrier_date_key"
    dim_date ||--o{ fact_order_items : "delivered_customer_date_key"
    dim_date ||--o{ fact_order_items : "estimated_delivery_date_key"

    dim_customer {
        BIGINT customer_key PK
        VARCHAR customer_id UK
        VARCHAR customer_unique_id
        VARCHAR customer_zip_code_prefix
        VARCHAR customer_city
        VARCHAR customer_state
        TIMESTAMP loaded_at
    }
    dim_product {
        BIGINT product_key PK
        VARCHAR product_id UK
        VARCHAR product_category_name_pt
        VARCHAR product_category_name_en
        INTEGER product_name_length
        INTEGER product_description_length
        INTEGER product_photos_qty
        NUMERIC product_weight_g
        NUMERIC product_length_cm
        NUMERIC product_height_cm
        NUMERIC product_width_cm
        TIMESTAMP loaded_at
    }
    dim_seller {
        BIGINT seller_key PK
        VARCHAR seller_id UK
        VARCHAR seller_zip_code_prefix
        VARCHAR seller_city
        VARCHAR seller_state
        TIMESTAMP loaded_at
    }
    dim_date {
        INTEGER date_key PK
        DATE calendar_date UK
        INTEGER year
        INTEGER quarter
        INTEGER month
        VARCHAR month_name
        INTEGER day_of_month
        INTEGER day_of_week
        VARCHAR day_name
        BOOLEAN is_weekend
    }
    fact_order_items {
        BIGINT order_item_fact_key PK
        VARCHAR order_id
        INTEGER order_item_id
        BIGINT customer_key FK
        BIGINT product_key FK
        BIGINT seller_key FK
        INTEGER order_purchase_date_key FK
        INTEGER order_approved_date_key FK
        INTEGER delivered_carrier_date_key FK
        INTEGER delivered_customer_date_key FK
        INTEGER estimated_delivery_date_key FK
        VARCHAR order_status
        BOOLEAN is_delivered
        NUMERIC price
        NUMERIC freight_value
        NUMERIC total_item_value
        NUMERIC delivery_duration_days
        NUMERIC delivery_delay_days
        TIMESTAMP loaded_at
    }
```

---

## 2. Modeling Decisions & Grain Rules
- **Fact-Table Grain:** `warehouse.fact_order_items` has **1 row per `(order_id, order_item_id)`** (`112,650` rows across `98,666` distinct orders; `775` itemless orders in `stg_orders` are absent). Enforced by `UNIQUE (order_id, order_item_id)`.
- **`customer_id` vs. `customer_unique_id`:** `dim_customer` has 1 row per order-specific `customer_id` (`99,441` rows) and preserves non-unique `customer_unique_id` (`96,096` distinct buyers) for repeat-purchase analytics.
- **Role-Playing `dim_date` & Special Members:** `dim_date` contains `1,827` calendar days (`2016-01-01`–`2020-12-31`) plus `-1` (`Unknown` — missing expected source timestamp) and `-2` (`Not Applicable` — lifecycle date does not apply). All 5 date FKs on `fact_order_items` are `NOT NULL`.
- **Payment Grain Isolation:** `staging.stg_payments` (`103,886` rows at `(order_id, payment_sequential)` grain) is intentionally excluded from `fact_order_items` to prevent Cartesian row multiplication.
- **Order-Level vs. Item-Level Measures:** `price`, `freight_value`, and `total_item_value` are item-level additive. `delivery_duration_days` and `delivery_delay_days` are order-level measures carried onto item rows; SLA queries must deduplicate by `order_id`.
- **SCD Type 1:** Appropriate for Olist's static marketplace snapshot without historical attribute change logs.

