"""
LogiPulse Pytest Suite: Phase 2 — Staging Cleaning & Transformation Tests
Verifies row-count parity, column standardization, data types, is_delivered vs
has_delivery_timestamp semantics, category fallbacks, quality issue tracking,
referential integrity, idempotency, rollback preservation, and persistent logging.
"""

import os
import pytest
from dotenv import load_dotenv

from database.connection import get_db_connection
from transformations.clean import (
    LOG_PATH,
    RAW_TO_STAGING_MAP,
    run_staging_transformation,
)

load_dotenv()

HAS_DB_CONFIG = bool(os.getenv("DB_PASSWORD"))

EXPECTED_QUALITY_COUNTS = {
    "DELIVERED_NULL_DATE": 8,
    "CARRIER_BEFORE_APPROVED": 1359,
    "CUSTOMER_BEFORE_CARRIER": 23,
    "MISSING_CATEGORY": 610,
    "MISSING_NAME_LENGTH": 610,
    "MISSING_DESCRIPTION_LENGTH": 610,
    "MISSING_PHOTOS_QTY": 610,
    "MISSING_WEIGHT": 2,
    "MISSING_LENGTH": 2,
    "MISSING_HEIGHT": 2,
    "MISSING_WIDTH": 2,
    "NONPOSITIVE_WEIGHT": 4,
    "UNTRANSLATED_CATEGORY": 13,
    "UNDEFINED_PAYMENT_TYPE": 3,
    "ZERO_PAYMENT_VALUE": 9,
    "ZERO_INSTALLMENTS": 2,
}


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_staging_row_count_parity():
    """Verify exact raw-to-staging row-count parity across all 6 staging tables."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        for raw_tbl, stg_tbl in RAW_TO_STAGING_MAP.items():
            cur.execute(f"SELECT COUNT(*) FROM {raw_tbl};")
            raw_cnt = cur.fetchone()[0]
            cur.execute(f"SELECT COUNT(*) FROM {stg_tbl};")
            stg_cnt = cur.fetchone()[0]
            assert stg_cnt == raw_cnt, f"Parity mismatch: {raw_tbl}={raw_cnt}, {stg_tbl}={stg_cnt}"
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_staging_column_standardization_and_types():
    """Verify standardized column names, integer/numeric data types, ZIP padding, and casing."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute("""
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_schema = 'staging' AND table_name = 'stg_products';
        """)
        prod_cols = dict(cur.fetchall())
        assert prod_cols["product_name_length"] == "integer"
        assert prod_cols["product_description_length"] == "integer"
        assert prod_cols["product_photos_qty"] == "integer"
        assert prod_cols["product_weight_g"] == "numeric"

        # Verify leading-zero ZIP codes preserved as 5-char strings
        cur.execute("""
            SELECT COUNT(*) FROM staging.stg_customers
            WHERE LENGTH(customer_zip_code_prefix) <> 5
               OR customer_city <> LOWER(TRIM(customer_city))
               OR customer_state <> UPPER(TRIM(customer_state))
               OR LENGTH(customer_state) <> 2;
        """)
        assert cur.fetchone()[0] == 0

        cur.execute("""
            SELECT COUNT(*) FROM staging.stg_sellers
            WHERE LENGTH(seller_zip_code_prefix) <> 5
               OR seller_city <> LOWER(TRIM(seller_city))
               OR seller_state <> UPPER(TRIM(seller_state))
               OR LENGTH(seller_state) <> 2;
        """)
        assert cur.fetchone()[0] == 0
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_orders_delivered_and_timestamp_semantics():
    """
    Verify is_delivered (96,478) vs has_delivery_timestamp (96,476),
    preserving the 8 delivered orders with NULL delivery timestamps.
    """
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                COUNT(*) FILTER (WHERE is_delivered) AS total_delivered,
                COUNT(*) FILTER (WHERE is_delivered AND NOT has_delivery_timestamp) AS delivered_null_ts,
                COUNT(*) FILTER (WHERE has_delivery_timestamp) AS total_with_ts,
                COUNT(*) FILTER (WHERE is_delivered AND NOT has_delivery_timestamp AND has_quality_flag) AS flagged_null_ts
            FROM staging.stg_orders;
        """)
        total_del, del_null_ts, total_ts, flagged_null_ts = cur.fetchone()
        assert total_del == 96478
        assert del_null_ts == 8
        assert total_ts == 96476
        assert flagged_null_ts == 8
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_product_category_translation_and_fallbacks():
    """Verify English category translation and human-readable fallbacks while preserving Portuguese."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM staging.stg_products WHERE product_category_name_en IS NULL;")
        assert cur.fetchone()[0] == 0

        cur.execute(
            "SELECT COUNT(*) FROM staging.stg_products "
            "WHERE product_category_name_en = 'Uncategorized' AND product_category_name_pt IS NULL;"
        )
        assert cur.fetchone()[0] == 610

        cur.execute(
            "SELECT COUNT(*) FROM staging.stg_products "
            "WHERE product_category_name_en = 'Gaming PCs' AND product_category_name_pt = 'pc_gamer';"
        )
        assert cur.fetchone()[0] == 3

        cur.execute(
            "SELECT COUNT(*) FROM staging.stg_products "
            "WHERE product_category_name_en = 'Kitchen appliances and food processors' "
            "AND product_category_name_pt = 'portateis_cozinha_e_preparadores_de_alimentos';"
        )
        assert cur.fetchone()[0] == 10
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_numeric_and_referential_integrity():
    """Verify monetary precision, computed total_item_value, and FK integrity."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*) FROM staging.stg_order_items
            WHERE price <= 0 OR freight_value < 0 OR total_item_value <> (price + freight_value);
        """)
        assert cur.fetchone()[0] == 0

        cur.execute("""
            SELECT COUNT(*) FROM staging.stg_payments
            WHERE payment_value < 0 OR payment_installments < 0;
        """)
        assert cur.fetchone()[0] == 0

        cur.execute("""
            SELECT COUNT(*) FROM staging.stg_order_items oi
            LEFT JOIN staging.stg_orders o ON oi.order_id = o.order_id
            WHERE o.order_id IS NULL;
        """)
        assert cur.fetchone()[0] == 0
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_data_quality_issues_reconciliation():
    """Verify all 16 expected quality issue types and exact total (3,869) are recorded."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute("""
            SELECT issue_type, COUNT(*)
            FROM staging.data_quality_issues
            GROUP BY issue_type;
        """)
        actual = dict(cur.fetchall())
        assert actual == EXPECTED_QUALITY_COUNTS
        assert sum(actual.values()) == 3869
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_staging_idempotency():
    """Verify repeated execution produces identical row counts and quality issue counts."""
    ok1, counts1, issues1 = run_staging_transformation()
    ok2, counts2, issues2 = run_staging_transformation()
    assert ok1 is True and ok2 is True
    assert counts1 == counts2
    assert issues1 == issues2
    assert sum(issues2.values()) == 3869


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_staging_rollback_preserves_existing_data():
    """Verify failed staging refresh rolls back completely and preserves prior staging data."""
    conn = get_db_connection()
    baseline = {}
    with conn.cursor() as cur:
        for _, stg_tbl in RAW_TO_STAGING_MAP.items():
            cur.execute(f"SELECT COUNT(*) FROM {stg_tbl};")
            baseline[stg_tbl] = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM staging.data_quality_issues;")
        baseline["staging.data_quality_issues"] = cur.fetchone()[0]
    conn.close()

    with pytest.raises(Exception):
        run_staging_transformation(force_fail=True)

    conn = get_db_connection()
    with conn.cursor() as cur:
        for tbl, expected_cnt in baseline.items():
            cur.execute(f"SELECT COUNT(*) FROM {tbl};")
            assert cur.fetchone()[0] == expected_cnt, f"Data lost in {tbl} after rollback!"
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_persistent_pipeline_log_created_without_secrets():
    """Verify logs/pipeline.log exists, records run_id and counts, and exposes no password."""
    assert os.path.exists(LOG_PATH), "logs/pipeline.log was not created!"
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        log_text = f.read()
    assert "run_id=" in log_text
    assert "Parity verified: staging.stg_order_items = 112650 rows" in log_text
    assert "3869 total data quality issues" in log_text
    db_pw = os.getenv("DB_PASSWORD", "")
    if db_pw:
        assert db_pw not in log_text, "Database password leaked into pipeline.log!"

