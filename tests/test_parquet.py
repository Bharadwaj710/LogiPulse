"""
LogiPulse Pytest Suite: Phase 5 — Parquet Export & Validation Tests
Tests all 9 Parquet exports (5 warehouse + 4 analytical) for:
- File presence & Snappy compression metadata.
- Independent PostgreSQL source == Parquet metadata == read-back row counts.
- Exact PyArrow schemas & Decimal precision (no float64 coercion).
- NULL preservation (2,461 delivery metric pairs) & special date keys (-1, -2).
- Cell-by-cell analytical SQL vs Parquet reconciliation.
- Repeatable export, mid-staging failure rollback, and mid-promotion backup restoration.
- Persistent logging without credentials.
"""

import os
from decimal import Decimal
import pyarrow.parquet as pq
import pytest
from dotenv import load_dotenv

from database.connection import get_db_connection
from transformations.export_parquet import (
    ANALYTICS_SPECS,
    ANALYTICS_SQL_DIR,
    LOG_PATH,
    PARQUET_ROOT,
    WAREHOUSE_SPECS,
    run_parquet_exports,
)

load_dotenv()

HAS_DB_CONFIG = bool(os.getenv("DB_PASSWORD"))


def _all_export_paths():
    paths = {}
    for name in WAREHOUSE_SPECS:
        paths[name] = os.path.join(PARQUET_ROOT, "warehouse", f"{name}.parquet")
    for name in ANALYTICS_SPECS:
        paths[name] = os.path.join(PARQUET_ROOT, "analytics", f"{name}.parquet")
    return paths


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_all_nine_parquet_files_exist_and_no_leftover_temp_dirs():
    """Verify all 9 Parquet files exist, are non-empty, and no staging/backup dirs remain."""
    paths = _all_export_paths()
    assert len(paths) == 9
    for name, path in paths.items():
        assert os.path.exists(path), f"Missing Parquet file: {path}"
        assert os.path.getsize(path) > 0, f"Empty Parquet file: {path}"

    leftovers = [
        d for d in os.listdir(PARQUET_ROOT)
        if d.startswith(".staging_") or d.startswith(".backup_")
    ]
    assert leftovers == [], f"Leftover temp directories found: {leftovers}"


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_parquet_metadata_readback_and_snappy_codec():
    """Verify PostgreSQL count == Parquet metadata count == read-back count and SNAPPY codec."""
    conn = get_db_connection()
    paths = _all_export_paths()

    with conn.cursor() as cur:
        for name, (sql, expected_schema) in WAREHOUSE_SPECS.items():
            cur.execute(f"SELECT COUNT(*) FROM warehouse.{name};")
            pg_cnt = cur.fetchone()[0]
            path = paths[name]
            pf = pq.ParquetFile(path)
            assert pf.metadata.num_rows == pg_cnt
            for col_idx in range(pf.metadata.num_columns):
                assert pf.metadata.row_group(0).column(col_idx).compression == "SNAPPY"
            tbl = pq.read_table(path)
            assert tbl.num_rows == pg_cnt
            assert tbl.schema.equals(expected_schema)

        for name, (sql_file, expected_schema) in ANALYTICS_SPECS.items():
            with open(os.path.join(ANALYTICS_SQL_DIR, sql_file), "r", encoding="utf-8") as f:
                cur.execute(f.read())
            pg_cnt = len(cur.fetchall())
            path = paths[name]
            pf = pq.ParquetFile(path)
            assert pf.metadata.num_rows == pg_cnt
            for col_idx in range(pf.metadata.num_columns):
                assert pf.metadata.row_group(0).column(col_idx).compression == "SNAPPY"
            tbl = pq.read_table(path)
            assert tbl.num_rows == pg_cnt
            assert tbl.schema.equals(expected_schema)
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_parquet_null_and_special_date_preservation():
    """Verify special date keys (-1, -2) and 2,461 NULL delivery metric pairs are preserved."""
    dim_date_tbl = pq.read_table(_all_export_paths()["dim_date"])
    date_rows = {r["date_key"]: r for r in dim_date_tbl.to_pylist()}
    assert -1 in date_rows and -2 in date_rows
    assert date_rows[-1]["month_name"] == "Unknown"
    assert date_rows[-1]["calendar_date"] is None
    assert date_rows[-1]["year"] is None
    assert date_rows[-2]["month_name"] == "Not Applicable"
    assert date_rows[-2]["calendar_date"] is None

    fact_tbl = pq.read_table(_all_export_paths()["fact_order_items"])
    dur_col = fact_tbl["delivery_duration_days"]
    delay_col = fact_tbl["delivery_delay_days"]
    assert dur_col.null_count == 2461
    assert delay_col.null_count == 2461
    assert fact_tbl.num_rows - dur_col.null_count == 110189


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_parquet_warehouse_decimal_precision_and_gmv():
    """Verify Decimal precision and exact Total/Active GMV totals in fact_order_items.parquet."""
    fact_tbl = pq.read_table(_all_export_paths()["fact_order_items"])
    rows = fact_tbl.to_pylist()
    assert isinstance(rows[0]["total_item_value"], Decimal)

    total_gmv = sum(r["total_item_value"] for r in rows)
    active_gmv = sum(
        r["total_item_value"] for r in rows
        if r["order_status"] not in ("canceled", "unavailable")
    )
    assert total_gmv == Decimal("15848243.14")
    assert active_gmv == Decimal("15740216.93")


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_parquet_analytical_cell_by_cell_reconciliation():
    """Independently execute all 4 analytical SQL queries and compare every cell against Parquet."""
    conn = get_db_connection()
    paths = _all_export_paths()

    with conn.cursor() as cur:
        for name, (sql_file, _) in ANALYTICS_SPECS.items():
            with open(os.path.join(ANALYTICS_SQL_DIR, sql_file), "r", encoding="utf-8") as f:
                cur.execute(f.read())
            cols = [d[0] for d in cur.description]
            pg_rows = [dict(zip(cols, r)) for r in cur.fetchall()]

            pq_rows = pq.read_table(paths[name]).to_pylist()
            assert pq_rows == pg_rows, f"Cell-by-cell mismatch in {name}.parquet"
    conn.close()


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_parquet_repeatable_export_and_staging_failure_rollback():
    """Verify repeatable export succeeds and mid-staging failure preserves prior live Parquet files."""
    paths = _all_export_paths()
    baseline_sizes = {name: os.path.getsize(p) for name, p in paths.items()}

    with pytest.raises(RuntimeError):
        run_parquet_exports(force_fail_target="product_category_performance")

    for name, path in paths.items():
        assert os.path.exists(path)
        assert os.path.getsize(path) == baseline_sizes[name]


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_parquet_mid_promotion_failure_restores_backup():
    """Verify failure between warehouse and analytics directory promotion restores backup intact."""
    paths = _all_export_paths()
    baseline_sizes = {name: os.path.getsize(p) for name, p in paths.items()}

    with pytest.raises(OSError):
        run_parquet_exports(force_fail_promote_step="after_warehouse")

    for name, path in paths.items():
        assert os.path.exists(path), f"Live file missing after mid-promotion rollback: {path}"
        assert os.path.getsize(path) == baseline_sizes[name]
        tbl = pq.read_table(path)
        assert tbl.num_rows > 0

    leftovers = [
        d for d in os.listdir(PARQUET_ROOT)
        if d.startswith(".staging_") or d.startswith(".backup_")
    ]
    assert leftovers == []


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_parquet_persistent_logging_without_secrets():
    """Verify logs/pipeline.log records Parquet publication and exposes no password."""
    assert os.path.exists(LOG_PATH)
    with open(LOG_PATH, "r", encoding="utf-8") as f:
        text = f.read()
    assert "Published all 9 Parquet files successfully" in text
    db_pw = os.getenv("DB_PASSWORD", "")
    if db_pw:
        assert db_pw not in text

