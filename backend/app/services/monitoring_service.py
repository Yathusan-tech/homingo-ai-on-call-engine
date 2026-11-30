
"""Monitoring orchestration service with non-duplicate incident detection."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from ..config import DetectionRuleConfig
from ..models.incident import IncidentCreate, IncidentStatus
from ..monitoring.metrics import (
    MonitoringMetricsResponse,
    MonitoringServicesResponse,
    ServiceStatusSummary,
    ServiceTelemetrySnapshot,
    SyntheticMonitoringCollector,
    SyntheticTelemetryUpdate,
    evaluate_service_telemetry,
)
from .incident_service import IncidentService


class MonitoringService:
    """Coordinates synthetic telemetry collection, rule evaluation, and deduplicated alerting.

    Note: Creating an incident from a detection rule intentionally does NOT
    auto-trigger the AI Investigation Engine or execute any automatic remediation.
    """

    def __init__(
        self,
        collector: SyntheticMonitoringCollector | None = None,
        rules: DetectionRuleConfig | None = None,
    ) -> None:
        self.collector = collector or SyntheticMonitoringCollector()
        self.rules = rules or DetectionRuleConfig()

    def collect_and_evaluate(
        self,
        session: Session,
        evaluate_rules: bool = True,
    ) -> MonitoringMetricsResponse:
        """Collects synthetic service metrics and optionally runs incident detection rules."""
        snapshots = self.collector.collect_snapshots()
        created_ids: list[str] = []

        if evaluate_rules:
            created_ids = self._evaluate_snapshots(session, snapshots)

        collected_at = snapshots[0].collected_at if snapshots else datetime.now(timezone.utc)
        return MonitoringMetricsResponse(
            collected_at=collected_at,
            services=snapshots,
            newly_detected_incidents=created_ids,
        )

    def get_services_status(self, session: Session) -> MonitoringServicesResponse:
        """Returns health summaries and active incident counts for all monitored services."""
        snapshots = self.collector.collect_snapshots()
        active_counts = IncidentService.count_active_incidents_by_service(session)
        now = snapshots[0].collected_at if snapshots else datetime.now(timezone.utc)

        summaries = [
            ServiceStatusSummary(
                service=snap.service,
                health_status=snap.health_status,
                error_rate=snap.error_rate,
                response_time_ms=snap.response_time_ms,
                active_incident_count=active_counts.get(snap.service, 0),
                last_checked_at=snap.collected_at,
                is_synthetic=True,
            )
            for snap in snapshots
        ]
        return MonitoringServicesResponse(
            checked_at=now,
            services=summaries,
        )

    def update_synthetic_service(
        self,
        session: Session,
        update: SyntheticTelemetryUpdate,
        evaluate_rules: bool = True,
    ) -> tuple[ServiceTelemetrySnapshot, list[str]]:
        """Updates synthetic telemetry for a controlled test service and evaluates rules."""
        snapshot = self.collector.upsert_service_state(update)
        created_ids: list[str] = []

        if evaluate_rules:
            created_ids = self._evaluate_snapshots(session, [snapshot])

        return snapshot, created_ids

    def _evaluate_snapshots(
        self,
        session: Session,
        snapshots: list[ServiceTelemetrySnapshot],
    ) -> list[str]:
        """Evaluates snapshots against detection rules without duplicating active incidents."""
        newly_created_ids: list[str] = []

        for snapshot in snapshots:
            conditions = evaluate_service_telemetry(snapshot, self.rules)

            for condition in conditions:
                existing_active = IncidentService.find_active_incident_by_condition(
                    session=session,
                    condition_key=condition.condition_key,
                )

                if existing_active is not None:
                    # An active incident already exists for this condition.
                    continue

                created = IncidentService.create_incident_if_condition_absent(
                    session=session,
                    payload=IncidentCreate(
                        service=condition.service,
                        severity=condition.severity,
                        status=IncidentStatus.DETECTED,
                        description=condition.description,
                        timestamp=snapshot.collected_at,
                        logs=condition.logs,
                        metrics=condition.metrics,
                    ),
                    condition_key=condition.condition_key,
                )

                # Another concurrent request may have inserted the incident first.
                if created is not None:
                    newly_created_ids.append(created.incident_id)

        return newly_created_ids
