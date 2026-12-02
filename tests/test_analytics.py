"""
LogiPulse Pytest Suite: Phase 4 — Analytical SQL Validation & Reconciliation
Executes all four analytical SQL modules against PostgreSQL and verifies:
- Continuous 25-month calendar series, zero-active-order month (2016-11), LAG(), partial months.
- Total, Active-order, and Delivered GMV + order-count reconciliation.
- Regional delivery SLA aggregation at distinct order_id grain (96,470 delivered orders, 27 states).
- Repeat customer segmentation over customer_unique_id (94,983 buyers, 98,199 active orders).
- Product category GMV & volume reconciliation including fallback categories (74 categories).
- Persistent execution logging to logs/pipeline.log without credentials.
"""

import os
import uuid
import logging
from decimal import Decimal
import pytest
from dotenv import load_dotenv

from database.connection import get_db_connection

load_dotenv()

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SQL_DIR = os.path.join(BASE_DIR, "sql", "analytics")
LOG_PATH = os.path.join(BASE_DIR, "logs", "pipeline.log")
HAS_DB_CONFIG = bool(os.getenv("DB_PASSWORD"))


def _run_sql_file(filename: str):
    path = os.path.join(SQL_DIR, filename)
    with open(path, "r", encoding="utf-8") as f:
        sql = f.read()
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute(sql)
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.close()
    return rows


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_gmv_and_order_count_baseline_reconciliation():
    """Verify Total, Active-order, and Delivered GMV plus itemless order reconciliation."""
    conn = get_db_connection()
    with conn.cursor() as cur:
        cur.execute("""
            SELECT
                COUNT(*) AS total_items,
                COUNT(DISTINCT order_id) AS total_fact_orders,
                COUNT(DISTINCT order_id) FILTER (WHERE order_status NOT IN ('canceled', 'unavailable')) AS active_orders,
                COUNT(DISTINCT order_id) FILTER (WHERE is_delivered) AS delivered_orders,
                ROUND(SUM(total_item_value)::NUMERIC, 2) AS total_gmv,
                ROUND(SUM(total_item_value) FILTER (WHERE order_status NOT IN ('canceled', 'unavailable'))::NUMERIC, 2) AS active_gmv,
                ROUND(SUM(total_item_value) FILTER (WHERE is_delivered)::NUMERIC, 2) AS delivered_gmv
            FROM warehouse.fact_order_items;
        """)
        row = cur.fetchone()
        assert row == (
            112650,
            98666,
            98199,
            96478,
            Decimal("15848243.14"),
            Decimal("15740216.93"),
            Decimal("15424463.65"),
        )
        cur.execute("SELECT COUNT(*) FROM staging.stg_orders;")
        stg_orders = cur.fetchone()[0]
        assert stg_orders - row[1] == 775  # 775 itemless orders absent from fact_order_items
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_monthly_revenue_continuous_series_and_lag():
    """Verify continuous 25-month series, 2016-11 zero active-order month, LAG(), and partial months."""
    rows = _run_sql_file("01_monthly_revenue_trends.sql")
    assert len(rows) == 25

    by_ym = {r["year_month"]: r for r in rows}
    assert by_ym["2016-09"]["month_coverage_status"] == "Partial First Month"
    assert by_ym["2018-09"]["month_coverage_status"] == "Partial Last Month"

    nov_2016 = by_ym["2016-11"]
    assert nov_2016["month_coverage_status"] == "Zero Active-Order Month"
    assert nov_2016["is_zero_active_order_month"] is True
    assert nov_2016["order_count"] == 0
    assert nov_2016["active_order_gmv"] == Decimal("0.00")

    dec_2016 = by_ym["2016-12"]
    assert dec_2016["prev_month_gmv"] == Decimal("0.00")
    assert dec_2016["mom_growth_pct"] is None

    assert sum(r["order_count"] for r in rows) == 98199
    assert sum(r["item_count"] for r in rows) == 112101
    assert sum(r["active_order_gmv"] for r in rows) == Decimal("15740216.93")
    assert rows[-1]["cumulative_gmv"] == Decimal("15740216.93")


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_regional_delivery_distinct_order_reconciliation():
    """Verify 27 states sum to 96,470 distinct delivered orders without item-level double counting."""
    rows = _run_sql_file("02_regional_delivery_performance.sql")
    assert len(rows) == 27
    assert sum(r["delivered_orders"] for r in rows) == 96470
    for r in rows:
        assert r["late_orders"] + r["on_time_orders"] == r["delivered_orders"]

    by_state = {r["customer_state"]: r for r in rows}
    assert by_state["RR"]["slowest_rank"] == 1
    assert by_state["AL"]["late_rate_row_num"] == 1
    assert by_state["SP"]["slowest_rank"] == 27


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_repeat_customer_segment_reconciliation():
    """Verify buyer segments over customer_unique_id reconcile to 98,199 orders and 15,740,216.93 GMV."""
    rows = _run_sql_file("03_repeat_customer_analysis.sql")
    assert len(rows) == 3
    assert sum(r["unique_buyers"] for r in rows) == 94983
    assert sum(r["total_orders"] for r in rows) == 98199
    assert sum(r["segment_active_gmv"] for r in rows) == Decimal("15740216.93")


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_product_category_performance_reconciliation():
    """Verify all 74 categories (including fallbacks) reconcile to 112,101 items and 15,740,216.93 GMV."""
    rows = _run_sql_file("04_product_category_performance.sql")
    assert len(rows) == 74
    assert sum(r["item_count"] for r in rows) == 112101
    assert sum(r["active_order_gmv"] for r in rows) == Decimal("15740216.93")
    assert rows[-1]["cumulative_gmv"] == Decimal("15740216.93")

    cats = {r["product_category_name_en"] for r in rows}
    assert {"Uncategorized", "Gaming PCs", "Kitchen appliances and food processors"}.issubset(cats)


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_analytics_execution_logged():
    """Record Phase 4 analytical execution summary in logs/pipeline.log without credentials."""
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    log = logging.getLogger("logipulse.analytics")
    log.setLevel(logging.INFO)
    if not log.handlers:
        fh = logging.FileHandler(LOG_PATH, mode="a", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        log.addHandler(fh)

    run_id = str(uuid.uuid4())[:8]
    log.info(
        "[run_id=%s] Phase 4 analytical SQL validated: 25 months, 27 states (96,470 orders), "
        "3 buyer segments (94,983 buyers), 74 categories (15,740,216.93 active-order GMV).",
        run_id,
    )
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        text = f.read()
    assert "Phase 4 analytical SQL validated" in text
    db_pw = os.getenv("DB_PASSWORD", "")
    if db_pw:
        assert db_pw not in text

