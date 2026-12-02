# LogiPulse — System Architecture

## 1. End-to-End Pipeline Architecture

```mermaid
flowchart TD
    CSV["7 Olist Source CSVs\n(data/raw/, 451,535 rows)"]
    VAL["Pre-Ingestion Validators\n(ingestion/validators.py)"]
    LOAD["Atomic Bulk COPY Loader\n(ingestion/load.py)"]
    RAW["PostgreSQL: raw Schema\n(7 Source-Fidelity Tables)"]
    CLN["Staging SQL & Quality Audit\n(transformations/clean.py)"]
    STG["PostgreSQL: staging Schema\n(6 stg_* Tables + data_quality_issues)"]
    WHL["Dimensional Warehouse Loader\n(transformations/warehouse.py)"]
    WH["PostgreSQL: warehouse Schema\n(4 Dimensions + fact_order_items)"]
    ANA["4 Analytical SQL Modules\n(sql/analytics/*.sql)"]
    EXP["PyArrow Parquet Exporter\n(transformations/export_parquet.py)"]
    PQ["9 Snappy Parquet Files\n(data/parquet/warehouse & analytics)"]
    TEST["Automated Pytest Suite\n(57 Tests Across Phases 1–7)"]

    CSV --> VAL --> LOAD --> RAW
    RAW --> CLN --> STG
    STG --> WHL --> WH
    WH --> ANA --> EXP --> PQ
    WH --> EXP
    RAW & STG & WH & ANA & PQ -.-> TEST
```

---

## 2. Phase-to-Phase Data Flow & Guarantees

1. **Ingestion (`raw` schema):** `ingestion/validators.py` verifies file presence, headers, and non-null mandatory keys without rejecting legitimately nullable attributes. `ingestion/load.py` executes child-first non-`CASCADE` truncation and PostgreSQL `COPY FROM STDIN` bulk loading inside a single `autocommit=False` transaction, rolling back completely on any row-count mismatch or error.
2. **Cleaning & Auditing (`staging` schema):** `transformations/clean.py` standardizes column names (`product_name_length`, `product_description_length`), pads 5-digit Brazilian ZIP prefixes (`LPAD`), translates product categories with human-readable fallbacks (`Uncategorized`, `Gaming PCs`, `Kitchen appliances and food processors`), separates `is_delivered` from `has_delivery_timestamp`, and records all 3,869 non-fatal anomalies in `staging.data_quality_issues` without silently dropping records.
3. **Dimensional Modeling (`warehouse` schema):** `transformations/warehouse.py` truncates `fact_order_items` before dimensions (`RESTART IDENTITY`, no `CASCADE`), loads dimensions in deterministic `ORDER BY` sequence so surrogate keys are reproducible across refreshes, validates 0 unmatched surrogate keys, and loads `fact_order_items` at `(order_id, order_item_id)` grain.
4. **Analytical SQL:** Four read-only SQL modules (`sql/analytics/`) compute continuous 25-month GMV trends, distinct-order state delivery SLAs, `customer_unique_id` repeat-buyer cohorts, and product category performance.
5. **Parquet Export:** `transformations/export_parquet.py` extracts directly from PostgreSQL via `psycopg2` into explicit PyArrow schemas (`decimal128`, `int32`, `int64`, `date32`, `timestamp[us]`, `bool_`, `string`), writes Snappy-compressed files to a `.staging_<run_id>` directory, validates metadata/read-back parity, and publishes atomically via `.backup_<run_id>` `os.rename()` swap.
6. **Orchestration (`main.py`):** Coordinates all stages via `--stage all` or individual `--stage <name>` flags with fail-fast propagation and persistent logging to `logs/pipeline.log`.

