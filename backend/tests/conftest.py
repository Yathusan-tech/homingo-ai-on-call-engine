"""Shared pytest fixtures for isolated FastAPI + SQLite backend testing."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.config import BackendConfig, DetectionRuleConfig
from backend.app.main import create_app
from backend.app.monitoring.metrics import SyntheticMonitoringCollector
from backend.app.services.monitoring_service import MonitoringService


@pytest.fixture()
def sqlite_db_url(tmp_path: Path) -> str:
    """Provides a temporary file-backed SQLite URL per test."""
    db_file = tmp_path / "test_oncall.db"
    return f"sqlite:///{db_file.as_posix()}"


@pytest.fixture()
def test_client(sqlite_db_url: str) -> Generator[TestClient, None, None]:
    """Creates an isolated FastAPI TestClient backed by a temporary SQLite database."""
    rules = DetectionRuleConfig(
        error_rate_threshold=0.10,
        critical_error_rate_threshold=0.50,
        response_time_ms_threshold=1500.0,
        high_response_time_ms_threshold=3000.0,
        cpu_usage_threshold=90.0,
        memory_usage_threshold=90.0,
    )
    config = BackendConfig(
        database_url=sqlite_db_url,
        detection_rules=rules,
    )
    monitoring_service = MonitoringService(
        collector=SyntheticMonitoringCollector(),
        rules=rules,
    )
    app = create_app(config=config, monitoring_service=monitoring_service)
    with TestClient(app) as client:
        yield client
