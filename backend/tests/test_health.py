"""Tests for application startup, CORS, Swagger docs, signal diagnostics, and health endpoints."""

from __future__ import annotations

import signal

import pytest
import uvicorn
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.runtime_diagnostics import install_uvicorn_signal_diagnostics


class TestAppStartupAndHealth:
    """Covers startup metadata, OpenAPI/Swagger routes, CORS, and health endpoints."""

    def test_application_metadata_and_swagger_docs(self, test_client: TestClient) -> None:
        docs_resp = test_client.get("/docs")
        assert docs_resp.status_code == 200
        assert "swagger-ui" in docs_resp.text.lower()

        openapi_resp = test_client.get("/openapi.json")
        assert openapi_resp.status_code == 200
        schema = openapi_resp.json()
        assert schema["info"]["title"] == "AI On-Call Engineer Backend API"
        assert schema["info"]["version"] == "0.2.0"

    def test_root_health_endpoint(self, test_client: TestClient) -> None:
        resp = test_client.get("/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "healthy"
        assert body["database"] == "connected"
        assert body["ai_engine_ready"] is True
        assert body["monitoring_mode"] == "synthetic"
        assert "timestamp" in body

    def test_versioned_api_v1_health_endpoint(self, test_client: TestClient) -> None:
        resp = test_client.get("/api/v1/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "healthy"
        assert body["database"] == "connected"
        assert body["version"] == "0.2.0"

    @pytest.mark.parametrize("path", ["/health", "/api/v1/health"])
    def test_health_reports_degraded_when_database_query_fails(
        self,
        test_client: TestClient,
        monkeypatch: pytest.MonkeyPatch,
        path: str,
    ) -> None:
        def fail_database_query(
            session: Session,
            statement: object,
            *args: object,
            **kwargs: object,
        ) -> None:
            raise OperationalError(
                "SELECT 1",
                {},
                RuntimeError("simulated database connection failure"),
            )

        monkeypatch.setattr(Session, "execute", fail_database_query)

        response = test_client.get(path)

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "degraded"
        assert body["database"] == "error"
        assert body["ai_engine_ready"] is True
        assert body["monitoring_mode"] == "synthetic"
        assert "timestamp" in body

    def test_cors_preflight_allows_local_frontend_origin(self, test_client: TestClient) -> None:
        resp = test_client.options(
            "/api/v1/incidents",
            headers={
                "Origin": "http://localhost:5173",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert resp.status_code == 200
        assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    def test_signal_diagnostics_log_and_preserve_shutdown_behavior(
        self,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        install_uvicorn_signal_diagnostics()
        install_uvicorn_signal_diagnostics()  # idempotent

        server = uvicorn.Server(uvicorn.Config("backend.app.main:app"))
        assert server.should_exit is False

        server.handle_exit(signal.SIGINT, None)
        captured = capsys.readouterr()

        assert server.should_exit is True
        assert "Shutdown signal received: SIGINT" in captured.err
