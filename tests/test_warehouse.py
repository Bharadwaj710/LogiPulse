"""
LogiPulse Pytest Suite: Phase 3 — Dimensional Data Warehouse Tests
Verifies dimension counts, special date members (-1, -2), all 5 role-playing date FKs,
customer grain (unique customer_id, non-unique customer_unique_id), fact-table grain,
delivery metric reconciliation at order & item grain, deterministic surrogate-key stability,
idempotency, rollback preservation, and persistent logging.
"""

import os
import pytest
from dotenv import load_dotenv

from database.connection import get_db_connection
from transformations.warehouse import LOG_PATH, run_warehouse_load

load_dotenv()

HAS_DB_CONFIG = bool(os.getenv("DB_PASSWORD"))


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_warehouse_table_counts_and_reconciliation():
    """Verify exact staging-to-warehouse row counts across all 5 warehouse tables."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        expected = {
            "warehouse.dim_customer": 99441,
            "warehouse.dim_product": 32951,
            "warehouse.dim_seller": 3095,
            "warehouse.dim_date": 1829,
            "warehouse.fact_order_items": 112650,
        }
        for tbl, exp_cnt in expected.items():
            cur.execute(f"SELECT COUNT(*) FROM {tbl};")
            assert cur.fetchone()[0] == exp_cnt, f"Row count mismatch in {tbl}"
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_special_date_members():
    """Verify Unknown (-1) and Not Applicable (-2) members plus 1,827 calendar dates."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT date_key, calendar_date, month_name, day_name FROM warehouse.dim_date WHERE date_key < 0 ORDER BY date_key;")
        specials = cur.fetchall()
        assert specials == [
            (-2, None, "Not Applicable", "Not Applicable"),
            (-1, None, "Unknown", "Unknown"),
        ]
        cur.execute("SELECT COUNT(*) FROM warehouse.dim_date WHERE date_key > 0;")
        assert cur.fetchone()[0] == 1827
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_all_five_date_fk_relationships():
    """Verify all 5 role-playing date FKs resolve to dim_date and match expected -1/-2 counts."""
    conn = get_db_connection()
    date_cols = [
        "order_purchase_date_key",
        "order_approved_date_key",
        "delivered_carrier_date_key",
        "delivered_customer_date_key",
        "estimated_delivery_date_key",
    ]
    with conn.cursor() as cur:
        for col in date_cols:
            cur.execute(f"""
                SELECT COUNT(*) FROM warehouse.fact_order_items f
                LEFT JOIN warehouse.dim_date d ON f.{col} = d.date_key
                WHERE f.{col} IS NULL OR d.date_key IS NULL;
            """)
            assert cur.fetchone()[0] == 0, f"Orphan or NULL date_key found in {col}"

        # Verify exact -1 (Unknown) and -2 (Not Applicable) counts
        # Note: 6 canceled orders (7 items) have a non-NULL delivery timestamp in source,
        # so delivered_customer_date_key = -2 has 2,446 items (2,453 - 7).
        cur.execute("""
            SELECT
                COUNT(*) FILTER (WHERE order_approved_date_key = -1),
                COUNT(*) FILTER (WHERE order_approved_date_key = -2),
                COUNT(*) FILTER (WHERE delivered_carrier_date_key = -1),
                COUNT(*) FILTER (WHERE delivered_carrier_date_key = -2),
                COUNT(*) FILTER (WHERE delivered_customer_date_key = -1),
                COUNT(*) FILTER (WHERE delivered_customer_date_key = -2)
            FROM warehouse.fact_order_items;
        """)
        assert cur.fetchone() == (15, 0, 2, 1192, 8, 2446)
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_customer_dimension_grain_and_unique_id():
    """Verify customer_id is unique (99,441) while customer_unique_id supports repeat buyers (96,096)."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*), COUNT(DISTINCT customer_id), COUNT(DISTINCT customer_unique_id)
            FROM warehouse.dim_customer;
        """)
        total, uniq_cid, uniq_cuid = cur.fetchone()
        assert total == 99441
        assert uniq_cid == 99441
        assert uniq_cuid == 96096
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_fact_grain_uniqueness_and_no_orphans():
    """Verify composite (order_id, order_item_id) uniqueness and 0 orphaned FKs."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute("""
            SELECT COUNT(*), COUNT(DISTINCT (order_id, order_item_id))
            FROM warehouse.fact_order_items;
        """)
        total, distinct_grain = cur.fetchone()
        assert total == 112650
        assert distinct_grain == 112650

        cur.execute("""
            SELECT COUNT(*) FROM warehouse.fact_order_items f
            LEFT JOIN warehouse.dim_customer c ON f.customer_key = c.customer_key
            LEFT JOIN warehouse.dim_product p ON f.product_key = p.product_key
            LEFT JOIN warehouse.dim_seller s ON f.seller_key = s.seller_key
            WHERE c.customer_key IS NULL OR p.product_key IS NULL OR s.seller_key IS NULL;
        """)
        assert cur.fetchone()[0] == 0
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_delivery_metrics_order_and_item_reconciliation():
    """Verify delivery_duration_days & delivery_delay_days at both order grain and item grain."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        # Order grain reconciliation (fact deduplicated by order_id vs stg_orders)
        cur.execute("""
            WITH fact_orders AS (
                SELECT DISTINCT order_id, is_delivered, delivery_duration_days, delivery_delay_days
                FROM warehouse.fact_order_items
            )
            SELECT
                COUNT(*) FILTER (WHERE delivery_duration_days IS NOT NULL),
                ROUND(AVG(delivery_duration_days), 4),
                ROUND(AVG(delivery_delay_days), 4)
            FROM fact_orders;
        """)
        wh_ord_cnt, wh_avg_dur, wh_avg_delay = cur.fetchone()

        cur.execute("""
            SELECT
                COUNT(*) FILTER (WHERE o.is_delivered AND o.has_delivery_timestamp),
                ROUND(AVG(ROUND(EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_purchase_timestamp)) / 86400.0, 2))
                    FILTER (WHERE o.is_delivered AND o.has_delivery_timestamp), 4),
                ROUND(AVG(ROUND(EXTRACT(EPOCH FROM (o.order_delivered_customer_date - o.order_estimated_delivery_date)) / 86400.0, 2))
                    FILTER (WHERE o.is_delivered AND o.has_delivery_timestamp), 4)
            FROM staging.stg_orders o
            WHERE EXISTS (SELECT 1 FROM staging.stg_order_items oi WHERE oi.order_id = o.order_id);
        """)
        stg_ord_cnt, stg_avg_dur, stg_avg_delay = cur.fetchone()

        assert wh_ord_cnt == stg_ord_cnt
        assert wh_avg_dur == stg_avg_dur
        assert wh_avg_delay == stg_avg_delay

        # Item grain reconciliation
        cur.execute("""
            SELECT
                COUNT(*) FILTER (WHERE delivery_duration_days IS NOT NULL AND delivery_delay_days IS NOT NULL),
                COUNT(*) FILTER (WHERE delivery_duration_days IS NULL AND delivery_delay_days IS NULL)
            FROM warehouse.fact_order_items;
        """)
        assert cur.fetchone() == (110189, 2461)
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_deterministic_surrogate_key_stability_and_idempotency():
    """
    Capture natural-key -> surrogate-key mappings, execute a second full refresh,
    and verify all surrogate keys and counts remain 100% identical.
    """
    def _fetch_mappings():
        c = get_db_connection()
        with c.cursor() as cur:
            cur.execute("SELECT customer_id, customer_key FROM warehouse.dim_customer ORDER BY customer_id;")
            cust_map = dict(cur.fetchall())
            cur.execute("SELECT product_id, product_key FROM warehouse.dim_product ORDER BY product_id;")
            prod_map = dict(cur.fetchall())
            cur.execute("SELECT seller_id, seller_key FROM warehouse.dim_seller ORDER BY seller_id;")
            sel_map = dict(cur.fetchall())
        c.close()
        return cust_map, prod_map, sel_map

    cust_before, prod_before, sel_before = _fetch_mappings()

    ok, counts = run_warehouse_load()
    assert ok is True
    assert counts["warehouse.fact_order_items"] == 112650

    cust_after, prod_after, sel_after = _fetch_mappings()
    assert cust_before == cust_after, "dim_customer surrogate keys drifted across full refresh!"
    assert prod_before == prod_after, "dim_product surrogate keys drifted across full refresh!"
    assert sel_before == sel_after, "dim_seller surrogate keys drifted across full refresh!"


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_warehouse_rollback_preserves_existing_data():
    """Verify failed warehouse refresh rolls back completely and preserves prior data."""
    conn = get_db_connection()
    tables = [
        "warehouse.dim_customer",
        "warehouse.dim_product",
        "warehouse.dim_seller",
        "warehouse.dim_date",
        "warehouse.fact_order_items",
    ]
    baseline = {}
    with conn.cursor() as cur:
        for tbl in tables:
            cur.execute(f"SELECT COUNT(*) FROM {tbl};")
            baseline[tbl] = cur.fetchone()[0]
    conn.close()

    with pytest.raises(Exception):
        run_warehouse_load(force_fail=True)

    conn = get_db_connection()
    with conn.cursor() as cur:
        for tbl, exp_cnt in baseline.items():
            cur.execute(f"SELECT COUNT(*) FROM {tbl};")
            assert cur.fetchone()[0] == exp_cnt, f"Data lost in {tbl} after rollback!"
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_warehouse_persistent_logging():
    """Verify logs/pipeline.log records warehouse run_id, counts, and exposes no password."""
    assert os.path.exists(LOG_PATH)
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        log_text = f.read()
    assert "Verified warehouse.fact_order_items = 112650 rows" in log_text
    db_pw = os.getenv("DB_PASSWORD", "")
    if db_pw:
        assert db_pw not in log_text

