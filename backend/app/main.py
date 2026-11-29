"""FastAPI application factory and entrypoint for AI On-Call Engineer Backend."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import BackendConfig
from .database import DatabaseManager
from .models import human_review as _human_review_models  # noqa: F401 - registers human review table
from .models import incident as _incident_models  # noqa: F401 - registers ORM table metadata
from .models import investigation as _investigation_models  # noqa: F401 - registers investigation table
from .routes import health_router, incidents_router, monitoring_router
from .runtime_diagnostics import install_uvicorn_signal_diagnostics
from .services.ai_investigation_service import InvestigationService
from .services.human_review_service import HumanReviewService
from .services.monitoring_service import MonitoringService

logger = logging.getLogger("uvicorn.error")
install_uvicorn_signal_diagnostics()


def create_app(
    config: BackendConfig | None = None,
    monitoring_service: MonitoringService | None = None,
    investigation_service: InvestigationService | None = None,
    human_review_service: HumanReviewService | None = None,
) -> FastAPI:
    """Creates and configures the modular FastAPI backend application.

    Args:
        config: Optional BackendConfig override (useful for isolated SQLite test databases).
        monitoring_service: Optional MonitoringService override.
        investigation_service: Optional InvestigationService override for testing.
        human_review_service: Optional HumanReviewService override for testing.
    """
    cfg = config or BackendConfig.from_env()
    db_manager = DatabaseManager(cfg.database_url)
    mon_service = monitoring_service or MonitoringService(rules=cfg.detection_rules)
    inv_service = investigation_service or InvestigationService()
    review_service = human_review_service or HumanReviewService()

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        application.state.db_manager.create_tables()
        logger.info("AI On-Call Engineer backend initialized (SQLite ready).")
        yield
        logger.info("AI On-Call Engineer backend shutting down (disposing SQLite engine).")
        application.state.db_manager.engine.dispose()

    application = FastAPI(
        title=cfg.app_title,
        version=cfg.app_version,
        description=(
            "Modular FastAPI backend for **Homingo — The AI On-Call Engineer** "
            "(Hack Days 2026 — Challenge B3). Provides persistent SQLite incident management, "
            "controlled synthetic service monitoring, deduplicated incident detection, "
            "evidence-grounded AI investigation reports via `ai_engine`, and append-only "
            "Human-in-the-Loop approval/rejection audit history."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    application.state.config = cfg
    application.state.db_manager = db_manager
    application.state.monitoring_service = mon_service
    application.state.investigation_service = inv_service
    application.state.human_review_service = review_service

    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    application.include_router(health_router)
    application.include_router(incidents_router)
    application.include_router(monitoring_router)

    return application


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.app.main:app", host="127.0.0.1", port=8000)
