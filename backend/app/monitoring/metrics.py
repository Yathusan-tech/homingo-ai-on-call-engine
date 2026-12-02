
"""Synthetic telemetry collection and configurable incident detection rules.

All telemetry in this module is locally generated synthetic data representing a
controlled test application. It never connects to external production infrastructure.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from threading import Lock

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..config import DetectionRuleConfig
from ..models.incident import IncidentSeverity


class ServiceHealthStatus(str, Enum):
    """Health classification for a monitored test service."""

    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


class ServiceTelemetrySnapshot(BaseModel):
    """Point-in-time synthetic telemetry snapshot for a single controlled service."""

    model_config = ConfigDict(extra="forbid")

    service: str
    health_status: ServiceHealthStatus
    error_rate: float = Field(..., ge=0.0, le=1.0)
    response_time_ms: float = Field(..., ge=0.0)
    cpu_usage_percent: float = Field(..., ge=0.0, le=100.0)
    memory_usage_percent: float = Field(..., ge=0.0, le=100.0)
    recent_logs: list[str]
    collected_at: datetime
    is_synthetic: bool = True

    def metrics_dict(self) -> dict[str, float]:
        """Returns numeric metrics formatted for Incident creation and AI investigation."""
        return {
            "error_rate": self.error_rate,
            "response_time_ms": self.response_time_ms,
            "cpu_usage_percent": self.cpu_usage_percent,
            "memory_usage_percent": self.memory_usage_percent,
        }


class ServiceStatusSummary(BaseModel):
    """Lightweight health summary returned by `GET /api/v1/monitoring/services`."""

    model_config = ConfigDict(extra="forbid")

    service: str
    health_status: ServiceHealthStatus
    error_rate: float
    response_time_ms: float
    active_incident_count: int = 0
    last_checked_at: datetime
    is_synthetic: bool = True


class MonitoringMetricsResponse(BaseModel):
    """Response schema for `GET /api/v1/monitoring/metrics`."""

    model_config = ConfigDict(extra="forbid")

    data_source: str = "synthetic_controlled_testbed"
    is_synthetic: bool = True
    collected_at: datetime
    services: list[ServiceTelemetrySnapshot]
    newly_detected_incidents: list[str] = Field(
        default_factory=list,
        description="Incident IDs created during this monitoring evaluation cycle.",
    )


class MonitoringServicesResponse(BaseModel):
    """Response schema for `GET /api/v1/monitoring/services`."""

    model_config = ConfigDict(extra="forbid")

    data_source: str = "synthetic_controlled_testbed"
    is_synthetic: bool = True
    checked_at: datetime
    services: list[ServiceStatusSummary]


class SyntheticTelemetryUpdate(BaseModel):
    """Payload for updating synthetic telemetry of a controlled test service (for testing/demos)."""

    model_config = ConfigDict(extra="forbid")

    service: str = Field(..., min_length=1, max_length=128)
    health_status: ServiceHealthStatus = ServiceHealthStatus.HEALTHY
    error_rate: float = Field(default=0.01, ge=0.0, le=1.0, allow_inf_nan=False)
    response_time_ms: float = Field(default=120.0, ge=0.0, allow_inf_nan=False)
    cpu_usage_percent: float = Field(default=35.0, ge=0.0, le=100.0, allow_inf_nan=False)
    memory_usage_percent: float = Field(default=48.0, ge=0.0, le=100.0, allow_inf_nan=False)
    recent_logs: list[str] = Field(
        default_factory=lambda: ["[SYNTHETIC] Request processed normally (HTTP 200)"]
    )

    @field_validator("service", mode="before")
    @classmethod
    def check_non_blank_service(cls, value: object) -> str:
        """Trim service names and reject empty or whitespace-only values."""
        if not isinstance(value, str):
            raise ValueError("Service name must be a string.")

        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Service name cannot be empty or whitespace only.")

        return cleaned

    @field_validator(
        "error_rate",
        "response_time_ms",
        "cpu_usage_percent",
        "memory_usage_percent",
        mode="before",
    )
    @classmethod
    def reject_boolean_metrics(cls, value: object) -> object:
        """Reject boolean values before numeric coercion."""
        if isinstance(value, bool):
            raise ValueError("Metric value must be numeric, not boolean.")
        return value

    @field_validator("recent_logs", mode="before")
    @classmethod
    def check_recent_logs(cls, value: object) -> list[str]:
        """Trim log entries and reject blank or non-string entries before mutating collector state."""
        if not isinstance(value, list):
            raise ValueError("recent_logs must be a list of strings.")

        cleaned_logs: list[str] = []
        for idx, item in enumerate(value):
            if not isinstance(item, str):
                raise ValueError(f"Log entry at index {idx} must be a string.")
            stripped = item.strip()
            if not stripped:
                raise ValueError(f"Log entry at index {idx} cannot be blank.")
            cleaned_logs.append(stripped)

        return cleaned_logs


class DetectedCondition(BaseModel):
    """Represents a triggered incident detection rule for a service."""

    condition_key: str
    rule_name: str
    service: str
    severity: IncidentSeverity
    description: str
    logs: list[str]
    metrics: dict[str, float]


def evaluate_service_telemetry(
    snapshot: ServiceTelemetrySnapshot,
    rules: DetectionRuleConfig,
) -> list[DetectedCondition]:
    """Evaluates a service's synthetic telemetry against configurable detection rules.

    Returns all distinct active rule breaches for the service. Each breach carries a
    deterministic `condition_key` (`<service>:<rule_name>`) used to prevent creating
    duplicate incidents while an incident for the same condition remains active.
    """
    triggered: list[DetectedCondition] = []
    metrics = snapshot.metrics_dict()
    logs = snapshot.recent_logs or [
        f"[SYNTHETIC] Telemetry anomaly observed on service '{snapshot.service}'."
    ]

    # Rule 1: Service Unavailable
    if snapshot.health_status == ServiceHealthStatus.UNAVAILABLE:
        triggered.append(
            DetectedCondition(
                condition_key=f"{snapshot.service}:service_unavailable",
                rule_name="service_unavailable",
                service=snapshot.service,
                severity=IncidentSeverity.CRITICAL,
                description=(
                    f"[Synthetic Alert] Service '{snapshot.service}' reported health_status='unavailable' "
                    f"(error_rate={snapshot.error_rate:.2f}, response_time_ms={snapshot.response_time_ms:.0f})."
                ),
                logs=logs,
                metrics=metrics,
            )
        )
        # When completely unavailable, avoid firing redundant latency/error sub-alerts
        # unless separate tracking is desired; returning the primary unavailable condition keeps alerts clean.
        return triggered

    # Rule 2: Elevated Error Rate
    if snapshot.error_rate >= rules.error_rate_threshold:
        severity = (
            IncidentSeverity.CRITICAL
            if snapshot.error_rate >= rules.critical_error_rate_threshold
            else IncidentSeverity.HIGH
        )
        triggered.append(
            DetectedCondition(
                condition_key=f"{snapshot.service}:elevated_error_rate",
                rule_name="elevated_error_rate",
                service=snapshot.service,
                severity=severity,
                description=(
                    f"[Synthetic Alert] Elevated error rate on '{snapshot.service}': "
                    f"{snapshot.error_rate:.2%} exceeds threshold {rules.error_rate_threshold:.2%}."
                ),
                logs=logs,
                metrics=metrics,
            )
        )

    # Rule 3: High Response Time
    if snapshot.response_time_ms >= rules.response_time_ms_threshold:
        severity = (
            IncidentSeverity.HIGH
            if snapshot.response_time_ms >= rules.high_response_time_ms_threshold
            else IncidentSeverity.MEDIUM
        )
        triggered.append(
            DetectedCondition(
                condition_key=f"{snapshot.service}:high_response_time",
                rule_name="high_response_time",
                service=snapshot.service,
                severity=severity,
                description=(
                    f"[Synthetic Alert] High response time on '{snapshot.service}': "
                    f"{snapshot.response_time_ms:.0f}ms exceeds threshold {rules.response_time_ms_threshold:.0f}ms."
                ),
                logs=logs,
                metrics=metrics,
            )
        )

    # Rule 4: Resource Saturation (CPU / Memory)
    if (
        snapshot.cpu_usage_percent >= rules.cpu_usage_threshold
        or snapshot.memory_usage_percent >= rules.memory_usage_threshold
    ):
        triggered.append(
            DetectedCondition(
                condition_key=f"{snapshot.service}:resource_saturation",
                rule_name="resource_saturation",
                service=snapshot.service,
                severity=IncidentSeverity.MEDIUM,
                description=(
                    f"[Synthetic Alert] Resource saturation on '{snapshot.service}' "
                    f"(CPU={snapshot.cpu_usage_percent:.1f}%, Memory={snapshot.memory_usage_percent:.1f}%)."
                ),
                logs=logs,
                metrics=metrics,
            )
        )

    return triggered


class SyntheticMonitoringCollector:
    """Thread-safe in-memory state store for controlled synthetic telemetry."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._services: dict[str, SyntheticTelemetryUpdate] = {}
        self.reset_defaults()

    def reset_defaults(self) -> None:
        """Initializes controlled baseline synthetic services safely."""
        defaults = {
            "auth-service": SyntheticTelemetryUpdate(
                service="auth-service",
                health_status=ServiceHealthStatus.HEALTHY,
                error_rate=0.005,
                response_time_ms=85.0,
                cpu_usage_percent=28.5,
                memory_usage_percent=42.0,
                recent_logs=[
                    "[SYNTHETIC] Token validation succeeded in 12ms",
                    "[SYNTHETIC] Health check OK on auth-service",
                ],
            ),
            "payment-api": SyntheticTelemetryUpdate(
                service="payment-api",
                health_status=ServiceHealthStatus.HEALTHY,
                error_rate=0.01,
                response_time_ms=190.0,
                cpu_usage_percent=36.0,
                memory_usage_percent=51.5,
                recent_logs=[
                    "[SYNTHETIC] Payment authorization completed (HTTP 200)",
                    "[SYNTHETIC] Ledger write committed in 34ms",
                ],
            ),
            "order-worker": SyntheticTelemetryUpdate(
                service="order-worker",
                health_status=ServiceHealthStatus.HEALTHY,
                error_rate=0.0,
                response_time_ms=110.0,
                cpu_usage_percent=22.0,
                memory_usage_percent=39.0,
                recent_logs=[
                    "[SYNTHETIC] Order fulfillment batch processed (25 items)",
                ],
            ),
        }

        with self._lock:
            self._services = defaults

    def upsert_service_state(
        self, update: SyntheticTelemetryUpdate
    ) -> ServiceTelemetrySnapshot:
        """Updates synthetic telemetry safely for a controlled test service."""
        key = update.service.strip()
        normalized = update.model_copy(update={"service": key})

        with self._lock:
            self._services[key] = normalized
            return self._to_snapshot(normalized, datetime.now(timezone.utc))

    def collect_snapshots(self) -> list[ServiceTelemetrySnapshot]:
        """Returns a consistent point-in-time set of synthetic snapshots."""
        with self._lock:
            now = datetime.now(timezone.utc)
            return [
                self._to_snapshot(state, now)
                for _, state in sorted(
                    self._services.items(), key=lambda item: item[0]
                )
            ]

    @staticmethod
    def _to_snapshot(
        state: SyntheticTelemetryUpdate, timestamp: datetime
    ) -> ServiceTelemetrySnapshot:
        return ServiceTelemetrySnapshot(
            service=state.service,
            health_status=state.health_status,
            error_rate=state.error_rate,
            response_time_ms=state.response_time_ms,
            cpu_usage_percent=state.cpu_usage_percent,
            memory_usage_percent=state.memory_usage_percent,
            recent_logs=list(state.recent_logs),
            collected_at=timestamp,
            is_synthetic=True,
        )
