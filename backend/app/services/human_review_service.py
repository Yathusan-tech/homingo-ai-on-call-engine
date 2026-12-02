"""Service layer for Human-in-the-Loop review persistence and audit-trail queries.

Safety & Integrity Guarantees:
1. Advisory-only: approving or rejecting a recommendation strictly records a human
   decision in SQLite (`human_review_decisions`). It NEVER runs commands, restarts
   services, alters infrastructure, or triggers automated remediation.
2. Immutable AI report: the persisted `investigation_reports` row is never modified
   when human reviews are recorded.
3. Append-only audit trail: every review submission creates a new row with a unique
   `review_id` and monotonic sequence `id`; previous decisions are never overwritten.
4. Strict ownership validation: every review must reference an existing incident,
   an existing persisted investigation for that incident, and a recommendation that
   actually belongs to that investigation.
5. Concurrency safe: a thread lock combined with SQLite busy_timeout ensures
   simultaneous submissions never corrupt data or lose audit entries.
"""

from __future__ import annotations

import json
import threading
import uuid

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..models.human_review import (
    HumanReviewCreate,
    HumanReviewHistoryResponse,
    HumanReviewORM,
    HumanReviewResponse,
    validate_review_id_format,
)
from ..models.incident import utc_now, validate_incident_id_format
from ..models.investigation import (
    InvestigationReportORM,
    PersistedInvestigationResponse,
)
from .ai_investigation_service import (
    InvestigationNotFoundError,
    InvestigationPersistenceError,
)
from .incident_service import (
    IncidentService,
    InvalidIncidentIdError,
)


class InvalidReviewIdError(Exception):
    """Raised when a review_id path parameter is malformed (HTTP 422)."""


class InvalidRecommendationReferenceError(Exception):
    """Raised when a recommendation reference does not belong to the incident's investigation (HTTP 422)."""


class ReviewNotFoundError(Exception):
    """Raised when a review record does not exist or does not belong to the specified incident (HTTP 404)."""


class ReviewPersistenceError(Exception):
    """Raised when reading or writing human review decisions in SQLite fails (HTTP 500)."""


class HumanReviewService:
    """Manages append-only human review decisions for AI-recommended actions."""

    def __init__(self) -> None:
        self._write_lock = threading.Lock()

    @staticmethod
    def _validate_incident_id(incident_id: str) -> str:
        try:
            return validate_incident_id_format(incident_id)
        except ValueError as exc:
            raise InvalidIncidentIdError(str(exc)) from exc

    @staticmethod
    def _validate_review_id(review_id: str) -> str:
        try:
            return validate_review_id_format(review_id)
        except ValueError as exc:
            raise InvalidReviewIdError(str(exc)) from exc

    @staticmethod
    def _load_investigation_record(
        session: Session,
        incident_id: str,
    ) -> tuple[InvestigationReportORM, PersistedInvestigationResponse]:
        """Verifies parent incident + persisted investigation exist and returns both ORM & validated model."""
        IncidentService.get_incident(session=session, incident_id=incident_id)

        try:
            report_orm = session.scalars(
                select(InvestigationReportORM).where(
                    InvestigationReportORM.incident_id == incident_id
                )
            ).first()
        except SQLAlchemyError as exc:
            session.rollback()
            raise InvestigationPersistenceError(
                "Failed to query investigation report from SQLite."
            ) from exc

        if report_orm is None:
            raise InvestigationNotFoundError(
                f"No AI investigation report exists yet for incident '{incident_id}'."
            )

        try:
            parsed = PersistedInvestigationResponse.from_orm_record(report_orm)
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            raise InvestigationPersistenceError(
                f"Persisted investigation report for '{incident_id}' is corrupted."
            ) from exc

        return report_orm, parsed

    @staticmethod
    def _resolve_recommendation(
        incident_id: str,
        report: PersistedInvestigationResponse,
        payload: HumanReviewCreate,
    ) -> tuple[int, str, str, str, str]:
        """Validates ownership of the referenced recommendation and returns immutable fields.

        Returns:
            Tuple of `(rec_index, rec_id, action_text, priority, safety_note)`.
        """
        actions = report.recommended_actions
        rec_ids = report.recommendation_ids

        if payload.recommendation_index is not None:
            idx = payload.recommendation_index
            if idx < 0 or idx >= len(actions):
                raise InvalidRecommendationReferenceError(
                    f"recommendation_index {idx} is out of range for incident '{incident_id}' "
                    f"(investigation has {len(actions)} recommendation(s))."
                )
            expected_id = rec_ids[idx]
            if payload.recommendation_id is not None and payload.recommendation_id != expected_id:
                raise InvalidRecommendationReferenceError(
                    f"recommendation_id '{payload.recommendation_id}' does not match "
                    f"recommendation index {idx} for incident '{incident_id}'."
                )
            selected_action = actions[idx]
            return (
                idx,
                expected_id,
                selected_action.action,
                selected_action.priority,
                selected_action.safety_note,
            )

        # Lookup strictly by incident-scoped recommendation_id
        assert payload.recommendation_id is not None
        try:
            idx = rec_ids.index(payload.recommendation_id)
        except ValueError as exc:
            raise InvalidRecommendationReferenceError(
                f"recommendation_id '{payload.recommendation_id}' does not belong to the "
                f"current investigation report for incident '{incident_id}'."
            ) from exc

        selected_action = actions[idx]
        return (
            idx,
            rec_ids[idx],
            selected_action.action,
            selected_action.priority,
            selected_action.safety_note,
        )

    def record_review(
        self,
        session: Session,
        incident_id: str,
        payload: HumanReviewCreate,
    ) -> HumanReviewResponse:
        """Persists a new immutable human review audit record in SQLite.

        Advisory only: never executes commands or modifies the investigation report.
        """
        cleaned_incident_id = self._validate_incident_id(incident_id)
        report_orm, parsed_report = self._load_investigation_record(
            session=session,
            incident_id=cleaned_incident_id,
        )

        rec_index, rec_id, rec_text, rec_priority, rec_safety_note = (
            self._resolve_recommendation(
                incident_id=cleaned_incident_id,
                report=parsed_report,
                payload=payload,
            )
        )

        review_id = f"REV-{uuid.uuid4().hex[:12].upper()}"
        now = utc_now()

        with self._write_lock:
            try:
                record = HumanReviewORM(
                    review_id=review_id,
                    incident_id=cleaned_incident_id,
                    investigation_report_id=report_orm.id,
                    investigation_attempt=report_orm.attempt_count,
                    recommendation_index=rec_index,
                    recommendation_id=rec_id,
                    recommendation_text=rec_text,
                    recommendation_priority=rec_priority,
                    recommendation_safety_note=rec_safety_note,
                    decision=payload.decision.value,
                    reviewer=payload.reviewer,
                    notes=payload.notes,
                    created_at=now,
                )
                session.add(record)
                session.commit()
                session.refresh(record)
                return HumanReviewResponse.from_orm_record(record)
            except SQLAlchemyError as exc:
                session.rollback()
                raise ReviewPersistenceError(
                    "Failed to persist human review decision in SQLite."
                ) from exc

    def list_reviews(
        self,
        session: Session,
        incident_id: str,
    ) -> HumanReviewHistoryResponse:
        """Retrieves the complete append-only review history for an incident's investigation."""
        cleaned_incident_id = self._validate_incident_id(incident_id)
        report_orm, _ = self._load_investigation_record(
            session=session,
            incident_id=cleaned_incident_id,
        )

        try:
            stmt = (
                select(HumanReviewORM)
                .where(
                    HumanReviewORM.incident_id == cleaned_incident_id,
                    HumanReviewORM.investigation_report_id == report_orm.id,
                )
                .order_by(HumanReviewORM.created_at.desc(), HumanReviewORM.id.desc())
            )
            rows = list(session.scalars(stmt).all())
        except SQLAlchemyError as exc:
            session.rollback()
            raise ReviewPersistenceError(
                "Failed to query human review history from SQLite."
            ) from exc

        reviews = [HumanReviewResponse.from_orm_record(row) for row in rows]
        latest_decisions: dict[str, HumanReviewResponse] = {}
        for rev in reviews:
            if rev.recommendation_id not in latest_decisions:
                latest_decisions[rev.recommendation_id] = rev

        return HumanReviewHistoryResponse(
            incident_id=cleaned_incident_id,
            investigation_report_id=report_orm.id,
            investigation_attempt=report_orm.attempt_count,
            total_reviews=len(reviews),
            reviews=reviews,
            latest_decisions=latest_decisions,
            advisory_only=True,
        )

    def get_review(
        self,
        session: Session,
        incident_id: str,
        review_id: str,
    ) -> HumanReviewResponse:
        """Retrieves one specific review record, enforcing strict incident ownership."""
        cleaned_incident_id = self._validate_incident_id(incident_id)
        cleaned_review_id = self._validate_review_id(review_id)
        report_orm, _ = self._load_investigation_record(
            session=session,
            incident_id=cleaned_incident_id,
        )

        try:
            stmt = select(HumanReviewORM).where(
                HumanReviewORM.review_id == cleaned_review_id,
                HumanReviewORM.incident_id == cleaned_incident_id,
                HumanReviewORM.investigation_report_id == report_orm.id,
            )
            row = session.scalars(stmt).first()
        except SQLAlchemyError as exc:
            session.rollback()
            raise ReviewPersistenceError(
                "Failed to query human review record from SQLite."
            ) from exc

        if row is None:
            raise ReviewNotFoundError(
                f"Review '{cleaned_review_id}' was not found for incident '{cleaned_incident_id}'."
            )

        return HumanReviewResponse.from_orm_record(row)
