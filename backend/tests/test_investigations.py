"""Tests for AI Investigation API endpoints, SQLite persistence, concurrency, and error handling."""

from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from ai_engine import (
    EngineConfig,
    IncidentInput,
    LLMAuthenticationError,
    LLMClientError,
    LLMTimeoutError,
    MockLLMClient,
    investigate_incident,
)
from backend.app.config import BackendConfig
from backend.app.main import create_app
from backend.app.services.ai_investigation_service import InvestigationService


def sample_incident_payload(incident_id: str = "INC-INV-01") -> dict:
    return {
        "incident_id": incident_id,
        "service": "payment-api",
        "severity": "high",
        "description": "Database connection errors during payment authorization.",
        "logs": [
            "Database connection failed",
            "Request returned HTTP 500",
        ],
        "metrics": {
            "error_rate": 0.45,
            "response_time_ms": 3200.0,
        },
    }


class TestInvestigationEndpoints:
    """Covers Milestone 3 POST/GET investigation endpoints, persistence, errors, and concurrency."""

    def test_successful_mock_investigation_and_retrieval(
        self,
        test_client: TestClient,
    ) -> None:
        create_resp = test_client.post(
            "/api/v1/incidents",
            json=sample_incident_payload("INC-INV-01"),
        )
        assert create_resp.status_code == 201
        assert create_resp.json()["status"] == "detected"

        # Before investigation, GET must return 404 (never fabricate a report)
        before_resp = test_client.get("/api/v1/incidents/INC-INV-01/investigation")
        assert before_resp.status_code == 404

        # Run POST investigate in mock mode
        inv_resp = test_client.post("/api/v1/incidents/INC-INV-01/investigate")
        assert inv_resp.status_code == 200
        report = inv_resp.json()
        assert report["incident_id"] == "INC-INV-01"
        assert report["is_mock"] is True
        assert report["investigation_status"] == "completed"
        assert report["attempt_count"] == 1
        assert "database" in report["likely_root_cause"].lower()
        assert report["confidence"]["level"] == "high"
        assert len(report["supporting_evidence"]) >= 2
        assert len(report["recommended_actions"]) >= 1
        assert "created_at" in report
        assert "updated_at" in report

        # Incident lifecycle status advances from detected -> investigating
        inc_after = test_client.get("/api/v1/incidents/INC-INV-01")
        assert inc_after.status_code == 200
        assert inc_after.json()["status"] == "investigating"

        # Subsequent GET returns persisted report
        get_resp = test_client.get("/api/v1/incidents/INC-INV-01/investigation")
        assert get_resp.status_code == 200
        assert get_resp.json()["incident_id"] == "INC-INV-01"
        assert get_resp.json()["likely_root_cause"] == report["likely_root_cause"]
        assert get_resp.json()["attempt_count"] == 1

        # Re-running POST explicitly executes a fresh run and increments attempt_count
        rerun_resp = test_client.post("/api/v1/incidents/INC-INV-01/investigate")
        assert rerun_resp.status_code == 200
        assert rerun_resp.json()["attempt_count"] == 2

    def test_incident_data_mapped_accurately_to_incident_input(
        self,
        sqlite_db_url: str,
    ) -> None:
        captured: dict[str, IncidentInput] = {}

        def capturing_investigate(
            incident_input: IncidentInput,
            config: EngineConfig,
            llm_client=None,
        ):
            captured["input"] = incident_input
            return investigate_incident(incident_input, config=config, llm_client=llm_client)

        inv_service = InvestigationService(
            config_provider=lambda: EngineConfig(llm_provider="mock"),
            investigate_fn=capturing_investigate,
        )
        app = create_app(
            config=BackendConfig(database_url=sqlite_db_url),
            investigation_service=inv_service,
        )
        with TestClient(app) as client:
            client.post("/api/v1/incidents", json=sample_incident_payload("INC-MAP-01"))
            resp = client.post("/api/v1/incidents/INC-MAP-01/investigate")
            assert resp.status_code == 200

        mapped = captured["input"]
        assert mapped.incident_id == "INC-MAP-01"
        assert mapped.service == "payment-api"
        assert mapped.severity.value == "high"
        assert mapped.logs == ["Database connection failed", "Request returned HTTP 500"]
        assert mapped.metrics.error_rate == 0.45
        assert mapped.metrics.response_time_ms == 3200.0

    def test_missing_incident_and_invalid_id_return_proper_codes(
        self,
        test_client: TestClient,
    ) -> None:
        assert test_client.post("/api/v1/incidents/INC-MISSING/investigate").status_code == 404
        assert test_client.get("/api/v1/incidents/INC-MISSING/investigation").status_code == 404
        assert test_client.post("/api/v1/incidents/bad id!/investigate").status_code == 422
        assert test_client.get("/api/v1/incidents/bad id!/investigation").status_code == 422

    def test_invalid_ai_report_returns_502_without_persisting(
        self,
        sqlite_db_url: str,
    ) -> None:
        bad_client = MockLLMClient(custom_response="not valid json {{{")
        inv_service = InvestigationService(
            config_provider=lambda: EngineConfig(llm_provider="mock"),
            llm_client_override=bad_client,
        )
        app = create_app(
            config=BackendConfig(database_url=sqlite_db_url),
            investigation_service=inv_service,
        )
        with TestClient(app) as client:
            client.post("/api/v1/incidents", json=sample_incident_payload("INC-BAD-JSON"))
            resp = client.post("/api/v1/incidents/INC-BAD-JSON/investigate")
            assert resp.status_code == 502
            assert "not valid json" in resp.json()["detail"].lower()

            # Nothing should be persisted on failure
            assert client.get("/api/v1/incidents/INC-BAD-JSON/investigation").status_code == 404

    def test_missing_gemini_api_key_returns_503_safely(
        self,
        sqlite_db_url: str,
    ) -> None:
        inv_service = InvestigationService(
            config_provider=lambda: EngineConfig(llm_provider="gemini", gemini_api_key=None),
        )
        app = create_app(
            config=BackendConfig(database_url=sqlite_db_url),
            investigation_service=inv_service,
        )
        with TestClient(app) as client:
            client.post("/api/v1/incidents", json=sample_incident_payload("INC-NO-KEY"))
            resp = client.post("/api/v1/incidents/INC-NO-KEY/investigate")
            assert resp.status_code == 503
            assert "GEMINI_API_KEY" in resp.json()["detail"]

    def test_provider_timeout_returns_504(self, sqlite_db_url: str) -> None:
        timeout_client = MockLLMClient(
            simulated_error=LLMTimeoutError("Gemini API request timed out after 30s")
        )
        inv_service = InvestigationService(
            config_provider=lambda: EngineConfig(llm_provider="mock"),
            llm_client_override=timeout_client,
        )
        app = create_app(
            config=BackendConfig(database_url=sqlite_db_url),
            investigation_service=inv_service,
        )
        with TestClient(app) as client:
            client.post("/api/v1/incidents", json=sample_incident_payload("INC-TIMEOUT"))
            resp = client.post("/api/v1/incidents/INC-TIMEOUT/investigate")
            assert resp.status_code == 504
            assert "timed out" in resp.json()["detail"].lower()

    def test_provider_authentication_failure_returns_502_without_leaking_secrets(
        self,
        sqlite_db_url: str,
    ) -> None:
        fake_secret = "SYNTHETIC_SECRET_TOKEN_DO_NOT_LEAK_999"
        auth_client = MockLLMClient(
            simulated_error=LLMAuthenticationError(
                f"401 UNAUTHENTICATED for key={fake_secret}"
            )
        )
        inv_service = InvestigationService(
            config_provider=lambda: EngineConfig(
                llm_provider="gemini",
                gemini_api_key=fake_secret,
            ),
            llm_client_override=auth_client,
        )
        app = create_app(
            config=BackendConfig(database_url=sqlite_db_url),
            investigation_service=inv_service,
        )
        with TestClient(app) as client:
            client.post("/api/v1/incidents", json=sample_incident_payload("INC-AUTH-FAIL"))
            resp = client.post("/api/v1/incidents/INC-AUTH-FAIL/investigate")
            assert resp.status_code == 502
            detail = resp.json()["detail"]
            assert "authentication failed" in detail.lower()
            assert fake_secret not in detail

    def test_provider_generic_error_redacts_api_key_from_response(
        self,
        sqlite_db_url: str,
    ) -> None:
        fake_secret = "SYNTHETIC_LEAK_GUARD_TOKEN_777"
        leaking_client = MockLLMClient(
            simulated_error=LLMClientError(
                f"Upstream error calling https://api.example.com/v1?key={fake_secret} token={fake_secret}"
            )
        )
        inv_service = InvestigationService(
            config_provider=lambda: EngineConfig(
                llm_provider="gemini",
                gemini_api_key=fake_secret,
            ),
            llm_client_override=leaking_client,
        )
        app = create_app(
            config=BackendConfig(database_url=sqlite_db_url),
            investigation_service=inv_service,
        )
        with TestClient(app) as client:
            client.post("/api/v1/incidents", json=sample_incident_payload("INC-REDACT"))
            resp = client.post("/api/v1/incidents/INC-REDACT/investigate")
            assert resp.status_code == 502
            detail = resp.json()["detail"]
            assert fake_secret not in detail
            assert "[REDACTED" in detail

    def test_report_persists_in_sqlite_across_app_restarts(self, tmp_path: Path) -> None:
        db_file = tmp_path / "persisted_investigations.db"
        cfg = BackendConfig(database_url=f"sqlite:///{db_file.as_posix()}")

        app_one = create_app(config=cfg)
        with TestClient(app_one) as client_one:
            client_one.post("/api/v1/incidents", json=sample_incident_payload("INC-PERSIST-INV"))
            post_resp = client_one.post("/api/v1/incidents/INC-PERSIST-INV/investigate")
            assert post_resp.status_code == 200
            expected_root_cause = post_resp.json()["likely_root_cause"]

        # Brand new application instance reads persisted report from same SQLite file
        app_two = create_app(config=cfg)
        with TestClient(app_two) as client_two:
            get_resp = client_two.get("/api/v1/incidents/INC-PERSIST-INV/investigation")
            assert get_resp.status_code == 200
            persisted = get_resp.json()
            assert persisted["incident_id"] == "INC-PERSIST-INV"
            assert persisted["likely_root_cause"] == expected_root_cause
            assert persisted["is_mock"] is True
            assert persisted["attempt_count"] == 1

    def test_concurrent_duplicate_investigation_requests_prevented_with_409(
        self,
        sqlite_db_url: str,
    ) -> None:
        started_event = threading.Event()
        release_event = threading.Event()

        def slow_investigate(incident_input, config, llm_client=None):
            started_event.set()
            release_event.wait(timeout=5.0)
            return investigate_incident(incident_input, config=config, llm_client=llm_client)

        inv_service = InvestigationService(
            config_provider=lambda: EngineConfig(llm_provider="mock"),
            investigate_fn=slow_investigate,
        )
        app = create_app(
            config=BackendConfig(database_url=sqlite_db_url),
            investigation_service=inv_service,
        )
        with TestClient(app) as client:
            client.post("/api/v1/incidents", json=sample_incident_payload("INC-CONCUR"))

            with ThreadPoolExecutor(max_workers=2) as pool:
                future_one = pool.submit(
                    client.post, "/api/v1/incidents/INC-CONCUR/investigate"
                )
                assert started_event.wait(timeout=3.0), "First investigation did not start in time"

                # Second overlapping request while first is still running must return 409 Conflict
                second_resp = client.post("/api/v1/incidents/INC-CONCUR/investigate")
                assert second_resp.status_code == 409
                assert "already in progress" in second_resp.json()["detail"].lower()

                release_event.set()
                first_resp = future_one.result(timeout=5.0)
                assert first_resp.status_code == 200
                assert first_resp.json()["attempt_count"] == 1

            # After completion, lock is released cleanly and report is stored once
            stored = client.get("/api/v1/incidents/INC-CONCUR/investigation")
            assert stored.status_code == 200
            assert stored.json()["attempt_count"] == 1

    def test_persistence_failure_returns_500(self, sqlite_db_url: str, monkeypatch) -> None:
        app = create_app(config=BackendConfig(database_url=sqlite_db_url))

        def broken_persist(*args, **kwargs):
            raise SQLAlchemyError("disk full simulated")

        with TestClient(app) as client:
            client.post("/api/v1/incidents", json=sample_incident_payload("INC-DB-ERR"))
            monkeypatch.setattr(
                "sqlalchemy.orm.Session.commit",
                broken_persist,
            )
            resp = client.post("/api/v1/incidents/INC-DB-ERR/investigate")
            assert resp.status_code == 500
            assert "persist" in resp.json()["detail"].lower()

    def test_get_investigation_rolls_back_session_on_read_sqlalchemy_error(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        from sqlalchemy.orm import Session

        test_client.post("/api/v1/incidents", json=sample_incident_payload("INC-INV-READ-ERR"))

        rollback_calls: list[bool] = []
        orig_rollback = Session.rollback

        def tracking_rollback(self):  # type: ignore[no-untyped-def]
            rollback_calls.append(True)
            return orig_rollback(self)

        def fail_scalars(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("simulated investigation read failure")

        monkeypatch.setattr(Session, "rollback", tracking_rollback)
        monkeypatch.setattr(Session, "scalars", fail_scalars)

        resp = test_client.get("/api/v1/incidents/INC-INV-READ-ERR/investigation")
        assert resp.status_code == 500
        assert "query investigation report" in resp.json()["detail"].lower()
        assert rollback_calls
