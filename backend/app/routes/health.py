"""Health check endpoints (`/health` and `/api/v1/health`)."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..dependencies import get_db
from ..services.ai_investigation_service import AIInvestigationBridge

router = APIRouter(tags=["Health"])


class HealthResponse(BaseModel):
    """Health check payload returned by `/health` and `/api/v1/health`."""

    status: str
    service: str
    version: str
    database: str
    ai_engine_ready: bool
    monitoring_mode: str
    timestamp: datetime


def _build_health_response(request: Request, db: Session) -> HealthResponse:
    db_status = "connected"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    overall = "healthy" if db_status == "connected" else "degraded"
    return HealthResponse(
        status=overall,
        service=request.app.title,
        version=request.app.version,
        database=db_status,
        ai_engine_ready=AIInvestigationBridge.is_engine_available(),
        monitoring_mode="synthetic",
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/health", response_model=HealthResponse, summary="Root service health check")
def root_health_check(
    request: Request,
    db: Session = Depends(get_db),
) -> HealthResponse:
    """Returns backend service health, SQLite connectivity, and AI engine readiness."""
    return _build_health_response(request, db)


@router.get("/api/v1/health", response_model=HealthResponse, summary="Versioned API health check")
def api_v1_health_check(
    request: Request,
    db: Session = Depends(get_db),
) -> HealthResponse:
    """Returns backend service health on the versioned `/api/v1` prefix."""
    return _build_health_response(request, db)
