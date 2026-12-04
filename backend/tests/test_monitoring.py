
"""Tests for synthetic monitoring endpoints, detection rules, and deduplication."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.database import DatabaseManager
from backend.app.models.incident import (
    IncidentCreate,
    IncidentORM,
    IncidentSeverity,
    IncidentStatus,
)
from backend.app.monitoring.metrics import (
    SyntheticMonitoringCollector,
    SyntheticTelemetryUpdate,
)
from backend.app.services.incident_service import IncidentService


class TestMonitoringAndDetection:
    """Covers monitoring endpoints, rule triggers, and incident deduplication."""

    def test_metrics_endpoint_returns_synthetic_baseline_without_false_incidents(
        self,
        test_client: TestClient,
    ) -> None:
        resp = test_client.get("/api/v1/monitoring/metrics")
        assert resp.status_code == 200
        body = resp.json()
        assert body["is_synthetic"] is True
        assert body["data_source"] == "synthetic_controlled_testbed"
        assert len(body["services"]) >= 3
        assert body["newly_detected_incidents"] == []

        for svc in body["services"]:
            assert svc["is_synthetic"] is True
            assert "error_rate" in svc
            assert "response_time_ms" in svc
            assert "cpu_usage_percent" in svc
            assert "memory_usage_percent" in svc
            assert isinstance(svc["recent_logs"], list)

    def test_services_health_endpoint(self, test_client: TestClient) -> None:
        resp = test_client.get("/api/v1/monitoring/services")
        assert resp.status_code == 200
        body = resp.json()
        assert body["is_synthetic"] is True
        service_names = {s["service"] for s in body["services"]}
        assert {"auth-service", "payment-api", "order-worker"}.issubset(service_names)
        assert all(s["active_incident_count"] == 0 for s in body["services"])

    def test_elevated_error_rate_and_high_latency_detection_rules(
        self,
        test_client: TestClient,
    ) -> None:
        sim_resp = test_client.post(
            "/api/v1/monitoring/simulate",
            json={
                "service": "payment-api",
                "health_status": "degraded",
                "error_rate": 0.35,
                "response_time_ms": 2400.0,
                "cpu_usage_percent": 55.0,
                "memory_usage_percent": 62.0,
                "recent_logs": [
                    "[SYNTHETIC] Database connection timeout on payment-api",
                    "[SYNTHETIC] HTTP 500 returned to checkout client",
                ],
            },
        )
        assert sim_resp.status_code == 200
        created_ids = sim_resp.json()["newly_detected_incidents"]
        assert len(created_ids) == 2

        services_resp = test_client.get("/api/v1/monitoring/services")
        payment_summary = next(
            s for s in services_resp.json()["services"] if s["service"] == "payment-api"
        )
        assert payment_summary["health_status"] == "degraded"
        assert payment_summary["active_incident_count"] == 2

    def test_service_unavailable_detection_rule_creates_critical_incident(
        self,
        test_client: TestClient,
    ) -> None:
        sim_resp = test_client.post(
            "/api/v1/monitoring/simulate",
            json={
                "service": "order-worker",
                "health_status": "unavailable",
                "error_rate": 1.0,
                "response_time_ms": 5000.0,
                "cpu_usage_percent": 5.0,
                "memory_usage_percent": 20.0,
                "recent_logs": ["[SYNTHETIC] FATAL: order-worker process crashed"],
            },
        )
        assert sim_resp.status_code == 200
        created_ids = sim_resp.json()["newly_detected_incidents"]
        assert len(created_ids) == 1

        inc_resp = test_client.get(f"/api/v1/incidents/{created_ids[0]}")
        assert inc_resp.status_code == 200
        assert inc_resp.json()["severity"] == "critical"
        assert inc_resp.json()["status"] == "detected"

    def test_duplicate_incident_prevention_across_monitoring_cycles(
        self,
        test_client: TestClient,
    ) -> None:
        sim_resp = test_client.post(
            "/api/v1/monitoring/simulate",
            json={
                "service": "auth-service",
                "health_status": "degraded",
                "error_rate": 0.25,
                "response_time_ms": 200.0,
                "cpu_usage_percent": 40.0,
                "memory_usage_percent": 45.0,
                "recent_logs": ["[SYNTHETIC] Redis session store connection refused"],
            },
        )
        assert sim_resp.status_code == 200
        first_created = sim_resp.json()["newly_detected_incidents"]
        assert len(first_created) == 1
        first_incident_id = first_created[0]

        cycle_two = test_client.get("/api/v1/monitoring/metrics")
        assert cycle_two.status_code == 200
        assert cycle_two.json()["newly_detected_incidents"] == []

        cycle_three = test_client.get("/api/v1/monitoring/metrics")
        assert cycle_three.status_code == 200
        assert cycle_three.json()["newly_detected_incidents"] == []

        test_client.patch(
            f"/api/v1/incidents/{first_incident_id}/status",
            json={"status": "investigating"},
        )
        cycle_four = test_client.get("/api/v1/monitoring/metrics")
        assert cycle_four.json()["newly_detected_incidents"] == []

        listed = test_client.get(
            "/api/v1/incidents",
            params={"service": "auth-service"},
        ).json()
        assert len(listed) == 1

        test_client.patch(
            f"/api/v1/incidents/{first_incident_id}/status",
            json={"status": "resolved"},
        )
        cycle_five = test_client.get("/api/v1/monitoring/metrics")
        assert len(cycle_five.json()["newly_detected_incidents"]) == 1
        assert cycle_five.json()["newly_detected_incidents"][0] != first_incident_id

    def test_cpu_memory_and_critical_threshold_detection(
        self,
        test_client: TestClient,
    ) -> None:
        scenarios = [
            {
                "service": "cpu-test-service",
                "cpu_usage_percent": 90.0,
                "memory_usage_percent": 50.0,
                "error_rate": 0.01,
                "response_time_ms": 100.0,
                "expected_severity": "medium",
            },
            {
                "service": "memory-test-service",
                "cpu_usage_percent": 50.0,
                "memory_usage_percent": 90.0,
                "error_rate": 0.01,
                "response_time_ms": 100.0,
                "expected_severity": "medium",
            },
            {
                "service": "critical-error-test-service",
                "cpu_usage_percent": 50.0,
                "memory_usage_percent": 50.0,
                "error_rate": 0.50,
                "response_time_ms": 100.0,
                "expected_severity": "critical",
            },
            {
                "service": "high-latency-test-service",
                "cpu_usage_percent": 50.0,
                "memory_usage_percent": 50.0,
                "error_rate": 0.01,
                "response_time_ms": 3000.0,
                "expected_severity": "high",
            },
        ]

        for scenario in scenarios:
            scenario = scenario.copy()
            expected_severity = scenario.pop("expected_severity")

            payload = {
                **scenario,
                "health_status": "degraded",
                "recent_logs": [
                    f"[SYNTHETIC] Monitoring test for {scenario['service']}"
                ],
            }

            response = test_client.post(
                "/api/v1/monitoring/simulate",
                json=payload,
            )

            assert response.status_code == 200

            created_ids = response.json()["newly_detected_incidents"]
            assert len(created_ids) == 1

            incident_response = test_client.get(
                f"/api/v1/incidents/{created_ids[0]}"
            )

            assert incident_response.status_code == 200
            assert incident_response.json()["severity"] == expected_severity

    def test_invalid_synthetic_telemetry_payloads_are_rejected(
        self,
        test_client: TestClient,
    ) -> None:
        invalid_payloads = [
            {"service": "invalid-error-rate", "error_rate": 1.1},
            {"service": "invalid-cpu", "cpu_usage_percent": 101.0},
            {"service": "invalid-memory", "memory_usage_percent": -1.0},
            {"service": "invalid-response-time", "response_time_ms": -1.0},
            {"service": ""},
            {"service": "   "},
            {
                "service": "unknown-field-service",
                "unexpected_field": "invalid",
            },
        ]

        for payload in invalid_payloads:
            response = test_client.post(
                "/api/v1/monitoring/simulate",
                json=payload,
            )

            assert response.status_code == 422

    def test_simulate_endpoint_normalizes_dynamic_service_names(
        self,
        test_client: TestClient,
    ) -> None:
        response = test_client.post(
            "/api/v1/monitoring/simulate?evaluate_rules=false",
            json={
                "service": "  custom-test-service  ",
            },
        )

        assert response.status_code == 200
        assert response.json()["snapshot"]["service"] == "custom-test-service"

    def test_concurrent_detection_creates_only_one_active_incident(
        self,
        sqlite_db_url: str,
    ) -> None:
        database = DatabaseManager(sqlite_db_url)
        database.create_tables()

        barrier = Barrier(2)

        payload = IncidentCreate(
            service="concurrent-test-service",
            severity=IncidentSeverity.HIGH,
            status=IncidentStatus.DETECTED,
            description="Concurrent duplicate detection test",
            logs=["[SYNTHETIC] Concurrent detection test"],
            metrics={"error_rate": 0.25},
        )

        def attempt_creation():
            session = database.session_factory()

            try:
                barrier.wait(timeout=5)

                return IncidentService.create_incident_if_condition_absent(
                    session=session,
                    payload=payload,
                    condition_key="concurrent-test-service:elevated_error_rate",
                )
            finally:
                session.close()

        try:
            with ThreadPoolExecutor(max_workers=2) as executor:
                futures = [
                    executor.submit(attempt_creation),
                    executor.submit(attempt_creation),
                ]
                results = [future.result(timeout=10) for future in futures]

            assert sum(result is not None for result in results) == 1
            assert sum(result is None for result in results) == 1

            with database.session_factory() as session:
                active_incidents = session.scalars(
                    select(IncidentORM).where(
                        IncidentORM.condition_key
                        == "concurrent-test-service:elevated_error_rate",
                        IncidentORM.status.in_(
                            [
                                IncidentStatus.DETECTED.value,
                                IncidentStatus.INVESTIGATING.value,
                            ]
                        ),
                    )
                ).all()

                assert len(active_incidents) == 1
        finally:
            database.engine.dispose()

    def test_collector_handles_concurrent_updates_resets_and_snapshot_reads(
        self,
    ) -> None:
        collector = SyntheticMonitoringCollector()
        barrier = Barrier(4)

        def update_service(service_name: str) -> None:
            barrier.wait(timeout=10)

            for iteration in range(200):
                snapshot = collector.upsert_service_state(
                    SyntheticTelemetryUpdate(
                        service=service_name,
                        error_rate=(iteration % 10) / 100,
                        response_time_ms=100.0 + iteration,
                        recent_logs=[f"[SYNTHETIC] Update {iteration}"],
                    )
                )

                assert snapshot.service == service_name
                assert snapshot.is_synthetic is True

        def read_snapshots() -> None:
            barrier.wait(timeout=10)

            for _ in range(200):
                snapshots = collector.collect_snapshots()
                service_names = [snapshot.service for snapshot in snapshots]

                assert service_names == sorted(service_names)
                assert len(service_names) == len(set(service_names))

                for snapshot in snapshots:
                    assert snapshot.is_synthetic is True
                    assert isinstance(snapshot.recent_logs, list)

        def reset_collector() -> None:
            barrier.wait(timeout=10)

            for _ in range(50):
                collector.reset_defaults()

        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = [
                executor.submit(update_service, "concurrent-service-a"),
                executor.submit(update_service, "concurrent-service-b"),
                executor.submit(read_snapshots),
                executor.submit(reset_collector),
            ]

            for future in futures:
                future.result(timeout=30)

        # Confirm reset still restores the original baseline services.
        collector.reset_defaults()
        final_snapshots = collector.collect_snapshots()

        assert {snapshot.service for snapshot in final_snapshots} == {
            "auth-service",
            "payment-api",
            "order-worker",
        }
        assert all(snapshot.is_synthetic for snapshot in final_snapshots)

    def test_services_endpoint_returns_500_when_incident_count_read_fails(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        def fail_execute(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("simulated active incident count read failure")

        monkeypatch.setattr(Session, "execute", fail_execute)

        response = test_client.get("/api/v1/monitoring/services")

        assert response.status_code == 500
        assert "count active incidents" in response.json()["detail"].lower()

    def test_metrics_endpoint_returns_500_when_active_incident_read_fails(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        setup_response = test_client.post(
            "/api/v1/monitoring/simulate?evaluate_rules=false",
            json={
                "service": "payment-api",
                "health_status": "degraded",
                "error_rate": 0.35,
                "response_time_ms": 2400.0,
                "recent_logs": ["[SYNTHETIC] Database read failure regression test"],
            },
        )
        assert setup_response.status_code == 200

        def fail_scalars(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("simulated active incident lookup failure")

        monkeypatch.setattr(Session, "scalars", fail_scalars)

        response = test_client.get("/api/v1/monitoring/metrics")

        assert response.status_code == 500
        assert "find active incident" in response.json()["detail"].lower()

    def test_simulate_endpoint_returns_500_when_incident_detection_read_fails(
        self,
        test_client: TestClient,
        monkeypatch,
    ) -> None:
        def fail_scalars(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise SQLAlchemyError("simulated incident detection read failure")

        monkeypatch.setattr(Session, "scalars", fail_scalars)

        response = test_client.post(
            "/api/v1/monitoring/simulate",
            json={
                "service": "payment-api",
                "health_status": "degraded",
                "error_rate": 0.35,
                "response_time_ms": 2400.0,
                "recent_logs": ["[SYNTHETIC] Simulated database read failure"],
            },
        )

        assert response.status_code == 500
        assert "find active incident" in response.json()["detail"].lower()

    def test_blank_recent_logs_rejected_without_poisoning_collector_or_metrics(
        self,
        test_client: TestClient,
    ) -> None:
        baseline_resp = test_client.get("/api/v1/monitoring/metrics")
        assert baseline_resp.status_code == 200
        baseline_payment = next(
            s for s in baseline_resp.json()["services"] if s["service"] == "payment-api"
        )

        invalid_simulations = [
            {
                "service": "payment-api",
                "health_status": "degraded",
                "error_rate": 0.50,
                "response_time_ms": 2500.0,
                "recent_logs": [""],
            },
            {
                "service": "payment-api",
                "health_status": "degraded",
                "error_rate": 0.50,
                "response_time_ms": 2500.0,
                "recent_logs": ["   "],
            },
            {
                "service": "payment-api",
                "health_status": "degraded",
                "error_rate": 0.50,
                "recent_logs": ["[SYNTHETIC] Valid line", "   "],
            },
            {
                "service": "payment-api",
                "health_status": "degraded",
                "error_rate": True,
                "recent_logs": ["[SYNTHETIC] Boolean error rate"],
            },
        ]

        for payload in invalid_simulations:
            resp = test_client.post("/api/v1/monitoring/simulate", json=payload)
            assert resp.status_code == 422

        # Collector state must remain completely untouched after rejected simulations.
        after_metrics = test_client.get("/api/v1/monitoring/metrics")
        assert after_metrics.status_code == 200
        assert after_metrics.json()["newly_detected_incidents"] == []
        after_payment = next(
            s for s in after_metrics.json()["services"] if s["service"] == "payment-api"
        )
        assert after_payment["health_status"] == baseline_payment["health_status"]
        assert after_payment["error_rate"] == baseline_payment["error_rate"]
        assert after_payment["response_time_ms"] == baseline_payment["response_time_ms"]
        assert after_payment["recent_logs"] == baseline_payment["recent_logs"]

        services_resp = test_client.get("/api/v1/monitoring/services")
        assert services_resp.status_code == 200

        # Valid empty recent_logs list still succeeds using synthetic fallback log on rule trigger.
        empty_logs_resp = test_client.post(
            "/api/v1/monitoring/simulate",
            json={
                "service": "payment-api",
                "health_status": "degraded",
                "error_rate": 0.30,
                "response_time_ms": 200.0,
                "recent_logs": [],
            },
        )
        assert empty_logs_resp.status_code == 200
        assert len(empty_logs_resp.json()["newly_detected_incidents"]) == 1

    def test_non_finite_telemetry_values_are_rejected(self) -> None:
        invalid_values = (float("nan"), float("inf"), float("-inf"))
        metric_fields = (
            "error_rate",
            "response_time_ms",
            "cpu_usage_percent",
            "memory_usage_percent",
        )

        for field in metric_fields:
            for value in invalid_values:
                try:
                    SyntheticTelemetryUpdate(
                        service="validation-test",
                        **{field: value},
                    )
                except ValidationError:
                    continue

                raise AssertionError(
                    f"{field} should reject non-finite value {value}"
                )
