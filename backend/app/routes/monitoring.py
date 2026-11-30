
"""Monitoring and synthetic telemetry API routes (`/api/v1/monitoring`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..dependencies import get_db, get_monitoring_service
from ..monitoring.metrics import (
    MonitoringMetricsResponse,
    MonitoringServicesResponse,
    ServiceTelemetrySnapshot,
    SyntheticTelemetryUpdate,
)
from ..services.incident_service import IncidentPersistenceError
from ..services.monitoring_service import MonitoringService

router = APIRouter(prefix="/api/v1/monitoring", tags=["Monitoring"])


class SimulationUpdateResponse(BaseModel):
    """Response returned when updating synthetic telemetry state for a test service."""

    is_synthetic: bool = True
    snapshot: ServiceTelemetrySnapshot
    newly_detected_incidents: list[str]


def _handle_incident_persistence_error(exc: IncidentPersistenceError) -> None:
    """Convert incident database errors into a safe HTTP 500 response."""
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail=str(exc),
    ) from exc


@router.get(
    "/metrics",
    response_model=MonitoringMetricsResponse,
    summary="Collect synthetic service metrics and evaluate detection rules",
)
def get_monitoring_metrics(
    evaluate_rules: bool = Query(
        default=True,
        description="Whether to evaluate incident detection rules on this telemetry cycle.",
    ),
    db: Session = Depends(get_db),
    monitoring_service: MonitoringService = Depends(get_monitoring_service),
) -> MonitoringMetricsResponse:
    """Returns current synthetic metrics and logs across monitored services.

    When `evaluate_rules=true` (the default), active threshold breaches create incident
    records while suppressing duplicate incidents for already-active conditions.
    """
    try:
        return monitoring_service.collect_and_evaluate(
            session=db,
            evaluate_rules=evaluate_rules,
        )
    except IncidentPersistenceError as exc:
        _handle_incident_persistence_error(exc)


@router.get(
    "/services",
    response_model=MonitoringServicesResponse,
    summary="Get health summaries for monitored services",
)
def get_monitored_services(
    db: Session = Depends(get_db),
    monitoring_service: MonitoringService = Depends(get_monitoring_service),
) -> MonitoringServicesResponse:
    """Returns health status and active incident counts for all controlled test services."""
    try:
        return monitoring_service.get_services_status(session=db)
    except IncidentPersistenceError as exc:
        _handle_incident_persistence_error(exc)


@router.post(
    "/simulate",
    response_model=SimulationUpdateResponse,
    summary="Update synthetic telemetry state for a controlled test service",
)
def simulate_service_telemetry(
    payload: SyntheticTelemetryUpdate,
    evaluate_rules: bool = Query(
        default=True,
        description="Immediately evaluate incident detection rules after state update.",
    ),
    db: Session = Depends(get_db),
    monitoring_service: MonitoringService = Depends(get_monitoring_service),
) -> SimulationUpdateResponse:
    """Updates synthetic telemetry for a controlled test service to simulate incidents locally."""
    try:
        snapshot, created_ids = monitoring_service.update_synthetic_service(
            session=db,
            update=payload,
            evaluate_rules=evaluate_rules,
        )
    except IncidentPersistenceError as exc:
        _handle_incident_persistence_error(exc)

    return SimulationUpdateResponse(
        is_synthetic=True,
        snapshot=snapshot,
        newly_detected_incidents=created_ids,
    )
