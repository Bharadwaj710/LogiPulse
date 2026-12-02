# LogiPulse — Phase 4: Analytical SQL Documentation

## 1. Standardized GMV & Order-Count Definitions
All four analytical modules query the `warehouse` star schema (`fact_order_items`, `dim_customer`, `dim_product`, `dim_date`) using standardized definitions:

- **Total GMV:** `SUM(total_item_value)` across all `112,650` `fact_order_items` (`98,666` distinct orders) = **15,848,243.14**.
- **Active-order GMV:** Excludes `canceled` and `unavailable` orders (`112,101` items across `98,199` distinct orders) = **15,740,216.93** *(non-cancelled marketplace demand, not accounting-recognized revenue)*.
- **Delivered GMV:** Includes `is_delivered = TRUE` orders (`96,478` distinct orders) = **15,424,463.65**.
- **Itemless Orders:** `775` orders in `staging.stg_orders` have no rows in `staging.stg_order_items` and are absent from fact-based order counts (`99,441 - 775 = 98,666`).

---

## 2. Module 1 — Monthly Revenue and Order Trends
- **SQL File:** [01_monthly_revenue_trends.sql](file:///d:/LogiPulse/sql/analytics/01_monthly_revenue_trends.sql)
- **Business Question:** How do active order volume, active-order GMV, MoM growth, and cumulative GMV evolve across the continuous 25-month calendar series (`2016-09`–`2018-09`)?
- **Logic:** Generates a continuous 25-month spine via `generate_series()`, `LEFT JOIN`s active-order aggregates (`order_status NOT IN ('canceled', 'unavailable')`), flags partial boundary months and zero active-order months, and computes `LAG()`, `NULLIF`-safe MoM growth, cumulative `SUM() OVER (ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW)`, and `RANK()`.
- **Observed Results & Interpretation:**
  - `2016-09` (**Partial First Month**): `2` active orders, `279.69` GMV.
  - `2016-11` (**Zero Active-Order Month**, `is_zero_active_order_month = TRUE`): `0` active orders, `0.00` GMV (`-100.00%` MoM from October's `51,354.52`).
  - `2016-12`: `1` active order, `19.62` GMV; `prev_month_gmv = 0.00`, `mom_growth_pct = NULL` (avoiding spurious comparison to October).
  - **Peak Month (`2017-11`, Black Friday):** Rank `#1` with `7,421` active orders and `1,173,387.01` active-order GMV (`+53.41%` MoM over October 2017).
  - `2018-09` (**Partial Last Month**, `2018-09-01`–`2018-09-03`): `1` active order, `166.46` GMV; final `cumulative_gmv = 15,740,216.93`.

---

## 3. Module 2 — Regional Delivery Performance
- **SQL File:** [02_regional_delivery_performance.sql](file:///d:/LogiPulse/sql/analytics/02_regional_delivery_performance.sql)
- **Business Question:** Which Brazilian states experience the longest delivery times and highest late-delivery rates?
- **Logic:** Filters to `is_delivered = TRUE AND delivered_customer_date_key > 0 AND delivery_duration_days IS NOT NULL` (excluding `-1` Unknown and `-2` Not Applicable), deduplicates to **distinct `order_id` grain** (`96,470` orders) before aggregating by `customer_state`, and applies `CASE` SLA tiers, `RANK()`, and `ROW_NUMBER()`.
- **Observed Results & Interpretation:**
  - **27 states** totaling **96,470** delivered orders (`7,820` late; `88,650` on-time/early).
  - **Slowest Average Delivery:** `RR` (`29.39` days, `41` orders, `12.20%` late), `AP` (`27.19` days), `AM` (`26.43` days).
  - **Highest Late-Delivery Rate:** `AL` (`23.93%` late across `397` orders, `24.54` avg days, `High Risk (>15% Late)`).
  - **Fastest & Highest Volume:** `SP` (`8.76` avg days, `40,494` delivered orders, `5.89%` late, `Healthy (<8% Late)`).

---

## 4. Module 3 — Repeat Customer Analysis
- **SQL File:** [03_repeat_customer_analysis.sql](file:///d:/LogiPulse/sql/analytics/03_repeat_customer_analysis.sql)
- **Business Question:** What share of unique buyers (`customer_unique_id`) place repeat active orders, and how does their lifetime active-order GMV compare to one-time buyers?
- **Logic:** Aggregates active orders (`order_status NOT IN ('canceled', 'unavailable')`) to `(customer_unique_id, order_id)`, classifies buyers via `CASE` (`One-Time Buyer`, `Repeat (2 Orders)`, `Loyal (3+ Orders)`), and computes cohort shares via `SUM() OVER ()` and `RANK()`.
- **Observed Results & Interpretation:**

| Buyer Segment | Unique Buyers | Active Orders | Segment Active GMV | Avg Orders / Buyer | Avg Lifetime GMV | % of Buyers | % of GMV |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| One-Time Buyer | 92,096 | 92,096 | 14,849,234.56 | 1.00 | 161.24 | 96.96% | 94.34% |
| Repeat (2 Orders) | 2,651 | 5,302 | 772,292.69 | 2.00 | 291.32 | 2.79% | 4.91% |
| Loyal (3+ Orders) | 236 | 801 | 118,689.68 | 3.39 | 502.92 | 0.25% | 0.75% |
| **Total** | **94,983** | **98,199** | **15,740,216.93** | — | — | **100.00%** | **100.00%** |

---

## 5. Module 4 — Product Category Performance
- **SQL File:** [04_product_category_performance.sql](file:///d:/LogiPulse/sql/analytics/04_product_category_performance.sql)
- **Business Question:** Which product categories generate the highest active-order GMV, item volume, and share of total GMV?
- **Logic:** Aggregates active `fact_order_items` (`112,101` items) by `product_category_name_en` (`HAVING COUNT(DISTINCT order_id) >= 1`), preserving all fallback categories, and computes freight share, GMV share, cumulative GMV, `ROW_NUMBER()`, and `RANK()`.
- **Observed Results & Interpretation:**
  - **74 categories** reconciling to **112,101** active items and **15,740,216.93** active-order GMV.
  - **Top 5 by GMV:** `health_beauty` (`1,437,847.40`, `9.13%`), `watches_gifts` (`1,298,292.47`, `8.25%`), `bed_bath_table` (`1,240,386.13`, `7.88%`, #1 by item volume `11,097`), `sports_leisure` (`1,148,911.35`, `7.30%`), `computers_accessories` (`1,050,941.58`, `6.68%`).
  - **Fallback Categories Preserved:** `Uncategorized` (`1,589` items, `206,611.80` GMV), `Kitchen appliances and food processors` (`14` items, `4,228.05` GMV), `Gaming PCs` (`8` items, `1,430.10` GMV).

