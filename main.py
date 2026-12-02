"""
LogiPulse End-to-End Pipeline Orchestrator
Coordinates preflight validation, raw ingestion, profiling, staging cleaning,
dimensional warehouse loading, analytical SQL validation, and Parquet export.
Reuses existing phase modules without duplicating business logic.
"""

import os
import sys
import time
import uuid
import logging
import argparse
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from database.connection import get_db_config, get_db_connection, get_masked_url, test_connection
from ingestion.load import run_atomic_raw_ingestion
from scripts.profile_datasets import profile_all
from transformations.clean import run_staging_transformation
from transformations.warehouse import run_warehouse_load
from transformations.export_parquet import run_parquet_exports

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_PATH = os.path.join(BASE_DIR, "logs", "pipeline.log")
ANALYTICS_DIR = os.path.join(BASE_DIR, "sql", "analytics")


def configure_main_logger() -> logging.Logger:
    """Configure unified logging to logs/pipeline.log and stdout."""
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    if not root_logger.handlers:
        fh = logging.FileHandler(LOG_PATH, mode="a", encoding="utf-8")
        fh.setFormatter(fmt)
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        root_logger.addHandler(fh)
        root_logger.addHandler(sh)

    return logging.getLogger("logipulse.main")


def validate_environment(require_raw_dir: bool = False) -> Tuple[str, Dict[str, str]]:
    """Validate required environment configuration without exposing secrets."""
    cfg = get_db_config()
    missing = [k for k in ("host", "port", "dbname", "user", "password") if not cfg.get(k)]
    if missing:
        raise ValueError(f"Missing required database configuration fields: {missing}")

    raw_dir = os.path.join(BASE_DIR, os.getenv("DATA_DIR", "data/raw"))
    if require_raw_dir and not os.path.isdir(raw_dir):
        raise FileNotFoundError(f"Raw data directory not found: {raw_dir}")

    return raw_dir, cfg


def run_preflight(raw_dir: str) -> bool:
    """Read-only configuration and PostgreSQL connectivity check."""
    validate_environment(require_raw_dir=False)
    if not test_connection():
        raise ConnectionError(f"PostgreSQL connectivity check failed for {get_masked_url()}")
    return True


def run_analytics_validation() -> Dict[str, int]:
    """Execute all 4 analytical SQL modules and verify reconciliation."""
    sql_files = [
        "01_monthly_revenue_trends.sql",
        "02_regional_delivery_performance.sql",
        "03_repeat_customer_analysis.sql",
        "04_product_category_performance.sql",
    ]
    counts: Dict[str, int] = {}
    conn = get_db_connection()
    try:
        with conn.cursor() as cur:
            for fn in sql_files:
                path = os.path.join(ANALYTICS_DIR, fn)
                with open(path, "r", encoding="utf-8") as f:
                    cur.execute(f.read())
                rows = cur.fetchall()
                if not rows:
                    raise ValueError(f"Analytical query {fn} returned 0 rows")
                counts[fn] = len(rows)

                if fn == "01_monthly_revenue_trends.sql":
                    gmv = sum(r[10] for r in rows)
                    if gmv != Decimal("15740216.93"):
                        raise ValueError(f"Monthly GMV reconciliation failed: {gmv}")
                elif fn == "02_regional_delivery_performance.sql":
                    deliv = sum(r[1] for r in rows)
                    if deliv != 96470:
                        raise ValueError(f"Regional delivered orders reconciliation failed: {deliv}")
    finally:
        conn.close()
    return counts


def run_pipeline(stage: str = "all", skip_ingest: bool = False) -> List[Dict[str, object]]:
    """
    Execute the full LogiPulse pipeline or a single stage.
    Stops immediately on any stage failure and propagates the exception.
    """
    log = configure_main_logger()
    run_id = str(uuid.uuid4())[:8]
    overall_start = time.perf_counter()

    raw_dir, _ = validate_environment(require_raw_dir=(stage in ("all", "ingest", "profile") and not skip_ingest))
    log.info("[run_id=%s] Starting LogiPulse pipeline (stage=%s, target=%s)", run_id, stage, get_masked_url())

    summary: List[Dict[str, object]] = []

    def _exec_stage(name: str, fn, *args, **kwargs):
        st = time.perf_counter()
        log.info("[run_id=%s] >>> Stage '%s' started.", run_id, name)
        try:
            res = fn(*args, **kwargs)
            dur = round(time.perf_counter() - st, 3)
            summary.append({"stage": name, "status": "PASS", "duration_s": dur})
            log.info("[run_id=%s] <<< Stage '%s' PASSED in %.3fs.", run_id, name, dur)
            return res
        except Exception as exc:
            dur = round(time.perf_counter() - st, 3)
            summary.append({"stage": name, "status": "FAIL", "duration_s": dur, "error": str(exc)})
            log.error("[run_id=%s] <<< Stage '%s' FAILED after %.3fs: %s", run_id, name, dur, exc)
            raise

    stages_to_run = (
        ["preflight", "ingest", "profile", "clean", "warehouse", "analytics", "export"]
        if stage == "all"
        else [stage]
    )

    for s in stages_to_run:
        if s == "preflight":
            _exec_stage("preflight", run_preflight, raw_dir)
        elif s == "ingest":
            if skip_ingest:
                summary.append({"stage": "ingest", "status": "SKIPPED", "duration_s": 0.0})
                log.info("[run_id=%s] --- Stage 'ingest' SKIPPED (--skip-ingest).", run_id)
            else:
                _exec_stage("ingest", run_atomic_raw_ingestion, raw_dir)
        elif s == "profile":
            _exec_stage("profile", profile_all)
        elif s == "clean":
            _exec_stage("clean", run_staging_transformation)
        elif s == "warehouse":
            _exec_stage("warehouse", run_warehouse_load)
        elif s == "analytics":
            _exec_stage("analytics", run_analytics_validation)
        elif s == "export":
            _exec_stage("export", run_parquet_exports)
        else:
            raise ValueError(f"Unknown stage: {s}")

    total_dur = round(time.perf_counter() - overall_start, 3)
    log.info("[run_id=%s] Pipeline completed successfully in %.3fs.", run_id, total_dur)
    return summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="LogiPulse End-to-End Data Engineering Pipeline")
    parser.add_argument(
        "--stage",
        default="all",
        choices=["all", "preflight", "ingest", "profile", "clean", "warehouse", "analytics", "export"],
        help="Pipeline stage to execute (default: all)",
    )
    parser.add_argument(
        "--skip-ingest",
        action="store_true",
        help="Skip raw CSV ingestion when running --stage all",
    )
    args = parser.parse_args(argv)

    try:
        results = run_pipeline(stage=args.stage, skip_ingest=args.skip_ingest)
        print("\n" + "=" * 60)
        print("LOGIPULSE PIPELINE EXECUTION SUMMARY")
        print("=" * 60)
        for item in results:
            print(f"  {item['stage']:<15} {item['status']:<8} ({item['duration_s']:.3f}s)")
        print("=" * 60)
        return 0
    except Exception as exc:
        print(f"\nPIPELINE EXECUTION FAILED: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

