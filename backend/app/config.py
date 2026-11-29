"""Configuration management for the AI On-Call Engineer FastAPI backend."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BACKEND_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SQLITE_PATH = BACKEND_ROOT / "data" / "oncall_backend.db"


def _default_sqlite_url() -> str:
    DEFAULT_SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"


@dataclass(frozen=True)
class DetectionRuleConfig:
    """Configurable thresholds for synthetic monitoring incident detection."""

    error_rate_threshold: float = 0.10
    critical_error_rate_threshold: float = 0.50
    response_time_ms_threshold: float = 1500.0
    high_response_time_ms_threshold: float = 3000.0
    cpu_usage_threshold: float = 90.0
    memory_usage_threshold: float = 90.0


@dataclass(frozen=True)
class BackendConfig:
    """Runtime settings for the FastAPI backend application."""

    app_title: str = "AI On-Call Engineer Backend API"
    app_version: str = "0.2.0"
    database_url: str = field(default_factory=_default_sqlite_url)
    cors_origins: list[str] = field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )
    detection_rules: DetectionRuleConfig = field(default_factory=DetectionRuleConfig)

    @classmethod
    def from_env(cls) -> BackendConfig:
        """Loads backend configuration from environment variables with safe defaults."""
        db_url = (os.getenv("BACKEND_DATABASE_URL") or "").strip() or _default_sqlite_url()

        raw_origins = (os.getenv("BACKEND_CORS_ORIGINS") or "").strip()
        if raw_origins:
            origins = [o.strip() for o in raw_origins.split(",") if o.strip()]
        else:
            origins = [
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "http://localhost:5173",
                "http://127.0.0.1:5173",
            ]

        error_threshold = _parse_float(os.getenv("DETECT_ERROR_RATE_THRESHOLD"), 0.10)
        latency_threshold = _parse_float(os.getenv("DETECT_RESPONSE_TIME_MS_THRESHOLD"), 1500.0)
        cpu_threshold = _parse_float(os.getenv("DETECT_CPU_THRESHOLD"), 90.0)
        mem_threshold = _parse_float(os.getenv("DETECT_MEMORY_THRESHOLD"), 90.0)

        rules = DetectionRuleConfig(
            error_rate_threshold=error_threshold,
            response_time_ms_threshold=latency_threshold,
            cpu_usage_threshold=cpu_threshold,
            memory_usage_threshold=mem_threshold,
        )
        return cls(
            database_url=db_url,
            cors_origins=origins,
            detection_rules=rules,
        )


def _parse_float(raw: str | None, fallback: float) -> float:
    if raw is None or not raw.strip():
        return fallback
    try:
        val = float(raw.strip())
        return val if val >= 0 else fallback
    except ValueError:
        return fallback
