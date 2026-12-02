# LogiPulse — Phase 5: Apache Parquet Export Documentation

## 1. Export Architecture
[export_parquet.py](file:///d:/LogiPulse/transformations/export_parquet.py) exports all 5 dimensional warehouse tables and all 4 analytical SQL outputs directly from PostgreSQL (`psycopg2`) into typed PyArrow tables (`pyarrow.Table.from_pydict(..., schema=...)`) using **Snappy** compression and **staged batch publication**.

- **Direct `psycopg2` -> `PyArrow` Serialization:** Avoids Pandas intermediate conversion so nullable integers (`int32`), exact `Decimal` monetary/percentage columns (`decimal128`), `date32`, `timestamp[us]`, `bool_`, and `NULL`s are preserved without `float64` coercion.
- **Windows NTFS-Safe Batch Publication:** All 9 files are staged into `data/parquet/.staging_<run_id>/`, validated against PostgreSQL (metadata row count, read-back row count, exact Arrow schema, and `SNAPPY` codec), and only then promoted via same-volume `os.rename()` backup/swap (`data/parquet/.backup_<run_id>/`). Backups are deleted only after post-promotion verification succeeds; any mid-staging or mid-promotion failure restores backups and cleans up temporary directories.

---

## 2. Export Inventory, Row Counts, File Sizes & Compression

| Dataset | Output Path (`data/parquet/...`) | Rows | Size (Bytes) | Codec |
| :--- | :--- | ---: | ---: | :--- |
| `dim_customer` | `warehouse/dim_customer.parquet` | 99,441 | 7,441,059 | SNAPPY |
| `dim_product` | `warehouse/dim_product.parquet` | 32,951 | 1,588,938 | SNAPPY |
| `dim_seller` | `warehouse/dim_seller.parquet` | 3,095 | 150,274 | SNAPPY |
| `dim_date` | `warehouse/dim_date.parquet` | 1,829 | 23,553 | SNAPPY |
| `fact_order_items` | `warehouse/fact_order_items.parquet` | 112,650 | 6,862,717 | SNAPPY |
| `monthly_revenue_trends` | `analytics/monthly_revenue_trends.parquet` | 25 | 6,805 | SNAPPY |
| `regional_delivery_performance` | `analytics/regional_delivery_performance.parquet` | 27 | 4,457 | SNAPPY |
| `repeat_customer_analysis` | `analytics/repeat_customer_analysis.parquet` | 3 | 3,103 | SNAPPY |
| `product_category_performance` | `analytics/product_category_performance.parquet` | 74 | 9,587 | SNAPPY |

*(All `.parquet` files under `data/parquet/` are excluded from Git via `.gitignore`.)*

---

## 3. Arrow Schema & Decimal Precision Summary
- **Warehouse `numeric(10, 2)` columns:** `decimal128(10, 2)`.
- **Analytical monetary sums & cumulative GMV:** `decimal128(14, 2)`.
- **Analytical monetary averages & MoM growth %:** `decimal128(10, 2)`.
- **Analytical delivery averages, order ratios & share %:** `decimal128(6, 2)`.
- **Integers:** `int32` for `int4` columns (preserving nullable `dim_date` / `dim_product` attributes and `-1`/`-2` date keys); `int64` for `int8` surrogate keys, counts, and ranks.
- **Dates & Timestamps:** `date32` for `calendar_date`; `timestamp[us]` for `loaded_at`.

---

## 4. Execution & Validation
```powershell
.\.venv\Scripts\python.exe -m transformations.export_parquet
.\.venv\Scripts\python.exe -m pytest tests/test_parquet.py -v
```
- **Validation Verified:**
  - PostgreSQL source row count == `pq.ParquetFile` metadata count == read-back `num_rows` for all 9 files.
  - `dim_date.parquet` preserves `-1` (`Unknown`) and `-2` (`Not Applicable`) with `NULL` calendar fields.
  - `fact_order_items.parquet` preserves `2,461` `NULL` delivery metric pairs, `Total GMV = 15,848,243.14`, and `Active-order GMV = 15,740,216.93`.
  - All 4 analytical Parquet files match live PostgreSQL SQL outputs cell-for-cell.
  - Mid-staging and mid-promotion failure tests confirm backup restoration preserves all 9 live files.

---

## 5. Known Limitations
- Exports write unpartitioned single Parquet files per table/report, which is optimal for ~112k-row MVP datasets; multi-million-row scale would add year/month Hive partitioning (`pq.write_to_dataset`).

