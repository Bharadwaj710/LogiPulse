# LogiPulse — E-Commerce Data Engineering & Analytics Platform

[![LogiPulse CI](https://github.com/Bharadwaj710/LogiPulse/actions/workflows/ci.yml/badge.svg)](https://github.com/Bharadwaj710/LogiPulse/actions/workflows/ci.yml)

LogiPulse is a reproducible, end-to-end Python, PostgreSQL, and Apache Parquet data engineering platform built on the **Brazilian E-Commerce Public Dataset by Olist** (`451,535` raw rows across 7 relational CSV files).

---

## Business Problem & Motivation
Marketplace operations teams need reliable, non-duplicated metrics on monthly GMV growth, regional delivery SLAs, repeat-buyer retention, and category performance. Raw marketplace exports contain split-grain payments, order-level vs. item-level metrics, untranslated Portuguese categories, leading-zero-stripped ZIP codes, and missing timestamps on cancelled or in-flight orders. LogiPulse solves this through a three-schema PostgreSQL ELT pipeline (`raw` -> `staging` -> `warehouse`) with transparent data-quality auditing, Kimball dimensional modeling, analytical SQL, and Snappy-compressed Parquet exports.

---

## Key Engineering Features
- **Atomic Full-Refresh Ingestion (`raw`):** Pre-ingestion schema/key validation + PostgreSQL `COPY FROM STDIN` bulk loading in a single transaction with automatic rollback on failure.
- **Non-Destructive Cleaning & Quality Auditing (`staging`):** Preserves 100% of structurally valid rows while logging **3,869** data-quality warnings across 16 checks into `staging.data_quality_issues`.
- **Kimball Star Schema (`warehouse`):** Deterministic `ORDER BY` surrogate-key generation, `dim_date` with special members (`-1` Unknown, `-2` Not Applicable), 5 role-playing date foreign keys, and strict `(order_id, order_item_id)` fact grain.
- **Analytical SQL:** Continuous 25-month calendar series (`LAG()`, `SUM() OVER()`, `RANK()`), distinct-order regional SLA deduplication, `customer_unique_id` repeat-buyer cohorts, and category GMV share analysis.
- **Typed PyArrow Parquet Exports:** Direct `psycopg2`-to-PyArrow serialization (`decimal128`, `int32`, `int64`, `date32`, `timestamp[us]`) with Snappy compression and staged batch publication.

---

## Technology Stack
- **Language:** Python 3.13.3
- **Database:** PostgreSQL 16 (`psycopg2-binary`, `SQLAlchemy`)
- **Data & Columnar Storage:** `pandas`, `pyarrow` (Apache Parquet + Snappy)
- **Configuration & Testing:** `python-dotenv`, `pytest`

---

## Architecture Overview

```mermaid
flowchart LR
    CSV["7 Olist CSVs\n(data/raw/)"] --> ING["Python Ingestion\n(COPY + Validators)"]
    ING --> RAW["PostgreSQL\nraw Schema"]
    RAW --> STG["PostgreSQL\nstaging Schema\n(+ data_quality_issues)"]
    STG --> WH["PostgreSQL\nwarehouse Star Schema"]
    WH --> SQL["Analytical SQL\n(4 Modules)"]
    WH --> PQ["PyArrow Parquet\n(9 Snappy Files)"]
    SQL --> PQ
```

Detailed diagrams and column specifications:
- [System Architecture](docs/architecture.md)
- [Dimensional Data Model & ER Diagram](docs/data_model.md)
- [Complete Data Dictionary](docs/data_dictionary.md)
- [Analytical SQL Report](docs/phase_4_analytics.md)
- [Parquet Export Specification](docs/phase_5_parquet.md)

---

## Observed Scale & Verified Results
- **Raw Dataset (`451,535` rows):** `customers` (`99,441`), `orders` (`99,441`), `order_items` (`112,650`), `products` (`32,951`), `payments` (`103,886`), `sellers` (`3,095`), `product_category_translation` (`71`).
- **Warehouse Star Schema:** `dim_customer` (`99,441` rows, `96,096` distinct `customer_unique_id`), `dim_product` (`32,951`), `dim_seller` (`3,095`), `dim_date` (`1,829`), `fact_order_items` (`112,650` items across `98,666` orders; `775` itemless orders absent).
- **GMV Reconciliation:** Total GMV = **15,848,243.14** | Active-order GMV (excl. `canceled`/`unavailable`) = **15,740,216.93** | Delivered GMV = **15,424,463.65**.
- **Analytical Insights:** Peak month `2017-11` (`1,173,387.01` GMV, `+53.41%` MoM); `2016-11` had `0` active orders; `SP` fastest delivery (`8.76` avg days across `40,494` orders) vs. `RR` slowest (`29.39` days) and `AL` highest late rate (`23.93%`); `3.04%` repeat/loyal buyers (`2,887` of `94,983`) generate `5.66%` of active-order GMV; top category `health_beauty` (`1,437,847.40`, `9.13%`).

---

## Setup & Execution

### 1. Environment Setup
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. PostgreSQL & `.env` Configuration
Create a least-privilege database user (`logipulse_user`) and target database (`logipulse_db`):
```powershell
# Update password in scripts/setup_db_user.sql first
psql -U postgres -h localhost -f scripts/setup_db_user.sql
psql -U postgres -h localhost -d logipulse_db -f scripts/setup_db_user_grants.sql
```
Copy `.env.example` to `.env` and set `DB_PASSWORD`:
```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=logipulse_db
DB_USER=logipulse_user
DB_PASSWORD=your_secure_password_here
```

### 3. Download Source Datasets
```powershell
.\.venv\Scripts\python.exe scripts/download_data.py
```

### 4. Run the Pipeline
```powershell
# Preflight check (read-only)
.\.venv\Scripts\python.exe main.py --stage preflight

# Full end-to-end pipeline
.\.venv\Scripts\python.exe main.py --stage all

# Individual stage (ingest | profile | clean | warehouse | analytics | export)
.\.venv\Scripts\python.exe main.py --stage warehouse
```

### 5. Run Automated Tests
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

---

## Continuous Integration (GitHub Actions)
LogiPulse runs automated end-to-end verification via [ci.yml](.github/workflows/ci.yml) on every push to `main`, pull request targeting `main`, and manual workflow dispatch:
- **Runtime & Services:** `ubuntu-latest` with Python `3.13.3` (installing pinned `requirements.txt`) and an isolated `postgres:16` service container verified with `pg_isready` health checks.
- **Pipeline & Integration Tests:** Downloads the 7 Olist datasets, executes `python main.py --stage all`, and runs `python -m pytest -v` (all 57 unit, integration, rollback, analytical, and Parquet tests against the disposable CI database).
- **Inspecting Results:** View live run logs and test summaries under the **Actions** tab of the GitHub repository (`LogiPulse CI`).

---

## Known Limitations & Future Improvements
- **Full-Refresh Pattern:** Uses atomic `TRUNCATE` + reload; incremental CDC/watermarking would be added for streaming or multi-million-row daily feeds.
- **Unpartitioned Parquet:** Single Snappy file per table/report; larger scale would add `year`/`month` Hive partitioning and optional AWS S3 upload (`boto3`).
- **Payment Grain:** `stg_payments` is preserved at payment grain outside `fact_order_items`; a dedicated `fact_payments` table can be added without modifying `fact_order_items`.

