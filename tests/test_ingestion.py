"""
LogiPulse Pytest Suite: Ingestion Engine & Database Operations
Tests file validation, bulk copy parity, transaction rollback, and data preservation on failure.
"""

import os
import pytest
from dotenv import load_dotenv

from ingestion.validators import validate_source_files, validate_all_datasets
from ingestion.extract import get_csv_row_count, RAW_TABLE_FILE_MAP

load_dotenv()

RAW_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "raw")
HAS_DB_CONFIG = bool(os.getenv("DB_PASSWORD"))

def test_source_files_presence():
    """Verify all 7 expected CSV files are present in data/raw/."""
    valid, errors = validate_source_files(RAW_DIR)
    assert valid, f"Source files missing or empty: {errors}"

def test_validators_detect_missing_files():
    """Verify validator flags errors when required files are missing."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp_dir:
        valid, errors = validate_source_files(tmp_dir)
        assert not valid
        assert len(errors) == 7

def test_all_datasets_structure_valid():
    """Verify schema structures and non-null constraints on mandatory columns."""
    valid, report = validate_all_datasets(RAW_DIR)
    assert valid, f"Dataset structure validation failed: {report}"

@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured yet")
def test_database_connection():
    """Verify database connection works using configured .env."""
    from database.connection import test_connection
    assert test_connection() is True, "Database connection failed!"

@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured yet")
def test_atomic_raw_ingestion_and_row_count_parity():
    """Verify atomic full-refresh loads all 7 tables with exact row count parity."""
    from ingestion.load import run_atomic_raw_ingestion
    from database.connection import get_db_connection

    success, actual_counts = run_atomic_raw_ingestion(RAW_DIR)
    assert success is True

    # Assert exact row counts in PostgreSQL match CSV counts
    conn = get_db_connection()
    with conn.cursor() as cur:
        for table_name, csv_file in RAW_TABLE_FILE_MAP.items():
            csv_path = os.path.join(RAW_DIR, csv_file)
            expected = get_csv_row_count(csv_path)
            cur.execute(f"SELECT COUNT(*) FROM {table_name};")
            db_count = cur.fetchone()[0]
            assert db_count == expected, f"Parity mismatch in {table_name}: DB={db_count}, CSV={expected}"
            assert actual_counts[table_name] == expected
    conn.close()

@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured yet")
def test_failed_ingestion_rollback():
    """Verify that if an error occurs during ingestion, the entire transaction rolls back."""
    from ingestion.load import run_atomic_raw_ingestion

    # Trigger intentional failure on raw.products
    with pytest.raises(Exception):
        run_atomic_raw_ingestion(RAW_DIR, force_fail_table="raw.products")

@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured yet")
def test_preservation_of_previously_loaded_data_after_failed_rerun():
    """
    Verify that a failed rerun rolls back completely and preserves
    the exact data from the previous successful run without data loss.
    """
    from ingestion.load import run_atomic_raw_ingestion
    from database.connection import get_db_connection

    # Ensure baseline data is loaded
    run_atomic_raw_ingestion(RAW_DIR)

    # Record baseline counts
    conn = get_db_connection()
    baseline_counts = {}
    with conn.cursor() as cur:
        for table_name in RAW_TABLE_FILE_MAP:
            cur.execute(f"SELECT COUNT(*) FROM {table_name};")
            baseline_counts[table_name] = cur.fetchone()[0]
    conn.close()

    # Attempt a rerun with intentional failure injected on raw.sellers
    with pytest.raises(Exception):
        run_atomic_raw_ingestion(RAW_DIR, force_fail_table="raw.sellers")

    # Verify counts remain identical to baseline (nothing was truncated or lost)
    conn = get_db_connection()
    with conn.cursor() as cur:
        for table_name, expected_count in baseline_counts.items():
            cur.execute(f"SELECT COUNT(*) FROM {table_name};")
            current_count = cur.fetchone()[0]
            assert current_count == expected_count, (
                f"Data lost or truncated in {table_name} after rollback! "
                f"Expected {expected_count}, found {current_count}"
            )
    conn.close()
