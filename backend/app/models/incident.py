"""SQLAlchemy ORM entity and Pydantic request/response schemas for Incidents."""

from __future__ import annotations

import json
import math
import re
import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import DateTime, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base

INCIDENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$")


class IncidentSeverity(str, Enum):
    """Supported incident severity levels."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class IncidentStatus(str, Enum):
    """Lifecycle states of an incident in the backend."""

    DETECTED = "detected"
    INVESTIGATING = "investigating"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


ACTIVE_INCIDENT_STATUSES = (
    IncidentStatus.DETECTED.value,
    IncidentStatus.INVESTIGATING.value,
)


def generate_incident_id() -> str:
    """Generates a unique, URL-safe incident identifier (e.g., INC-A1B2C3D4)."""
    return f"INC-{uuid.uuid4().hex[:8].upper()}"


def utc_now() -> datetime:
    """Returns timezone-aware current UTC timestamp."""
    return datetime.now(timezone.utc)


class IncidentORM(Base):
    """Persistent SQLite representation of a software incident."""

    __tablename__ = "incidents"

    incident_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    service: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=IncidentStatus.DETECTED.value,
        index=True,
    )
    description: Mapped[str] = mapped_column(Text, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    logs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    metrics_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    condition_key: Mapped[str | None] = mapped_column(String(192), nullable=True, index=True)
    __table_args__ = (
        Index(
            "uq_incidents_active_condition_key",
            "condition_key",
            unique=True,
            sqlite_where=text(
                "condition_key IS NOT NULL "
                "AND status IN ('detected', 'investigating')"
            ),
        ),
    )
    @property
    def logs(self) -> list[str]:
        return json.loads(self.logs_json)

    @logs.setter
    def logs(self, value: list[str]) -> None:
        self.logs_json = json.dumps(value)

    @property
    def metrics(self) -> dict[str, float]:
        return json.loads(self.metrics_json)

    @metrics.setter
    def metrics(self, value: dict[str, float]) -> None:
        self.metrics_json = json.dumps(value)


def validate_incident_id_format(incident_id: str) -> str:
    """Validates that an incident_id is non-blank and safe for URL routing."""
    cleaned = incident_id.strip()
    if not INCIDENT_ID_PATTERN.match(cleaned):
        raise ValueError(
            "Invalid incident_id format. Must be 2-64 alphanumeric characters, hyphens, or underscores."
        )
    return cleaned


class IncidentCreate(BaseModel):
    """Request payload for creating a new incident (`POST /api/v1/incidents`)."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str | None = Field(
        default=None,
        description="Optional custom unique incident ID. Auto-generated if omitted.",
    )
    service: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Name of the affected service.",
    )
    severity: IncidentSeverity = Field(
        ...,
        description="Incident severity: low, medium, high, or critical.",
    )
    status: IncidentStatus = Field(
        default=IncidentStatus.DETECTED,
        description="Initial incident status (defaults to 'detected').",
    )
    description: str = Field(
        ...,
        min_length=3,
        max_length=2000,
        description="Human-readable summary of the detected failure or alert.",
    )
    timestamp: datetime | None = Field(
        default=None,
        description="Optional incident timestamp (defaults to current UTC time).",
    )
    logs: list[str] = Field(
        default_factory=list,
        description="Associated application log lines captured around the incident.",
    )
    metrics: dict[str, float] = Field(
        default_factory=dict,
        description="Associated numeric operational metrics.",
    )

    @field_validator("incident_id", mode="before")
    @classmethod
    def check_optional_incident_id(cls, value: Any) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("incident_id must be a string.")
        return validate_incident_id_format(value)

    @field_validator("service", "description", mode="before")
    @classmethod
    def check_non_blank_text(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("Field must be a string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned

    @field_validator("severity", "status", mode="before")
    @classmethod
    def normalize_enums(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("logs", mode="before")
    @classmethod
    def check_logs(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            raise ValueError("logs must be a list of strings.")
        cleaned_logs: list[str] = []
        for idx, item in enumerate(value):
            if not isinstance(item, str):
                raise ValueError(f"Log entry at index {idx} must be a string.")
            stripped = item.strip()
            if not stripped:
                raise ValueError(f"Log entry at index {idx} cannot be blank.")
            cleaned_logs.append(stripped)
        return cleaned_logs

    @field_validator("metrics", mode="before")
    @classmethod
    def check_metrics(cls, value: Any) -> dict[str, float]:
        if not isinstance(value, dict):
            raise ValueError("metrics must be a dictionary of numeric values.")
        validated: dict[str, float] = {}
        for key, val in value.items():
            if not isinstance(key, str) or not key.strip():
                raise ValueError("Metric keys must be non-empty strings.")
            normalized_key = key.strip()
            if normalized_key in validated:
                raise ValueError(
                    f"Duplicate metric key '{normalized_key}' after trimming whitespace."
                )
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise ValueError(f"Metric '{normalized_key}' must be a numeric value.")
            try:
                numeric_val = float(val)
            except OverflowError as exc:
                raise ValueError(
                    f"Metric '{normalized_key}' cannot be NaN or infinite."
                ) from exc
            if math.isnan(numeric_val) or math.isinf(numeric_val):
                raise ValueError(f"Metric '{normalized_key}' cannot be NaN or infinite.")
            if numeric_val < 0.0:
                raise ValueError(f"Metric '{normalized_key}' cannot be negative.")
            if normalized_key == "error_rate" and not (0.0 <= numeric_val <= 1.0):
                raise ValueError("Metric 'error_rate' must be between 0.0 and 1.0.")
            if normalized_key in ("cpu_usage_percent", "memory_usage_percent") and not (
                0.0 <= numeric_val <= 100.0
            ):
                raise ValueError(
                    f"Metric '{normalized_key}' must be between 0.0 and 100.0."
                )
            validated[normalized_key] = numeric_val
        return validated


class IncidentStatusUpdate(BaseModel):
    """Request payload for updating an incident's lifecycle status."""

    model_config = ConfigDict(extra="forbid")

    status: IncidentStatus = Field(
        ...,
        description="New status: detected, investigating, resolved, or dismissed.",
    )

    @field_validator("status", mode="before")
    @classmethod
    def normalize_status(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value


class IncidentResponse(BaseModel):
    """Serialized incident response returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    incident_id: str
    service: str
    severity: IncidentSeverity
    status: IncidentStatus
    description: str
    timestamp: datetime
    logs: list[str]
    metrics: dict[str, float]

    @classmethod
    def from_orm_record(cls, record: IncidentORM) -> IncidentResponse:
        ts = record.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        return cls(
            incident_id=record.incident_id,
            service=record.service,
            severity=IncidentSeverity(record.severity),
            status=IncidentStatus(record.status),
            description=record.description,
            timestamp=ts,
            logs=record.logs,
            metrics=record.metrics,
        )
