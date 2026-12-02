"""
LogiPulse Raw Data Ingestion Engine
Executes atomic full-refresh ingestion of all 7 source CSV files into PostgreSQL 'raw' schema.
Guarantees idempotency and transactional integrity:
- Truncation, loading, and row count verification occur inside a single transaction.
- Rolls back the entire refresh if any table fails or count mismatch occurs.
- Never leaves partially loaded tables.
"""

import os
import sys
import logging
from typing import Dict, Tuple
import psycopg2

from database.connection import get_db_connection, get_masked_url
from ingestion.extract import get_csv_row_count
from ingestion.validators import validate_all_datasets

logger = logging.getLogger(__name__)

RAW_TABLE_FILE_MAP: Dict[str, str] = {
    "raw.customers": "olist_customers_dataset.csv",
    "raw.orders": "olist_orders_dataset.csv",
    "raw.order_items": "olist_order_items_dataset.csv",
    "raw.products": "olist_products_dataset.csv",
    "raw.payments": "olist_order_payments_dataset.csv",
    "raw.sellers": "olist_sellers_dataset.csv",
    "raw.product_category_translation": "product_category_name_translation.csv"
}

# Truncation order: child tables before parents, NO CASCADE.
# This prevents any risk of affecting tables in staging or warehouse schemas
# even when foreign-key dependencies exist in future phases.
# Phase 1 raw tables have no dependents yet, but this ordering is correct
# and safe for all future phases without modification.
RAW_TRUNCATION_ORDER = [
    "raw.payments",           # references raw.orders (child)
    "raw.order_items",        # references raw.orders, products, sellers (child)
    "raw.orders",             # references raw.customers (child)
    "raw.customers",          # parent
    "raw.products",           # parent
    "raw.sellers",            # parent
    "raw.product_category_translation",  # standalone lookup
]

def init_raw_schema(conn) -> None:
    """Execute raw DDL schema script to ensure tables exist."""
    schema_sql_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        "database", "schema.sql"
    )
    with open(schema_sql_path, "r", encoding="utf-8") as f:
        ddl = f.read()
    with conn.cursor() as cur:
        cur.execute(ddl)
    logger.info("Raw schema and table DDL applied successfully.")

def load_raw_table(cur, table_name: str, csv_path: str) -> int:
    """Bulk load a single CSV into a PostgreSQL table using COPY expert."""
    logger.info("Bulk copying %s into %s ...", os.path.basename(csv_path), table_name)
    copy_sql = f"COPY {table_name} FROM STDIN WITH (FORMAT csv, HEADER true, NULL '')"
    with open(csv_path, "r", encoding="utf-8") as f:
        cur.copy_expert(copy_sql, f)
    
    cur.execute(f"SELECT COUNT(*) FROM {table_name};")
    db_count = cur.fetchone()[0]
    return db_count

def run_atomic_raw_ingestion(raw_dir: str, force_fail_table: str = None) -> Tuple[bool, Dict[str, int]]:
    """
    Execute full-refresh ingestion of all 7 raw datasets inside an atomic transaction.
    
    Args:
        raw_dir: Path to raw directory containing the 7 CSV files.
        force_fail_table: Optional table name to deliberately simulate failure for testing rollback.
        
    Returns:
        (success_bool, metrics_dict)
    """
    logger.info("Starting atomic raw ingestion on target: %s", get_masked_url())
    
    # 1. Pre-ingestion validation
    valid, val_report = validate_all_datasets(raw_dir)
    if not valid:
        logger.error("Pre-ingestion validation failed: %s", val_report)
        raise ValueError(f"Pre-ingestion validation failure: {val_report}")

    # Calculate expected CSV counts
    expected_counts = {}
    for table_name, csv_file in RAW_TABLE_FILE_MAP.items():
        csv_path = os.path.join(raw_dir, csv_file)
        expected_counts[table_name] = get_csv_row_count(csv_path)

    conn = get_db_connection()
    # Transactional control: autocommit False
    conn.autocommit = False
    
    actual_counts = {}
    try:
        # Step A: Initialize schema if needed
        init_raw_schema(conn)

        with conn.cursor() as cur:
            # Step B: Targeted truncation of raw tables only, in child-first order.
            # Explicitly listing each table avoids CASCADE propagating to staging/warehouse.
            # In Phase 1 there are no dependents; this ordering remains correct in later phases.
            for table_name in RAW_TRUNCATION_ORDER:
                cur.execute(f"TRUNCATE TABLE {table_name};")
                logger.info("Truncated %s.", table_name)

            # Step C: Sequential bulk copy for all 7 tables
            for table_name, csv_file in RAW_TABLE_FILE_MAP.items():
                if force_fail_table and force_fail_table == table_name:
                    logger.warning("Simulating intentional failure on table %s for rollback verification!", table_name)
                    raise psycopg2.DatabaseError(f"Simulated fault injection on {table_name}")

                csv_path = os.path.join(raw_dir, csv_file)
                db_count = load_raw_table(cur, table_name, csv_path)
                expected_count = expected_counts[table_name]

                # Immediate parity check
                if db_count != expected_count:
                    raise ValueError(
                        f"Row count mismatch on {table_name}: DB={db_count}, CSV={expected_count}!"
                    )
                actual_counts[table_name] = db_count
                logger.info("Parity verified for %s: %d records.", table_name, db_count)

        # Step D: Commit transaction only after all tables load and verify
        conn.commit()
        logger.info("Atomic ingestion committed successfully! All 7 tables loaded without errors.")
        return True, actual_counts

    except Exception as e:
        # Step E: Rollback entire transaction on any failure
        logger.error("Ingestion failed: %s. Rolling back all database modifications!", e)
        conn.rollback()
        raise
    finally:
        conn.close()

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    raw_directory = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raw")
    try:
        success, counts = run_atomic_raw_ingestion(raw_directory)
        print("\nINGESTION SUCCESS REPORT:")
        for t, c in counts.items():
            print(f"  {t}: {c:,} rows")
    except Exception as exc:
        print(f"\nINGESTION FAILED: {exc}", file=sys.stderr)
        sys.exit(1)

