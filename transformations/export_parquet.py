"""
LogiPulse Parquet Export Engine
Exports all 5 warehouse tables and 4 analytical SQL outputs to Snappy-compressed
Apache Parquet files using direct psycopg2-to-PyArrow typed serialization.
- Preserves exact Integer, Date, Timestamp, Boolean, NULL, and Decimal precision.
- Uses staged batch generation + Windows NTFS-safe backup/promote publication.
- Never deletes backups until post-promotion verification succeeds.
- Logs run_id, duration, row counts, and file sizes to logs/pipeline.log.
"""

import os
import sys
import time
import uuid
import shutil
import logging
from typing import Dict, List, Optional, Tuple
import pyarrow as pa
import pyarrow.parquet as pq

from database.connection import get_db_connection

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PARQUET_ROOT = os.path.join(BASE_DIR, "data", "parquet")
ANALYTICS_SQL_DIR = os.path.join(BASE_DIR, "sql", "analytics")
LOG_PATH = os.path.join(BASE_DIR, "logs", "pipeline.log")


def configure_export_logger() -> logging.Logger:
    """Configure persistent file logging to logs/pipeline.log and stdout."""
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    log = logging.getLogger("logipulse.parquet")
    log.setLevel(logging.INFO)
    log.propagate = False

    if not log.handlers:
        fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
        file_handler = logging.FileHandler(LOG_PATH, mode="a", encoding="utf-8")
        file_handler.setFormatter(fmt)
        stream_handler = logging.StreamHandler(sys.stdout)
        stream_handler.setFormatter(fmt)
        log.addHandler(file_handler)
        log.addHandler(stream_handler)

    return log


WAREHOUSE_SPECS: Dict[str, Tuple[str, pa.Schema]] = {
    "dim_customer": (
        "SELECT customer_key, customer_id, customer_unique_id, "
        "customer_zip_code_prefix, customer_city, customer_state, loaded_at "
        "FROM warehouse.dim_customer ORDER BY customer_key;",
        pa.schema([
            ("customer_key", pa.int64()),
            ("customer_id", pa.string()),
            ("customer_unique_id", pa.string()),
            ("customer_zip_code_prefix", pa.string()),
            ("customer_city", pa.string()),
            ("customer_state", pa.string()),
            ("loaded_at", pa.timestamp("us")),
        ]),
    ),
    "dim_product": (
        "SELECT product_key, product_id, product_category_name_pt, product_category_name_en, "
        "product_name_length, product_description_length, product_photos_qty, "
        "product_weight_g, product_length_cm, product_height_cm, product_width_cm, loaded_at "
        "FROM warehouse.dim_product ORDER BY product_key;",
        pa.schema([
            ("product_key", pa.int64()),
            ("product_id", pa.string()),
            ("product_category_name_pt", pa.string()),
            ("product_category_name_en", pa.string()),
            ("product_name_length", pa.int32()),
            ("product_description_length", pa.int32()),
            ("product_photos_qty", pa.int32()),
            ("product_weight_g", pa.decimal128(10, 2)),
            ("product_length_cm", pa.decimal128(10, 2)),
            ("product_height_cm", pa.decimal128(10, 2)),
            ("product_width_cm", pa.decimal128(10, 2)),
            ("loaded_at", pa.timestamp("us")),
        ]),
    ),
    "dim_seller": (
        "SELECT seller_key, seller_id, seller_zip_code_prefix, seller_city, seller_state, loaded_at "
        "FROM warehouse.dim_seller ORDER BY seller_key;",
        pa.schema([
            ("seller_key", pa.int64()),
            ("seller_id", pa.string()),
            ("seller_zip_code_prefix", pa.string()),
            ("seller_city", pa.string()),
            ("seller_state", pa.string()),
            ("loaded_at", pa.timestamp("us")),
        ]),
    ),
    "dim_date": (
        "SELECT date_key, calendar_date, year, quarter, month, month_name, "
        "day_of_month, day_of_week, day_name, is_weekend "
        "FROM warehouse.dim_date ORDER BY date_key;",
        pa.schema([
            ("date_key", pa.int32()),
            ("calendar_date", pa.date32()),
            ("year", pa.int32()),
            ("quarter", pa.int32()),
            ("month", pa.int32()),
            ("month_name", pa.string()),
            ("day_of_month", pa.int32()),
            ("day_of_week", pa.int32()),
            ("day_name", pa.string()),
            ("is_weekend", pa.bool_()),
        ]),
    ),
    "fact_order_items": (
        "SELECT order_item_fact_key, order_id, order_item_id, customer_key, product_key, seller_key, "
        "order_purchase_date_key, order_approved_date_key, delivered_carrier_date_key, "
        "delivered_customer_date_key, estimated_delivery_date_key, order_status, is_delivered, "
        "price, freight_value, total_item_value, delivery_duration_days, delivery_delay_days, loaded_at "
        "FROM warehouse.fact_order_items ORDER BY order_item_fact_key;",
        pa.schema([
            ("order_item_fact_key", pa.int64()),
            ("order_id", pa.string()),
            ("order_item_id", pa.int32()),
            ("customer_key", pa.int64()),
            ("product_key", pa.int64()),
            ("seller_key", pa.int64()),
            ("order_purchase_date_key", pa.int32()),
            ("order_approved_date_key", pa.int32()),
            ("delivered_carrier_date_key", pa.int32()),
            ("delivered_customer_date_key", pa.int32()),
            ("estimated_delivery_date_key", pa.int32()),
            ("order_status", pa.string()),
            ("is_delivered", pa.bool_()),
            ("price", pa.decimal128(10, 2)),
            ("freight_value", pa.decimal128(10, 2)),
            ("total_item_value", pa.decimal128(10, 2)),
            ("delivery_duration_days", pa.decimal128(10, 2)),
            ("delivery_delay_days", pa.decimal128(10, 2)),
            ("loaded_at", pa.timestamp("us")),
        ]),
    ),
}

ANALYTICS_SPECS: Dict[str, Tuple[str, pa.Schema]] = {
    "monthly_revenue_trends": (
        "01_monthly_revenue_trends.sql",
        pa.schema([
            ("year_month", pa.string()),
            ("year", pa.int32()),
            ("month", pa.int32()),
            ("month_name", pa.string()),
            ("month_coverage_status", pa.string()),
            ("is_zero_active_order_month", pa.bool_()),
            ("order_count", pa.int64()),
            ("item_count", pa.int64()),
            ("item_revenue", pa.decimal128(14, 2)),
            ("freight_revenue", pa.decimal128(14, 2)),
            ("active_order_gmv", pa.decimal128(14, 2)),
            ("avg_order_value", pa.decimal128(10, 2)),
            ("prev_month_gmv", pa.decimal128(14, 2)),
            ("mom_growth_pct", pa.decimal128(10, 2)),
            ("cumulative_gmv", pa.decimal128(14, 2)),
            ("revenue_rank", pa.int64()),
        ]),
    ),
    "regional_delivery_performance": (
        "02_regional_delivery_performance.sql",
        pa.schema([
            ("customer_state", pa.string()),
            ("delivered_orders", pa.int64()),
            ("avg_delivery_days", pa.decimal128(6, 2)),
            ("avg_delay_days", pa.decimal128(6, 2)),
            ("late_orders", pa.int64()),
            ("on_time_orders", pa.int64()),
            ("late_delivery_pct", pa.decimal128(6, 2)),
            ("sla_tier", pa.string()),
            ("slowest_rank", pa.int64()),
            ("late_rate_row_num", pa.int64()),
        ]),
    ),
    "repeat_customer_analysis": (
        "03_repeat_customer_analysis.sql",
        pa.schema([
            ("buyer_segment", pa.string()),
            ("unique_buyers", pa.int64()),
            ("total_orders", pa.int32()),
            ("segment_active_gmv", pa.decimal128(14, 2)),
            ("avg_orders_per_buyer", pa.decimal128(6, 2)),
            ("avg_lifetime_active_gmv", pa.decimal128(10, 2)),
            ("pct_of_buyers", pa.decimal128(6, 2)),
            ("pct_of_gmv", pa.decimal128(6, 2)),
            ("gmv_rank", pa.int64()),
        ]),
    ),
    "product_category_performance": (
        "04_product_category_performance.sql",
        pa.schema([
            ("product_category_name_en", pa.string()),
            ("order_count", pa.int64()),
            ("item_count", pa.int64()),
            ("item_revenue", pa.decimal128(14, 2)),
            ("freight_revenue", pa.decimal128(14, 2)),
            ("active_order_gmv", pa.decimal128(14, 2)),
            ("avg_item_price", pa.decimal128(10, 2)),
            ("freight_share_pct", pa.decimal128(6, 2)),
            ("gmv_share_pct", pa.decimal128(6, 2)),
            ("cumulative_gmv", pa.decimal128(14, 2)),
            ("gmv_row_num", pa.int64()),
            ("volume_rank", pa.int64()),
        ]),
    ),
}


def _export_single_query(conn, sql: str, schema: pa.Schema, out_path: str) -> int:
    """Execute SQL, build typed PyArrow Table, write Snappy Parquet, and validate read-back."""
    with conn.cursor() as cur:
        cur.execute(sql)
        col_names = [desc.name for desc in cur.description]
        rows = cur.fetchall()

    expected_cols = schema.names
    if col_names != expected_cols:
        raise ValueError(f"Column mismatch for {out_path}: SQL={col_names}, Schema={expected_cols}")

    columns_dict = {name: [row[idx] for row in rows] for idx, name in enumerate(col_names)}
    table = pa.Table.from_pydict(columns_dict, schema=schema)

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    pq.write_table(table, out_path, compression="snappy")

    # Immediate read-back & metadata validation on staged file
    pf = pq.ParquetFile(out_path)
    if pf.metadata.num_rows != len(rows):
        raise ValueError(f"Parquet metadata row mismatch on {out_path}: {pf.metadata.num_rows} != {len(rows)}")
    if pf.metadata.num_row_groups > 0:
        codec = pf.metadata.row_group(0).column(0).compression
        if codec != "SNAPPY":
            raise ValueError(f"Unexpected compression codec on {out_path}: {codec}")

    read_back = pq.read_table(out_path)
    if read_back.num_rows != len(rows) or not read_back.schema.equals(schema):
        raise ValueError(f"Read-back validation failed on {out_path}")

    return len(rows)


def run_parquet_exports(
    force_fail_target: Optional[str] = None,
    force_fail_promote_step: Optional[str] = None,
) -> Dict[str, Dict[str, object]]:
    """
    Export all 5 warehouse tables and 4 analytical outputs using staged batch publication.

    Args:
        force_fail_target: Optional export name to fail during staging (tests rollback safety).
        force_fail_promote_step: Optional ('after_warehouse') to fail mid-promotion (tests backup restore).

    Returns:
        Dictionary mapping dataset name -> {path, row_count, file_size_bytes}.
    """
    log = configure_export_logger()
    run_id = str(uuid.uuid4())[:8]
    start_ts = time.perf_counter()

    staging_root = os.path.join(PARQUET_ROOT, f".staging_{run_id}")
    backup_root = os.path.join(PARQUET_ROOT, f".backup_{run_id}")
    live_wh = os.path.join(PARQUET_ROOT, "warehouse")
    live_an = os.path.join(PARQUET_ROOT, "analytics")
    stg_wh = os.path.join(staging_root, "warehouse")
    stg_an = os.path.join(staging_root, "analytics")

    log.info("[run_id=%s] Starting staged Parquet batch export.", run_id)

    staged_results: Dict[str, Dict[str, object]] = {}
    conn = get_db_connection()

    try:
        os.makedirs(stg_wh, exist_ok=True)
        os.makedirs(stg_an, exist_ok=True)

        # 1. Stage all 5 warehouse tables
        for name, (sql, schema) in WAREHOUSE_SPECS.items():
            if force_fail_target == name:
                raise RuntimeError(f"Simulated export failure on {name}")
            stg_path = os.path.join(stg_wh, f"{name}.parquet")
            cnt = _export_single_query(conn, sql, schema, stg_path)
            live_path = os.path.join(live_wh, f"{name}.parquet")
            staged_results[name] = {
                "path": live_path,
                "row_count": cnt,
                "file_size_bytes": os.path.getsize(stg_path),
            }
            log.info("[run_id=%s] Staged warehouse.%s (%d rows, %d bytes)",
                     run_id, name, cnt, staged_results[name]["file_size_bytes"])

        # 2. Stage all 4 analytical outputs
        for name, (sql_file, schema) in ANALYTICS_SPECS.items():
            if force_fail_target == name:
                raise RuntimeError(f"Simulated export failure on {name}")
            with open(os.path.join(ANALYTICS_SQL_DIR, sql_file), "r", encoding="utf-8") as f:
                sql = f.read()
            stg_path = os.path.join(stg_an, f"{name}.parquet")
            cnt = _export_single_query(conn, sql, schema, stg_path)
            live_path = os.path.join(live_an, f"{name}.parquet")
            staged_results[name] = {
                "path": live_path,
                "row_count": cnt,
                "file_size_bytes": os.path.getsize(stg_path),
            }
            log.info("[run_id=%s] Staged analytics.%s (%d rows, %d bytes)",
                     run_id, name, cnt, staged_results[name]["file_size_bytes"])

        # 3. Windows NTFS-safe batch publication (backup -> promote -> verify -> delete backup)
        os.makedirs(backup_root, exist_ok=True)
        backed_up_wh = False
        backed_up_an = False

        try:
            if os.path.exists(live_wh):
                os.rename(live_wh, os.path.join(backup_root, "warehouse"))
                backed_up_wh = True
            if os.path.exists(live_an):
                os.rename(live_an, os.path.join(backup_root, "analytics"))
                backed_up_an = True

            os.rename(stg_wh, live_wh)
            if force_fail_promote_step == "after_warehouse":
                raise OSError("Simulated mid-promotion failure after warehouse directory swap")
            os.rename(stg_an, live_an)

            # Post-promotion verification before deleting backups
            for name, meta in staged_results.items():
                if not os.path.exists(meta["path"]):
                    raise RuntimeError(f"Post-promotion check failed: missing {meta['path']}")

        except Exception as pub_exc:
            log.error("[run_id=%s] Publication failed (%s); restoring backup directories.", run_id, pub_exc)
            if os.path.exists(live_wh) and backed_up_wh:
                shutil.move(live_wh, os.path.join(staging_root, "warehouse_revert"))
            if os.path.exists(live_an) and backed_up_an:
                shutil.move(live_an, os.path.join(staging_root, "analytics_revert"))
            if backed_up_wh and os.path.exists(os.path.join(backup_root, "warehouse")):
                os.rename(os.path.join(backup_root, "warehouse"), live_wh)
            if backed_up_an and os.path.exists(os.path.join(backup_root, "analytics")):
                os.rename(os.path.join(backup_root, "analytics"), live_an)
            raise

        # Only delete backups after successful publication verification
        if os.path.exists(backup_root):
            shutil.rmtree(backup_root)

        duration = round(time.perf_counter() - start_ts, 3)
        log.info("[run_id=%s] Published all 9 Parquet files successfully in %.3fs.", run_id, duration)
        return staged_results

    finally:
        conn.close()
        if os.path.exists(staging_root):
            shutil.rmtree(staging_root, ignore_errors=True)
        if os.path.exists(backup_root):
            shutil.rmtree(backup_root, ignore_errors=True)


if __name__ == "__main__":
    try:
        results = run_parquet_exports()
        print("\nPARQUET EXPORT SUCCESS REPORT:")
        for dataset, info in results.items():
            print(f"  {dataset:<32} {info['row_count']:>8,} rows | {info['file_size_bytes']:>10,} bytes | {info['path']}")
    except Exception as exc:
        print(f"\nPARQUET EXPORT FAILED: {exc}", file=sys.stderr)
        sys.exit(1)

