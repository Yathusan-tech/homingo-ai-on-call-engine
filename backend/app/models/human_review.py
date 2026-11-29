"""SQLAlchemy ORM entity and Pydantic schemas for Human-in-the-Loop review persistence.

Audit-Trail Design:
- Every review submission inserts a new immutable row into `human_review_decisions`
  (append-only audit log). Historical decisions are never overwritten or deleted.
- Each record snapshots the immutable AI recommendation text, priority, and safety note
  alongside the linked `incident_id`, `investigation_report_id`, `investigation_attempt`,
  `recommendation_index`, and deterministic `recommendation_id`.
- Recording a decision is strictly advisory: it NEVER executes shell commands,
  restarts services, or triggers automated remediation.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base
from .incident import utc_now

REVIEW_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
REVIEWER_DISALLOWED_CTRL_PATTERN = re.compile(r"[\x00-\x1f\x7f]")

REVIEWER_MIN_LENGTH = 2
REVIEWER_MAX_LENGTH = 80
NOTES_MAX_LENGTH = 1000


def validate_review_id_format(review_id: str) -> str:
    """Validates and normalizes a review ID string."""
    cleaned = review_id.strip()
    if not cleaned or not REVIEW_ID_PATTERN.match(cleaned):
        raise ValueError(
            "review_id must be 1-64 characters containing only letters, digits, '.', '_', or '-'."
        )
    return cleaned


class ReviewDecision(str, Enum):
    """Allowed human review decisions for an advisory AI recommendation."""

    APPROVED = "approved"
    REJECTED = "rejected"


class HumanReviewORM(Base):
    """Persistent append-only SQLite audit log of human review decisions."""

    __tablename__ = "human_review_decisions"
    __table_args__ = (
        CheckConstraint(
            "decision IN ('approved', 'rejected')",
            name="ck_human_review_decision_valid",
        ),
        CheckConstraint(
            "recommendation_index >= 0",
            name="ck_human_review_rec_index_non_negative",
        ),
        Index("ix_human_review_incident_created", "incident_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    review_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    incident_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("incidents.incident_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    investigation_report_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("investigation_reports.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    investigation_attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    recommendation_index: Mapped[int] = mapped_column(Integer, nullable=False)
    recommendation_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    recommendation_text: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation_priority: Mapped[str] = mapped_column(String(32), nullable=False)
    recommendation_safety_note: Mapped[str] = mapped_column(Text, nullable=False)
    decision: Mapped[str] = mapped_column(String(16), nullable=False)
    reviewer: Mapped[str] = mapped_column(String(80), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )


class HumanReviewCreate(BaseModel):
    """Request payload for recording a human approval or rejection decision."""

    model_config = ConfigDict(extra="forbid")

    recommendation_index: int | None = Field(
        default=None,
        ge=0,
        description="0-based index of the recommendation in the current persisted investigation report.",
    )
    recommendation_id: str | None = Field(
        default=None,
        min_length=5,
        max_length=64,
        description="Stable recommendation identifier from the persisted investigation report.",
    )
    decision: ReviewDecision = Field(
        ...,
        description="Exact human decision: 'approved' or 'rejected'.",
    )
    reviewer: str = Field(
        ...,
        description="Reviewer name or on-call label (2-80 characters).",
    )
    notes: str | None = Field(
        default=None,
        description="Optional review rationale or follow-up notes (max 1000 characters).",
    )

    @field_validator("recommendation_id", mode="before")
    @classmethod
    def clean_recommendation_id(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("recommendation_id must be a string.")
        cleaned = value.strip()
        if not cleaned:
            return None
        return cleaned

    @field_validator("decision", mode="before")
    @classmethod
    def validate_exact_decision(cls, value: object) -> object:
        if isinstance(value, ReviewDecision):
            return value
        if not isinstance(value, str):
            raise ValueError("decision must be exactly 'approved' or 'rejected'.")
        if value not in (ReviewDecision.APPROVED.value, ReviewDecision.REJECTED.value):
            raise ValueError("decision must be exactly 'approved' or 'rejected'.")
        return value

    @field_validator("reviewer", mode="before")
    @classmethod
    def validate_reviewer_label(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("reviewer must be a string.")
        cleaned = value.strip()
        if len(cleaned) < REVIEWER_MIN_LENGTH:
            raise ValueError(
                f"reviewer label must be at least {REVIEWER_MIN_LENGTH} non-whitespace characters."
            )
        if len(cleaned) > REVIEWER_MAX_LENGTH:
            raise ValueError(
                f"reviewer label must be at most {REVIEWER_MAX_LENGTH} characters."
            )
        if REVIEWER_DISALLOWED_CTRL_PATTERN.search(cleaned):
            raise ValueError("reviewer label cannot contain control characters or newlines.")
        return cleaned

    @field_validator("notes", mode="before")
    @classmethod
    def validate_notes(cls, value: object) -> str | None:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("notes must be a string.")
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > NOTES_MAX_LENGTH:
            raise ValueError(f"notes must be at most {NOTES_MAX_LENGTH} characters.")
        return cleaned

    @model_validator(mode="after")
    def require_recommendation_reference(self) -> HumanReviewCreate:
        if self.recommendation_index is None and self.recommendation_id is None:
            raise ValueError(
                "Either recommendation_index or recommendation_id must be provided."
            )
        return self


class HumanReviewResponse(BaseModel):
    """Persisted human review decision returned by the REST API."""

    model_config = ConfigDict(extra="forbid")

    review_id: str
    incident_id: str
    investigation_report_id: int
    investigation_attempt: int
    recommendation_index: int
    recommendation_id: str
    recommendation_text: str
    recommendation_priority: str
    recommendation_safety_note: str
    decision: ReviewDecision
    reviewer: str
    notes: str | None = None
    created_at: datetime
    remediation_executed: Literal[False] = False

    @classmethod
    def from_orm_record(cls, record: HumanReviewORM) -> HumanReviewResponse:
        created = record.created_at
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        return cls(
            review_id=record.review_id,
            incident_id=record.incident_id,
            investigation_report_id=record.investigation_report_id,
            investigation_attempt=record.investigation_attempt,
            recommendation_index=record.recommendation_index,
            recommendation_id=record.recommendation_id,
            recommendation_text=record.recommendation_text,
            recommendation_priority=record.recommendation_priority,
            recommendation_safety_note=record.recommendation_safety_note,
            decision=ReviewDecision(record.decision),
            reviewer=record.reviewer,
            notes=record.notes,
            created_at=created,
            remediation_executed=False,
        )


class HumanReviewHistoryResponse(BaseModel):
    """Audit trail of all human review decisions for an incident's investigation."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str
    investigation_report_id: int
    investigation_attempt: int
    total_reviews: int = Field(ge=0)
    reviews: list[HumanReviewResponse]
    latest_decisions: dict[str, HumanReviewResponse]
    advisory_only: Literal[True] = True
