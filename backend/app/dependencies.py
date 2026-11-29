"""FastAPI dependency providers resolved from `request.app.state`."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Request
from sqlalchemy.orm import Session

from .database import DatabaseManager
from .services.ai_investigation_service import InvestigationService
from .services.human_review_service import HumanReviewService
from .services.monitoring_service import MonitoringService


def get_db(request: Request) -> Generator[Session, None, None]:
    """Yields a SQLAlchemy database session bound to the app's DatabaseManager."""
    db_manager: DatabaseManager = request.app.state.db_manager
    yield from db_manager.get_session()


def get_monitoring_service(request: Request) -> MonitoringService:
    """Returns the app's configured MonitoringService instance."""
    return request.app.state.monitoring_service


def get_investigation_service(request: Request) -> InvestigationService:
    """Returns the app's configured InvestigationService instance."""
    return request.app.state.investigation_service


def get_human_review_service(request: Request) -> HumanReviewService:
    """Returns the app's configured HumanReviewService instance."""
    return request.app.state.human_review_service
