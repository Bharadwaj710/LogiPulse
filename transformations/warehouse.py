"""
LogiPulse Dimensional Data Warehouse Loader
Executes atomic, idempotent loading from staging.* into warehouse.*:
- Truncates fact before dimensions (NO CASCADE, RESTART IDENTITY).
- Loads dimensions deterministically before fact_order_items.
- Validates surrogate-key mappings before fact insertion.
- Validates uniqueness, row-count reconciliation, and all 8 FKs before commit.
- Logs run_id, duration, and counts to logs/pipeline.log without exposing secrets.
"""

import os
import sys
import time
import uuid
import logging
from typing import Dict, Tuple
import psycopg2

from database.connection import get_db_connection, get_masked_url

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_PATH = os.path.join(BASE_DIR, "logs", "pipeline.log")
DDL_PATH = os.path.join(BASE_DIR, "sql", "dimensions", "01_create_warehouse_tables.sql")
DIM_LOAD_PATH = os.path.join(BASE_DIR, "sql", "dimensions", "02_load_dimensions.sql")
FACT_LOAD_PATH = os.path.join(BASE_DIR, "sql", "facts", "01_load_fact_order_items.sql")

EXPECTED_DIM_DATE_COUNT = 1829  # 1,827 calendar days (2016-01-01..2020-12-31) + 2 special members (-1, -2)


def configure_warehouse_logger() -> logging.Logger:
    """Configure persistent file logging to logs/pipeline.log and stdout."""
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    log = logging.getLogger("logipulse.warehouse")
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


def _validate_surrogate_mappings(cur) -> None:
    """Verify 0 unmatched natural keys before inserting into fact_order_items."""
    checks = {
        "dim_customer": """
            SELECT COUNT(*) FROM staging.stg_order_items oi
            JOIN staging.stg_orders o ON oi.order_id = o.order_id
            LEFT JOIN warehouse.dim_customer dc ON o.customer_id = dc.customer_id
            WHERE dc.customer_key IS NULL;
        """,
        "dim_product": """
            SELECT COUNT(*) FROM staging.stg_order_items oi
            LEFT JOIN warehouse.dim_product dp ON oi.product_id = dp.product_id
            WHERE dp.product_key IS NULL;
        """,
        "dim_seller": """
            SELECT COUNT(*) FROM staging.stg_order_items oi
            LEFT JOIN warehouse.dim_seller ds ON oi.seller_id = ds.seller_id
            WHERE ds.seller_key IS NULL;
        """,
        "dim_date_purchase": """
            SELECT COUNT(*) FROM staging.stg_order_items oi
            JOIN staging.stg_orders o ON oi.order_id = o.order_id
            LEFT JOIN warehouse.dim_date dd
              ON TO_CHAR(o.order_purchase_timestamp, 'YYYYMMDD')::INTEGER = dd.date_key
            WHERE dd.date_key IS NULL;
        """,
        "dim_date_estimated": """
            SELECT COUNT(*) FROM staging.stg_order_items oi
            JOIN staging.stg_orders o ON oi.order_id = o.order_id
            LEFT JOIN warehouse.dim_date dd
              ON TO_CHAR(o.order_estimated_delivery_date, 'YYYYMMDD')::INTEGER = dd.date_key
            WHERE dd.date_key IS NULL;
        """,
    }
    for name, sql in checks.items():
        cur.execute(sql)
        unmatched = cur.fetchone()[0]
        if unmatched > 0:
            raise ValueError(f"Surrogate-key mapping validation failed for {name}: {unmatched} unmatched rows")


def _validate_warehouse_integrity(cur) -> Dict[str, int]:
    """Validate staging-to-warehouse row counts and fact uniqueness before commit."""
    reconciliation_pairs = [
        ("staging.stg_customers", "warehouse.dim_customer"),
        ("staging.stg_products", "warehouse.dim_product"),
        ("staging.stg_sellers", "warehouse.dim_seller"),
        ("staging.stg_order_items", "warehouse.fact_order_items"),
    ]
    counts: Dict[str, int] = {}

    for stg_tbl, wh_tbl in reconciliation_pairs:
        cur.execute(f"SELECT COUNT(*) FROM {stg_tbl};")
        stg_cnt = cur.fetchone()[0]
        cur.execute(f"SELECT COUNT(*) FROM {wh_tbl};")
        wh_cnt = cur.fetchone()[0]
        if stg_cnt != wh_cnt:
            raise ValueError(f"Reconciliation mismatch: {stg_tbl} ({stg_cnt}) != {wh_tbl} ({wh_cnt})")
        counts[wh_tbl] = wh_cnt

    cur.execute("SELECT COUNT(*) FROM warehouse.dim_date;")
    date_cnt = cur.fetchone()[0]
    if date_cnt != EXPECTED_DIM_DATE_COUNT:
        raise ValueError(f"dim_date count mismatch: expected {EXPECTED_DIM_DATE_COUNT}, got {date_cnt}")
    counts["warehouse.dim_date"] = date_cnt

    # Fact grain uniqueness check
    cur.execute("""
        SELECT COUNT(*) - COUNT(DISTINCT (order_id, order_item_id))
        FROM warehouse.fact_order_items;
    """)
    dup_grain = cur.fetchone()[0]
    if dup_grain != 0:
        raise ValueError(f"Fact grain uniqueness violated: {dup_grain} duplicate (order_id, order_item_id) rows")

    return counts


def run_warehouse_load(force_fail: bool = False) -> Tuple[bool, Dict[str, int]]:
    """
    Execute atomic full-refresh dimensional warehouse load inside a single transaction.

    Args:
        force_fail: If True, injects a simulated error before commit to verify rollback safety.

    Returns:
        (success, warehouse_row_counts)
    """
    log = configure_warehouse_logger()
    run_id = str(uuid.uuid4())[:8]
    start_ts = time.perf_counter()

    log.info("[run_id=%s] Starting warehouse load on %s", run_id, get_masked_url())

    with open(DDL_PATH, "r", encoding="utf-8") as f:
        ddl_sql = f.read()
    with open(DIM_LOAD_PATH, "r", encoding="utf-8") as f:
        dim_sql = f.read()
    with open(FACT_LOAD_PATH, "r", encoding="utf-8") as f:
        fact_sql = f.read()

    conn = get_db_connection()
    conn.autocommit = False

    try:
        with conn.cursor() as cur:
            # 1. Create warehouse schema, tables, constraints, and indexes
            cur.execute(ddl_sql)
            log.info("[run_id=%s] Warehouse DDL applied successfully.", run_id)

            # 2. Truncate fact before dimensions and reload all 4 dimensions deterministically
            cur.execute(dim_sql)
            log.info("[run_id=%s] Dimensions loaded deterministically.", run_id)

            # 3. Validate surrogate-key mappings prior to fact load
            _validate_surrogate_mappings(cur)
            log.info("[run_id=%s] Surrogate-key mapping validation passed (0 unmatched keys).", run_id)

            # 4. Load fact_order_items
            cur.execute(fact_sql)
            log.info("[run_id=%s] fact_order_items loaded.", run_id)

            if force_fail:
                log.warning("[run_id=%s] Simulating intentional failure before commit!", run_id)
                raise psycopg2.DatabaseError("Simulated fault injection in warehouse load")

            # 5. Validate row-count reconciliation and fact grain uniqueness
            counts = _validate_warehouse_integrity(cur)
            for tbl, cnt in counts.items():
                log.info("[run_id=%s] Verified %s = %d rows", run_id, tbl, cnt)

        conn.commit()
        duration = round(time.perf_counter() - start_ts, 3)
        log.info("[run_id=%s] Warehouse load committed successfully in %.3fs.", run_id, duration)
        return True, counts

    except Exception as exc:
        conn.rollback()
        duration = round(time.perf_counter() - start_ts, 3)
        log.error("[run_id=%s] Warehouse load failed after %.3fs: %s. Transaction rolled back.",
                  run_id, duration, exc)
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        ok, wh_counts = run_warehouse_load()
        print("\nWAREHOUSE LOAD SUCCESS REPORT:")
        for tbl in [
            "warehouse.dim_customer",
            "warehouse.dim_product",
            "warehouse.dim_seller",
            "warehouse.dim_date",
            "warehouse.fact_order_items",
        ]:
            print(f"  {tbl}: {wh_counts[tbl]:,} rows")
    except Exception as e:
        print(f"\nWAREHOUSE LOAD FAILED: {e}", file=sys.stderr)
        sys.exit(1)

