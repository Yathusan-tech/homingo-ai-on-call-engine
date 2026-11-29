"""SQLAlchemy ORM entity and Pydantic response schema for persisted AI Investigation Reports."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base
from .incident import utc_now

# Ensure repository root is on sys.path so `ai_engine` imports cleanly
_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ai_engine import (  # noqa: E402
    ConfidenceScore,
    InvestigationReport,
    InvestigationStatus,
    RecommendedAction,
    SupportingEvidence,
)


class InvestigationReportORM(Base):
    """Persistent SQLite storage for AI Investigation Reports linked 1-to-1 with Incidents.

    Design for repeated investigations:
    - Enforces a `UNIQUE` foreign key on `incident_id` (`incidents.incident_id`, ON DELETE CASCADE)
      so `GET /api/v1/incidents/{incident_id}/investigation` always resolves unambiguously.
    - Explicit re-investigations via `POST /api/v1/incidents/{incident_id}/investigate` replace
      the stored report atomically, preserving `created_at`, advancing `updated_at`, and
      incrementing `attempt_count`.
    """

    __tablename__ = "investigation_reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.incident_id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    incident_summary: Mapped[str] = mapped_column(Text, nullable=False)
    likely_root_cause: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_json: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_evidence_json: Mapped[str] = mapped_column(Text, nullable=False)
    recommended_actions_json: Mapped[str] = mapped_column(Text, nullable=False)
    uncertainty: Mapped[str] = mapped_column(Text, nullable=False)
    investigation_status: Mapped[str] = mapped_column(String(64), nullable=False)
    is_mock: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )


def compute_recommendation_id(
    incident_id: str,
    recommendation_index: int,
    action: RecommendedAction,
) -> str:
    """Computes a deterministic, incident-scoped recommendation identifier.

    Binding the hash to `(incident_id, index, priority, action, safety_note)` guarantees
    that a recommendation reference from one incident can never accidentally match a
    recommendation belonging to another incident or another slot.
    """
    canonical = (
        f"{incident_id}|{recommendation_index}|{action.priority}|"
        f"{action.action}|{action.safety_note}"
    )
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:12].upper()
    return f"REC-{recommendation_index:02d}-{digest}"


class PersistedInvestigationResponse(BaseModel):
    """API response combining the validated `ai_engine.InvestigationReport` with persistence metadata."""

    model_config = ConfigDict(extra="forbid")

    investigation_id: int = Field(ge=1)
    incident_id: str
    incident_summary: str
    likely_root_cause: str
    confidence: ConfidenceScore
    supporting_evidence: list[SupportingEvidence]
    recommended_actions: list[RecommendedAction]
    recommendation_ids: list[str]
    uncertainty: str
    investigation_status: InvestigationStatus
    is_mock: bool
    attempt_count: int = Field(default=1, ge=1)
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_orm_record(cls, record: InvestigationReportORM) -> PersistedInvestigationResponse:
        """Deserializes and re-validates a persisted SQLite record via `ai_engine.InvestigationReport`."""
        report = InvestigationReport.model_validate(
            {
                "incident_id": record.incident_id,
                "incident_summary": record.incident_summary,
                "likely_root_cause": record.likely_root_cause,
                "confidence": json.loads(record.confidence_json),
                "supporting_evidence": json.loads(record.supporting_evidence_json),
                "recommended_actions": json.loads(record.recommended_actions_json),
                "uncertainty": record.uncertainty,
                "investigation_status": record.investigation_status,
                "is_mock": bool(record.is_mock),
            }
        )
        created = record.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        updated = record.updated_at
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)

        rec_ids = [
            compute_recommendation_id(report.incident_id, idx, act)
            for idx, act in enumerate(report.recommended_actions)
        ]

        return cls(
            investigation_id=record.id,
            incident_id=report.incident_id,
            incident_summary=report.incident_summary,
            likely_root_cause=report.likely_root_cause,
            confidence=report.confidence,
            supporting_evidence=report.supporting_evidence,
            recommended_actions=report.recommended_actions,
            recommendation_ids=rec_ids,
            uncertainty=report.uncertainty,
            investigation_status=report.investigation_status,
            is_mock=report.is_mock,
            attempt_count=record.attempt_count,
            created_at=created,
            updated_at=updated,
        )
