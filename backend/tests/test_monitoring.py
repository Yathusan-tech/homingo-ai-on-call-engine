"""Tests for synthetic monitoring endpoints, detection rules, and deduplication."""

from __future__ import annotations

from fastapi.testclient import TestClient


class TestMonitoringAndDetection:
    """Covers `/api/v1/monitoring/metrics`, `/services`, rule triggers, and deduplication."""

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
        # Both elevated_error_rate (>= 0.10) and high_response_time (>= 1500ms) triggered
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
        # Cycle 1: Inject elevated error rate on auth-service -> creates 1 incident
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

        # Cycle 2 & Cycle 3: Repeated polling of /api/v1/monitoring/metrics while breach persists
        cycle_two = test_client.get("/api/v1/monitoring/metrics")
        assert cycle_two.status_code == 200
        assert cycle_two.json()["newly_detected_incidents"] == []

        cycle_three = test_client.get("/api/v1/monitoring/metrics")
        assert cycle_three.status_code == 200
        assert cycle_three.json()["newly_detected_incidents"] == []

        # Transition incident to 'investigating' -> still active, so Cycle 4 still must NOT duplicate
        test_client.patch(
            f"/api/v1/incidents/{first_incident_id}/status",
            json={"status": "investigating"},
        )
        cycle_four = test_client.get("/api/v1/monitoring/metrics")
        assert cycle_four.json()["newly_detected_incidents"] == []

        # Verify total incident count for auth-service is still 1
        listed = test_client.get("/api/v1/incidents", params={"service": "auth-service"}).json()
        assert len(listed) == 1

        # Resolve the incident; if the condition is still degraded on the next cycle, a new incident is allowed
        test_client.patch(
            f"/api/v1/incidents/{first_incident_id}/status",
            json={"status": "resolved"},
        )
        cycle_five = test_client.get("/api/v1/monitoring/metrics")
        assert len(cycle_five.json()["newly_detected_incidents"]) == 1
        assert cycle_five.json()["newly_detected_incidents"][0] != first_incident_id
