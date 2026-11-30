
"""Tests for incident CRUD endpoints, SQLite persistence, and AI bridge readiness."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.config import BackendConfig
from backend.app.main import create_app
from backend.app.models.incident import IncidentResponse
from backend.app.services.ai_investigation_service import AIInvestigationBridge


def sample_incident_payload(incident_id: str | None = None) -> dict:
    payload: dict = {
        "service": "payment-api",
        "severity": "high",
        "description": "Database connection pool exhausted during checkout spike.",
        "logs": [
            "Database connection failed",
            "Request returned HTTP 500",
        ],
        "metrics": {
            "error_rate": 0.45,
            "response_time_ms": 3200.0,
        },
    }
    if incident_id is not None:
        payload["incident_id"] = incident_id
    return payload


class TestIncidentEndpoints:
    """Covers creation, listing, retrieval, status updates, invalid IDs, and persistence."""

    def test_create_incident_auto_generates_id(self, test_client: TestClient) -> None:
        resp = test_client.post("/api/v1/incidents", json=sample_incident_payload())
        assert resp.status_code == 201
        data = resp.json()
        assert data["incident_id"].startswith("INC-")
        assert data["service"] == "payment-api"
        assert data["severity"] == "high"
        assert data["status"] == "detected"
        assert data["logs"] == ["Database connection failed", "Request returned HTTP 500"]
        assert data["metrics"]["error_rate"] == 0.45

    def test_create_incident_with_explicit_id_and_reject_duplicate(
        self,
        test_client: TestClient,
    ) -> None:
        payload = sample_incident_payload(incident_id="INC-CUSTOM-01")
        first = test_client.post("/api/v1/incidents", json=payload)
        assert first.status_code == 201
        assert first.json()["incident_id"] == "INC-CUSTOM-01"

        duplicate = test_client.post("/api/v1/incidents", json=payload)
        assert duplicate.status_code == 409
        assert "already exists" in duplicate.json()["detail"]

    def test_list_incidents_and_filter_parameters(self, test_client: TestClient) -> None:
        test_client.post(
            "/api/v1/incidents",
            json={
                "incident_id": "INC-101",
                "service": "auth-service",
                "severity": "low",
                "description": "Minor token cache miss increase.",
                "logs": ["Cache miss ratio slightly elevated"],
                "metrics": {"error_rate": 0.01},
            },
        )
        test_client.post(
            "/api/v1/incidents",
            json=sample_incident_payload(incident_id="INC-102"),
        )

        all_resp = test_client.get("/api/v1/incidents")
        assert all_resp.status_code == 200
        assert len(all_resp.json()) == 2

        by_service = test_client.get("/api/v1/incidents", params={"service": "payment-api"})
        assert by_service.status_code == 200
        assert len(by_service.json()) == 1
        assert by_service.json()[0]["incident_id"] == "INC-102"

        by_severity = test_client.get("/api/v1/incidents", params={"severity": "low"})
        assert by_severity.status_code == 200
        assert len(by_severity.json()) == 1
        assert by_severity.json()[0]["incident_id"] == "INC-101"

    def test_retrieve_incident_by_id(self, test_client: TestClient) -> None:
        test_client.post("/api/v1/incidents", json=sample_incident_payload(incident_id="INC-200"))

        resp = test_client.get("/api/v1/incidents/INC-200")
        assert resp.status_code == 200
        assert resp.json()["incident_id"] == "INC-200"
        assert resp.json()["service"] == "payment-api"

    def test_update_incident_status_lifecycle(self, test_client: TestClient) -> None:
        test_client.post("/api/v1/incidents", json=sample_incident_payload(incident_id="INC-300"))

        for target_status in ("investigating", "resolved", "dismissed"):
            patch_resp = test_client.patch(
                "/api/v1/incidents/INC-300/status",
                json={"status": target_status},
            )
            assert patch_resp.status_code == 200
            assert patch_resp.json()["status"] == target_status

        invalid_status_resp = test_client.patch(
            "/api/v1/incidents/INC-300/status",
            json={"status": "deleted_forever"},
        )
        assert invalid_status_resp.status_code == 422

    def test_unknown_and_invalid_incident_ids_handled_properly(
        self,
        test_client: TestClient,
    ) -> None:
        not_found = test_client.get("/api/v1/incidents/INC-DOES-NOT-EXIST")
        assert not_found.status_code == 404
        assert "not found" in not_found.json()["detail"].lower()

        patch_not_found = test_client.patch(
            "/api/v1/incidents/INC-DOES-NOT-EXIST/status",
            json={"status": "resolved"},
        )
        assert patch_not_found.status_code == 404

        malformed_id = test_client.get("/api/v1/incidents/bad id with spaces!")
        assert malformed_id.status_code == 422
        assert "invalid incident_id format" in malformed_id.json()["detail"].lower()

    def test_invalid_incident_creation_payload_rejected(self, test_client: TestClient) -> None:
        bad_payload = sample_incident_payload()
        bad_payload["severity"] = "apocalyptic"
        resp = test_client.post("/api/v1/incidents", json=bad_payload)
        assert resp.status_code == 422

    def test_sqlite_database_persistence_across_app_restarts(self, tmp_path: Path) -> None:
        db_file = tmp_path / "persistent_store.db"
        cfg = BackendConfig(database_url=f"sqlite:///{db_file.as_posix()}")

        # First app instance creates and updates an incident
        app_one = create_app(config=cfg)
        with TestClient(app_one) as client_one:
            create_resp = client_one.post(
                "/api/v1/incidents",
                json=sample_incident_payload(incident_id="INC-PERSIST-1"),
            )
            assert create_resp.status_code == 201
            patch_resp = client_one.patch(
                "/api/v1/incidents/INC-PERSIST-1/status",
                json={"status": "investigating"},
            )
            assert patch_resp.status_code == 200

        # Second brand-new app instance reads from the same SQLite file
        app_two = create_app(config=cfg)
        with TestClient(app_two) as client_two:
            get_resp = client_two.get("/api/v1/incidents/INC-PERSIST-1")
            assert get_resp.status_code == 200
            persisted = get_resp.json()
            assert persisted["incident_id"] == "INC-PERSIST-1"
            assert persisted["status"] == "investigating"
            assert persisted["metrics"]["response_time_ms"] == 3200.0

    def test_ai_engine_bridge_maps_incident_cleanly_in_mock_mode(
        self,
        test_client: TestClient,
    ) -> None:
        resp = test_client.post(
            "/api/v1/incidents",
            json=sample_incident_payload(incident_id="INC-BRIDGE-1"),
        )
        assert resp.status_code == 201
        incident_model = IncidentResponse.model_validate(resp.json())

        # Incident status remains 'detected' on creation (no auto-investigation)
        assert incident_model.status.value == "detected"

        # Verify bridge maps cleanly to ai_engine.IncidentInput and runs mock preview offline
        engine_input = AIInvestigationBridge.to_engine_input(incident_model)
        assert engine_input.incident_id == "INC-BRIDGE-1"
        report = AIInvestigationBridge.run_mock_preview_investigation(incident_model)
        assert report.incident_id == "INC-BRIDGE-1"
        assert report.is_mock is True

    def test_create_incident_rolls_back_on_integrity_and_sqlalchemy_errors(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        from sqlalchemy.exc import IntegrityError

        def fail_integrity(self):  # type: ignore[no-untyped-def]
            raise IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed"))

        monkeypatch.setattr(Session, "commit", fail_integrity)
        dup_resp = test_client.post(
            "/api/v1/incidents",
            json=sample_incident_payload(incident_id="INC-RACE-1"),
        )
        assert dup_resp.status_code == 409

        def fail_db(self):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("simulated disk error")

        monkeypatch.setattr(Session, "commit", fail_db)
        err_resp = test_client.post(
            "/api/v1/incidents",
            json=sample_incident_payload(incident_id="INC-ERR-1"),
        )
        assert err_resp.status_code == 500

    def test_list_incidents_returns_500_when_database_read_fails(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        def fail_scalars(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("simulated incident list read failure")

        monkeypatch.setattr(Session, "scalars", fail_scalars)

        response = test_client.get("/api/v1/incidents")

        assert response.status_code == 500
        assert "retrieve incidents" in response.json()["detail"].lower()

    def test_get_incident_returns_500_when_database_read_fails(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        def fail_get(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("simulated incident read failure")

        monkeypatch.setattr(Session, "get", fail_get)

        response = test_client.get("/api/v1/incidents/INC-READ-ERROR")

        assert response.status_code == 500
        assert "retrieve incident" in response.json()["detail"].lower()

    def test_create_incident_returns_500_when_existing_incident_check_fails(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        def fail_get(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("simulated existing incident check failure")

        monkeypatch.setattr(Session, "get", fail_get)

        response = test_client.post(
            "/api/v1/incidents",
            json=sample_incident_payload(incident_id="INC-CREATE-READ-ERROR"),
        )

        assert response.status_code == 500
        assert "check existing incident" in response.json()["detail"].lower()

    def test_update_incident_returns_500_when_initial_database_read_fails(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        def fail_get(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("simulated incident status read failure")

        monkeypatch.setattr(Session, "get", fail_get)

        response = test_client.patch(
            "/api/v1/incidents/INC-UPDATE-READ-ERROR/status",
            json={"status": "investigating"},
        )

        assert response.status_code == 500
        assert "retrieve incident before updating" in response.json()["detail"].lower()
