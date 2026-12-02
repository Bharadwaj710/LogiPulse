"""
LogiPulse Pytest Suite: Phase 7 — End-to-End Orchestrator (main.py) Tests
Tests configuration validation, read-only preflight safety, database failure handling,
stage ordering, failure propagation, --skip-ingest behavior, and logging without secrets.
"""

import os
import pytest
from dotenv import load_dotenv

import main as orchestrator

load_dotenv()
HAS_DB_CONFIG = bool(os.getenv("DB_PASSWORD"))


def test_config_validation_missing_password(monkeypatch):
    """Verify missing DB_PASSWORD fails configuration validation and returns exit code 1."""
    monkeypatch.setenv("DB_PASSWORD", "")
    with pytest.raises(ValueError, match="Missing required database configuration"):
        orchestrator.validate_environment()
    assert orchestrator.main(["--stage", "preflight"]) == 1


def test_preflight_is_strictly_read_only(monkeypatch):
    """Verify --stage preflight never invokes ingest, profile, clean, warehouse, or export."""
    called = []
    monkeypatch.setattr(orchestrator, "test_connection", lambda: True)
    monkeypatch.setattr(orchestrator, "run_atomic_raw_ingestion", lambda *a, **kw: called.append("ingest"))
    monkeypatch.setattr(orchestrator, "profile_all", lambda *a, **kw: called.append("profile"))
    monkeypatch.setattr(orchestrator, "run_staging_transformation", lambda *a, **kw: called.append("clean"))
    monkeypatch.setattr(orchestrator, "run_warehouse_load", lambda *a, **kw: called.append("warehouse"))
    monkeypatch.setattr(orchestrator, "run_parquet_exports", lambda *a, **kw: called.append("export"))

    exit_code = orchestrator.main(["--stage", "preflight"])
    assert exit_code == 0
    assert called == []


def test_db_connectivity_failure_stops_downstream(monkeypatch):
    """Verify database connectivity failure aborts immediately before downstream stages."""
    called = []
    monkeypatch.setattr(orchestrator, "test_connection", lambda: False)
    monkeypatch.setattr(orchestrator, "run_atomic_raw_ingestion", lambda *a, **kw: called.append("ingest"))
    monkeypatch.setattr(orchestrator, "run_staging_transformation", lambda *a, **kw: called.append("clean"))

    assert orchestrator.main(["--stage", "all"]) == 1
    assert called == []


def test_stage_ordering_and_failure_propagation(monkeypatch):
    """Verify exact 7-stage order and immediate halt when an intermediate stage fails."""
    order = []
    monkeypatch.setattr(orchestrator, "test_connection", lambda: (order.append("preflight"), True)[1])
    monkeypatch.setattr(orchestrator, "run_atomic_raw_ingestion", lambda *a, **kw: order.append("ingest"))
    monkeypatch.setattr(orchestrator, "profile_all", lambda *a, **kw: order.append("profile"))
    monkeypatch.setattr(orchestrator, "run_staging_transformation", lambda *a, **kw: order.append("clean"))
    monkeypatch.setattr(orchestrator, "run_warehouse_load", lambda *a, **kw: order.append("warehouse"))
    monkeypatch.setattr(orchestrator, "run_analytics_validation", lambda *a, **kw: order.append("analytics"))
    monkeypatch.setattr(orchestrator, "run_parquet_exports", lambda *a, **kw: order.append("export"))

    summary = orchestrator.run_pipeline(stage="all")
    assert order == ["preflight", "ingest", "profile", "clean", "warehouse", "analytics", "export"]
    assert all(s["status"] == "PASS" for s in summary)

    # Inject failure in 'clean' and confirm downstream stages do not execute
    order.clear()
    def _fail_clean(*a, **kw):
        order.append("clean")
        raise RuntimeError("Simulated clean failure")

    monkeypatch.setattr(orchestrator, "run_staging_transformation", _fail_clean)
    assert orchestrator.main(["--stage", "all"]) == 1
    assert order == ["preflight", "ingest", "profile", "clean"]


def test_skip_ingest_flag(monkeypatch):
    """Verify --skip-ingest marks ingest SKIPPED while executing all remaining stages."""
    order = []
    monkeypatch.setattr(orchestrator, "test_connection", lambda: (order.append("preflight"), True)[1])
    monkeypatch.setattr(orchestrator, "run_atomic_raw_ingestion", lambda *a, **kw: order.append("ingest"))
    monkeypatch.setattr(orchestrator, "profile_all", lambda *a, **kw: order.append("profile"))
    monkeypatch.setattr(orchestrator, "run_staging_transformation", lambda *a, **kw: order.append("clean"))
    monkeypatch.setattr(orchestrator, "run_warehouse_load", lambda *a, **kw: order.append("warehouse"))
    monkeypatch.setattr(orchestrator, "run_analytics_validation", lambda *a, **kw: order.append("analytics"))
    monkeypatch.setattr(orchestrator, "run_parquet_exports", lambda *a, **kw: order.append("export"))

    summary = orchestrator.run_pipeline(stage="all", skip_ingest=True)
    assert order == ["preflight", "profile", "clean", "warehouse", "analytics", "export"]
    ingest_entry = next(s for s in summary if s["stage"] == "ingest")
    assert ingest_entry["status"] == "SKIPPED"


@pytest.mark.skipif(not HAS_DB_CONFIG, reason="Local PostgreSQL .env not configured")
def test_preflight_live_and_logging_without_secrets():
    """Verify live preflight passes and logs to logs/pipeline.log without exposing DB_PASSWORD."""
    assert orchestrator.main(["--stage", "preflight"]) == 0
    with open(orchestrator.LOG_PATH, "r", encoding="utf-8") as f:
        text = f.read()
    assert "Stage 'preflight' PASSED" in text
    db_pw = os.getenv("DB_PASSWORD", "")
    if db_pw:
        assert db_pw not in text

