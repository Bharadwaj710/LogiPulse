"""
LogiPulse Staging Cleaning & Transformation Runner
Executes idempotent, atomic SQL transformations from raw.* into staging.*.
- Parent tables created before child tables; child tables truncated before parents (NO CASCADE).
- All DDL, truncation, transformations, quality tracking, and parity checks run in one transaction.
- Persistent structured logging written to logs/pipeline.log with run_id, duration, and counts.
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
DDL_PATH = os.path.join(BASE_DIR, "sql", "staging", "01_create_staging_tables.sql")
TRANSFORM_PATH = os.path.join(BASE_DIR, "sql", "staging", "02_transform_staging.sql")

RAW_TO_STAGING_MAP: Dict[str, str] = {
    "raw.customers": "staging.stg_customers",
    "raw.sellers": "staging.stg_sellers",
    "raw.products": "staging.stg_products",
    "raw.orders": "staging.stg_orders",
    "raw.order_items": "staging.stg_order_items",
    "raw.payments": "staging.stg_payments",
}


def configure_pipeline_logger() -> logging.Logger:
    """Configure persistent file logging to logs/pipeline.log and stdout."""
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    log = logging.getLogger("logipulse.staging")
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


def run_staging_transformation(force_fail: bool = False) -> Tuple[bool, Dict[str, int], Dict[str, int]]:
    """
    Execute atomic full-refresh staging transformation inside a single transaction.

    Args:
        force_fail: If True, injects a simulated error before commit to verify rollback safety.

    Returns:
        (success, staging_row_counts, quality_issue_counts)
    """
    log = configure_pipeline_logger()
    run_id = str(uuid.uuid4())[:8]
    start_ts = time.perf_counter()

    log.info("[run_id=%s] Starting staging transformation on %s", run_id, get_masked_url())

    with open(DDL_PATH, "r", encoding="utf-8") as f:
        ddl_sql = f.read()
    with open(TRANSFORM_PATH, "r", encoding="utf-8") as f:
        transform_sql = f.read()

    conn = get_db_connection()
    conn.autocommit = False

    staging_counts: Dict[str, int] = {}
    issue_counts: Dict[str, int] = {}

    try:
        with conn.cursor() as cur:
            # 1. Ensure staging schema and tables exist (parent-first)
            cur.execute(ddl_sql)
            log.info("[run_id=%s] Staging DDL applied successfully.", run_id)

            # 2. Execute child-first truncation (NO CASCADE), parent-first transforms, & quality logging
            cur.execute(transform_sql)
            log.info("[run_id=%s] Staging SQL transformations and quality audit executed.", run_id)

            # Optional fault injection for rollback verification tests
            if force_fail:
                log.warning("[run_id=%s] Simulating intentional failure before commit!", run_id)
                raise psycopg2.DatabaseError("Simulated fault injection in staging transformation")

            # 3. Verify raw-to-staging row-count parity inside transaction
            for raw_tbl, stg_tbl in RAW_TO_STAGING_MAP.items():
                cur.execute(f"SELECT COUNT(*) FROM {raw_tbl};")
                raw_cnt = cur.fetchone()[0]
                cur.execute(f"SELECT COUNT(*) FROM {stg_tbl};")
                stg_cnt = cur.fetchone()[0]

                if raw_cnt != stg_cnt:
                    raise ValueError(
                        f"Row-count parity mismatch {raw_tbl} ({raw_cnt}) != {stg_tbl} ({stg_cnt})"
                    )
                staging_counts[stg_tbl] = stg_cnt
                log.info("[run_id=%s] Parity verified: %s = %d rows", run_id, stg_tbl, stg_cnt)

            # 4. Collect data quality issue counts
            cur.execute(
                "SELECT issue_type, COUNT(*) FROM staging.data_quality_issues "
                "GROUP BY issue_type ORDER BY issue_type;"
            )
            for issue_type, cnt in cur.fetchall():
                issue_counts[issue_type] = cnt

            total_issues = sum(issue_counts.values())
            log.info("[run_id=%s] Recorded %d total data quality issues across %d issue types.",
                     run_id, total_issues, len(issue_counts))

        conn.commit()
        duration = round(time.perf_counter() - start_ts, 3)
        log.info("[run_id=%s] Staging transformation committed successfully in %.3fs.", run_id, duration)
        return True, staging_counts, issue_counts

    except Exception as exc:
        conn.rollback()
        duration = round(time.perf_counter() - start_ts, 3)
        log.error("[run_id=%s] Staging transformation failed after %.3fs: %s. Transaction rolled back.",
                  run_id, duration, exc)
        raise
    finally:
        conn.close()


if __name__ == "__main__":
    try:
        ok, stg_counts, q_counts = run_staging_transformation()
        print("\nSTAGING TRANSFORMATION SUCCESS REPORT:")
        for tbl, cnt in stg_counts.items():
            print(f"  {tbl}: {cnt:,} rows")
        print(f"  staging.data_quality_issues: {sum(q_counts.values()):,} total issues")
        for itype, cnt in q_counts.items():
            print(f"    - {itype}: {cnt:,}")
    except Exception as e:
        print(f"\nSTAGING TRANSFORMATION FAILED: {e}", file=sys.stderr)
        sys.exit(1)

