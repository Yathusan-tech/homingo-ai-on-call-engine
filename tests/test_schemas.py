"""Unit tests for Pydantic schemas (IncidentInput and InvestigationReport)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from ai_engine.schemas import (
    ConfidenceLevel,
    ConfidenceScore,
    IncidentInput,
    InvestigationReport,
    InvestigationStatus,
    SeverityLevel,
    SupportingEvidence,
)


def get_valid_incident_dict() -> dict:
    return {
        "incident_id": "INC-001",
        "service": "test-api",
        "severity": "high",
        "logs": [
            "Database connection failed",
            "Request returned HTTP 500",
        ],
        "metrics": {
            "error_rate": 0.45,
            "response_time_ms": 3200,
        },
    }


def get_valid_report_dict() -> dict:
    return {
        "incident_id": "INC-001",
        "incident_summary": "Service test-api experienced database connection failures leading to HTTP 500 errors.",
        "likely_root_cause": "Database connectivity failure causing request errors and high latency.",
        "confidence": {
            "score": 0.85,
            "level": "high",
            "rationale": "Explicit database failure log paired with 45% error rate and 3200ms latency.",
        },
        "supporting_evidence": [
            {
                "source_type": "log",
                "reference": "Database connection failed",
                "explanation": "Indicates the application could not establish a connection to its database.",
            },
            {
                "source_type": "metric",
                "reference": "error_rate=0.45",
                "explanation": "Confirming 45% of incoming requests failed during the incident window.",
            },
        ],
        "recommended_actions": [
            {
                "action": "Verify database instance health and active connection limits.",
                "priority": "immediate",
                "safety_note": "Read-only check; requires human review before restarting services.",
            }
        ],
        "uncertainty": "Cannot determine from logs alone whether database is down or network route is blocked.",
        "investigation_status": "completed",
        "is_mock": True,
    }


class TestIncidentInputSchema:
    """Tests for incoming incident validation (Requirements 5A & 7.1-7.3)."""

    def test_valid_incident_input(self) -> None:
        data = get_valid_incident_dict()
        incident = IncidentInput.model_validate(data)
        assert incident.incident_id == "INC-001"
        assert incident.service == "test-api"
        assert incident.severity == SeverityLevel.HIGH
        assert len(incident.logs) == 2
        assert incident.metrics.error_rate == 0.45
        assert incident.metrics.response_time_ms == 3200.0

    def test_severity_case_insensitivity(self) -> None:
        data = get_valid_incident_dict()
        data["severity"] = "CRITICAL"
        incident = IncidentInput.model_validate(data)
        assert incident.severity == SeverityLevel.CRITICAL

    @pytest.mark.parametrize("missing_field", ["incident_id", "service", "severity", "logs", "metrics"])
    def test_missing_required_fields_rejected(self, missing_field: str) -> None:
        data = get_valid_incident_dict()
        del data[missing_field]
        with pytest.raises(ValidationError):
            IncidentInput.model_validate(data)

    def test_empty_logs_rejected(self) -> None:
        data = get_valid_incident_dict()
        data["logs"] = []
        with pytest.raises(ValidationError, match="logs cannot be empty"):
            IncidentInput.model_validate(data)

    def test_whitespace_only_log_entry_rejected(self) -> None:
        data = get_valid_incident_dict()
        data["logs"] = ["Database connection failed", "   "]
        with pytest.raises(ValidationError, match="cannot be empty or whitespace"):
            IncidentInput.model_validate(data)

    def test_invalid_severity_rejected(self) -> None:
        data = get_valid_incident_dict()
        data["severity"] = "urgent_catastrophe"
        with pytest.raises(ValidationError):
            IncidentInput.model_validate(data)

    def test_invalid_metric_error_rate_out_of_bounds(self) -> None:
        data = get_valid_incident_dict()
        data["metrics"]["error_rate"] = 1.5
        with pytest.raises(ValidationError, match="between 0.0 and 1.0"):
            IncidentInput.model_validate(data)

    def test_invalid_metric_negative_response_time(self) -> None:
        data = get_valid_incident_dict()
        data["metrics"]["response_time_ms"] = -120
        with pytest.raises(ValidationError, match="cannot be negative"):
            IncidentInput.model_validate(data)

    def test_invalid_metric_data_type(self) -> None:
        data = get_valid_incident_dict()
        data["metrics"]["error_rate"] = "very_high"
        with pytest.raises(ValidationError):
            IncidentInput.model_validate(data)

    def test_boolean_metric_value_rejected(self) -> None:
        data = get_valid_incident_dict()
        data["metrics"]["error_rate"] = True
        with pytest.raises(ValidationError):
            IncidentInput.model_validate(data)

    def test_valid_extra_custom_metrics_accepted(self) -> None:
        data = get_valid_incident_dict()
        data["metrics"]["db_pool_active_connections"] = 100
        data["metrics"]["queue_depth"] = 45.5
        incident = IncidentInput.model_validate(data)
        dumped = incident.metrics.to_dict()
        assert dumped["db_pool_active_connections"] == 100.0
        assert dumped["queue_depth"] == 45.5

    def test_invalid_extra_custom_metrics_rejected(self) -> None:
        data = get_valid_incident_dict()
        data["metrics"]["custom_negative_metric"] = -5
        with pytest.raises(ValidationError, match="cannot be negative"):
            IncidentInput.model_validate(data)

        data_bool = get_valid_incident_dict()
        data_bool["metrics"]["custom_bool_metric"] = False
        with pytest.raises(ValidationError, match="must be a numeric value"):
            IncidentInput.model_validate(data_bool)

    def test_empty_metrics_dict_rejected(self) -> None:
        data = get_valid_incident_dict()
        data["metrics"] = {}
        with pytest.raises(ValidationError, match="at least one valid metric"):
            IncidentInput.model_validate(data)


class TestInvestigationReportSchema:
    """Tests for structured output validation (Requirements 5D & 7.4-7.5)."""

    def test_valid_investigation_report(self) -> None:
        report_data = get_valid_report_dict()
        report = InvestigationReport.model_validate(report_data)
        assert report.incident_id == "INC-001"
        assert report.confidence.level == ConfidenceLevel.HIGH
        assert report.confidence.score == 0.85
        assert report.investigation_status == InvestigationStatus.COMPLETED
        assert report.is_mock is True

    def test_contradictory_confidence_score_and_level_rejected(self) -> None:
        with pytest.raises(ValidationError, match="too low for confidence level 'high'"):
            ConfidenceScore(
                score=0.2,
                level=ConfidenceLevel.HIGH,
                rationale="Low score but claimed high level.",
            )

    @pytest.mark.parametrize(
        ("score", "level", "should_pass"),
        [
            (0.0, ConfidenceLevel.LOW, True),
            (0.39, ConfidenceLevel.LOW, True),
            (0.40, ConfidenceLevel.LOW, False),
            (0.39, ConfidenceLevel.MEDIUM, False),
            (0.40, ConfidenceLevel.MEDIUM, True),
            (0.74, ConfidenceLevel.MEDIUM, True),
            (0.75, ConfidenceLevel.MEDIUM, False),
            (0.74, ConfidenceLevel.HIGH, False),
            (0.75, ConfidenceLevel.HIGH, True),
            (1.0, ConfidenceLevel.HIGH, True),
        ],
    )
    def test_confidence_score_and_level_boundaries(
        self,
        score: float,
        level: ConfidenceLevel,
        should_pass: bool,
    ) -> None:
        if should_pass:
            cs = ConfidenceScore(score=score, level=level, rationale="Valid boundary test rationale.")
            assert cs.score == score
            assert cs.level == level
        else:
            with pytest.raises(ValidationError):
                ConfidenceScore(score=score, level=level, rationale="Invalid boundary test rationale.")

    def test_whitespace_only_evidence_reference_rejected(self) -> None:
        with pytest.raises(ValidationError, match="cannot be empty or whitespace"):
            SupportingEvidence(
                source_type="log",
                reference="    ",
                explanation="Blank reference should fail validation.",
            )

    def test_invalid_investigation_response_missing_fields(self) -> None:
        report_data = get_valid_report_dict()
        del report_data["likely_root_cause"]
        with pytest.raises(ValidationError):
            InvestigationReport.model_validate(report_data)

    def test_invalid_evidence_source_type_rejected(self) -> None:
        report_data = get_valid_report_dict()
        report_data["supporting_evidence"][0]["source_type"] = "rumor"
        with pytest.raises(ValidationError):
            InvestigationReport.model_validate(report_data)
