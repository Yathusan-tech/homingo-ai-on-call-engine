"""FastAPI route modules for health, incidents, and synthetic monitoring."""

from __future__ import annotations

from .health import router as health_router
from .incidents import router as incidents_router
from .monitoring import router as monitoring_router

__all__ = [
    "health_router",
    "incidents_router",
    "monitoring_router",
]
