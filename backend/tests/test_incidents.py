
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

    def test_reopening_resolved_monitoring_incident_with_active_duplicate_returns_409_and_keeps_db_usable(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        from sqlalchemy.exc import IntegrityError

        # 1. Trigger a monitoring incident for payment-api:elevated_error_rate
        sim_resp = test_client.post(
            "/api/v1/monitoring/simulate",
            json={
                "service": "payment-api",
                "health_status": "degraded",
                "error_rate": 0.35,
                "response_time_ms": 200.0,
                "cpu_usage_percent": 40.0,
                "memory_usage_percent": 50.0,
                "recent_logs": ["[SYNTHETIC] Payment upstream 500 spike"],
            },
        )
        assert sim_resp.status_code == 200
        first_ids = sim_resp.json()["newly_detected_incidents"]
        assert len(first_ids) == 1
        first_id = first_ids[0]

        # 2. Resolve the first incident, then run monitoring again to create a newer active incident
        resolve_first = test_client.patch(
            f"/api/v1/incidents/{first_id}/status",
            json={"status": "resolved"},
        )
        assert resolve_first.status_code == 200

        second_cycle = test_client.get("/api/v1/monitoring/metrics")
        assert second_cycle.status_code == 200
        second_ids = second_cycle.json()["newly_detected_incidents"]
        assert len(second_ids) == 1
        second_id = second_ids[0]
        assert second_id != first_id

        # 3. Attempt to reopen the resolved incident while the newer active one exists -> HTTP 409
        for active_target in ("investigating", "detected"):
            reopen_resp = test_client.patch(
                f"/api/v1/incidents/{first_id}/status",
                json={"status": active_target},
            )
            assert reopen_resp.status_code == 409
            detail_lower = reopen_resp.json()["detail"].lower()
            assert "active incident" in detail_lower
            assert "unique constraint" not in detail_lower
            assert "sqlite" not in detail_lower

        # 4. Database remains healthy and usable after the conflict
        assert test_client.get(f"/api/v1/incidents/{first_id}").json()["status"] == "resolved"
        assert test_client.get(f"/api/v1/incidents/{second_id}").json()["status"] == "detected"

        # 5. Concurrent IntegrityError fallback on commit also rolls back cleanly and returns HTTP 409
        orig_commit = Session.commit
        rollback_calls: list[bool] = []
        orig_rollback = Session.rollback

        def tracking_rollback(self):  # type: ignore[no-untyped-def]
            rollback_calls.append(True)
            return orig_rollback(self)

        def fail_integrity(self):  # type: ignore[no-untyped-def]
            raise IntegrityError("UPDATE incidents", {}, Exception("UNIQUE constraint failed: incidents.condition_key"))

        monkeypatch.setattr(Session, "rollback", tracking_rollback)
        monkeypatch.setattr(Session, "commit", fail_integrity)
        race_resp = test_client.patch(
            f"/api/v1/incidents/{second_id}/status",
            json={"status": "investigating"},
        )
        assert race_resp.status_code == 409
        assert rollback_calls
        assert "unique constraint" not in race_resp.json()["detail"].lower()

        # Restore commit and confirm subsequent DB writes succeed
        monkeypatch.setattr(Session, "commit", orig_commit)
        resolve_second = test_client.patch(
            f"/api/v1/incidents/{second_id}/status",
            json={"status": "resolved"},
        )
        assert resolve_second.status_code == 200
        reopen_now_allowed = test_client.patch(
            f"/api/v1/incidents/{first_id}/status",
            json={"status": "investigating"},
        )
        assert reopen_now_allowed.status_code == 200
        assert reopen_now_allowed.json()["status"] == "investigating"

    def test_metric_validation_normalizes_keys_and_enforces_consistent_bounds(
        self,
        test_client: TestClient,
    ) -> None:
        invalid_metric_payloads = [
            {" error_rate ": 5.0},
            {"error_rate": 1.01},
            {"cpu_usage_percent": 150.0},
            {" cpu_usage_percent ": 100.1},
            {"memory_usage_percent": 120.0},
            {" memory_usage_percent ": -1.0},
            {"error_rate": 0.1, " error_rate ": 0.2},
            {"error_rate": True},
        ]

        for bad_metrics in invalid_metric_payloads:
            payload = sample_incident_payload()
            payload["metrics"] = bad_metrics
            resp = test_client.post("/api/v1/incidents", json=payload)
            assert resp.status_code == 422, f"Expected 422 for metrics={bad_metrics}, got {resp.status_code}"

        # Valid whitespace-padded metric keys are normalized and pass AI investigation cleanly
        valid_payload = sample_incident_payload(incident_id="INC-NORM-METRICS")
        valid_payload["metrics"] = {
            " error_rate ": 0.25,
            " response_time_ms ": 2100.0,
            " cpu_usage_percent ": 88.5,
            " memory_usage_percent ": 64.0,
            " custom_queue_depth ": 12,
        }
        create_resp = test_client.post("/api/v1/incidents", json=valid_payload)
        assert create_resp.status_code == 201
        assert create_resp.json()["metrics"] == {
            "error_rate": 0.25,
            "response_time_ms": 2100.0,
            "cpu_usage_percent": 88.5,
            "memory_usage_percent": 64.0,
            "custom_queue_depth": 12.0,
        }

        inv_resp = test_client.post("/api/v1/incidents/INC-NORM-METRICS/investigate")
        assert inv_resp.status_code == 200
