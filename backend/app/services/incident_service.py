
"""Business logic and SQLite persistence operations for Incident management."""

from __future__ import annotations

from sqlalchemy import func, select, text
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from ..models.incident import (
    ACTIVE_INCIDENT_STATUSES,
    IncidentCreate,
    IncidentORM,
    IncidentResponse,
    IncidentSeverity,
    IncidentStatus,
    IncidentStatusUpdate,
    generate_incident_id,
    utc_now,
    validate_incident_id_format,
)


class IncidentServiceError(Exception):
    """Base exception for incident service operations."""


class InvalidIncidentIdError(IncidentServiceError):
    """Raised when a supplied incident_id fails format validation."""


class IncidentNotFoundError(IncidentServiceError):
    """Raised when an incident_id does not exist in SQLite."""


class DuplicateIncidentError(IncidentServiceError):
    """Raised when attempting to create an incident with an already-existing incident_id."""


class ActiveIncidentConflictError(IncidentServiceError):
    """Raised when activating an incident conflicts with another active incident for the same condition."""


class IncidentPersistenceError(IncidentServiceError):
    """Raised when a SQLite read or write operation for incidents fails (HTTP 500)."""


class IncidentService:
    """Provides CRUD and deduplication queries over the SQLite incidents table."""

    @staticmethod
    def create_incident(
        session: Session,
        payload: IncidentCreate,
        condition_key: str | None = None,
    ) -> IncidentResponse:
        """Creates and persists a new incident record."""
        incident_id = payload.incident_id or generate_incident_id()

        try:
            existing = session.get(IncidentORM, incident_id)
        except SQLAlchemyError as exc:
            session.rollback()
            raise IncidentPersistenceError(
                "Failed to check existing incident in SQLite."
            ) from exc

        if existing is not None:
            raise DuplicateIncidentError(
                f"Incident '{incident_id}' already exists."
            )

        record = IncidentORM(
            incident_id=incident_id,
            service=payload.service,
            severity=payload.severity.value,
            status=payload.status.value,
            description=payload.description,
            timestamp=payload.timestamp or utc_now(),
            condition_key=condition_key,
        )
        record.logs = payload.logs
        record.metrics = payload.metrics

        session.add(record)
        try:
            session.commit()
            session.refresh(record)
        except IntegrityError as exc:
            session.rollback()
            raise DuplicateIncidentError(
                f"Incident '{incident_id}' already exists."
            ) from exc
        except SQLAlchemyError as exc:
            session.rollback()
            raise IncidentPersistenceError(
                "Failed to persist incident in SQLite."
            ) from exc

        return IncidentResponse.from_orm_record(record)

    @staticmethod
    def create_incident_if_condition_absent(
        session: Session,
        payload: IncidentCreate,
        condition_key: str,
    ) -> IncidentResponse | None:
        """Atomically creates an incident unless an active condition already exists."""
        incident_id = payload.incident_id or generate_incident_id()

        record = IncidentORM(
            incident_id=incident_id,
            service=payload.service,
            severity=payload.severity.value,
            status=payload.status.value,
            description=payload.description,
            timestamp=payload.timestamp or utc_now(),
            condition_key=condition_key,
        )
        record.logs = payload.logs
        record.metrics = payload.metrics

        statement = (
            sqlite_insert(IncidentORM)
            .values(
                incident_id=record.incident_id,
                service=record.service,
                severity=record.severity,
                status=record.status,
                description=record.description,
                timestamp=record.timestamp,
                logs_json=record.logs_json,
                metrics_json=record.metrics_json,
                condition_key=record.condition_key,
            )
            .on_conflict_do_nothing(
                index_elements=[IncidentORM.condition_key],
                index_where=text(
                    "condition_key IS NOT NULL "
                    "AND status IN ('detected', 'investigating')"
                ),
            )
        )

        try:
            result = session.execute(statement)

            if result.rowcount == 0:
                session.commit()
                return None

            session.commit()

            created_record = session.get(IncidentORM, incident_id)
            if created_record is None:
                raise IncidentPersistenceError(
                    "Incident was inserted but could not be retrieved."
                )

            return IncidentResponse.from_orm_record(created_record)

        except IntegrityError as exc:
            session.rollback()
            raise DuplicateIncidentError(
                f"Incident '{incident_id}' already exists."
            ) from exc
        except SQLAlchemyError as exc:
            session.rollback()
            raise IncidentPersistenceError(
                "Failed to persist incident in SQLite."
            ) from exc

    @staticmethod
    def list_incidents(
        session: Session,
        service: str | None = None,
        status: IncidentStatus | None = None,
        severity: IncidentSeverity | None = None,
    ) -> list[IncidentResponse]:
        """Lists incidents ordered from newest to oldest, with optional filters."""
        stmt = select(IncidentORM).order_by(
            IncidentORM.timestamp.desc(),
            IncidentORM.incident_id.desc(),
        )

        if service:
            stmt = stmt.where(IncidentORM.service == service.strip())
        if status:
            stmt = stmt.where(IncidentORM.status == status.value)
        if severity:
            stmt = stmt.where(IncidentORM.severity == severity.value)

        try:
            rows = session.scalars(stmt).all()
        except SQLAlchemyError as exc:
            session.rollback()
            raise IncidentPersistenceError(
                "Failed to retrieve incidents from SQLite."
            ) from exc

        return [IncidentResponse.from_orm_record(row) for row in rows]

    @staticmethod
    def get_incident(
        session: Session,
        incident_id: str,
    ) -> IncidentResponse:
        """Retrieves a single incident by ID, validating ID format first."""
        try:
            cleaned_id = validate_incident_id_format(incident_id)
        except ValueError as exc:
            raise InvalidIncidentIdError(str(exc)) from exc

        try:
            record = session.get(IncidentORM, cleaned_id)
        except SQLAlchemyError as exc:
            session.rollback()
            raise IncidentPersistenceError(
                "Failed to retrieve incident from SQLite."
            ) from exc

        if record is None:
            raise IncidentNotFoundError(
                f"Incident '{cleaned_id}' was not found."
            )

        return IncidentResponse.from_orm_record(record)

    @staticmethod
    def update_incident_status(
        session: Session,
        incident_id: str,
        update: IncidentStatusUpdate,
    ) -> IncidentResponse:
        """Updates the lifecycle status of an existing incident."""
        try:
            cleaned_id = validate_incident_id_format(incident_id)
        except ValueError as exc:
            raise InvalidIncidentIdError(str(exc)) from exc

        try:
            record = session.get(IncidentORM, cleaned_id)
        except SQLAlchemyError as exc:
            session.rollback()
            raise IncidentPersistenceError(
                "Failed to retrieve incident before updating its status."
            ) from exc

        if record is None:
            raise IncidentNotFoundError(
                f"Incident '{cleaned_id}' was not found."
            )

        previous_status = record.status
        target_status = update.status.value

        if (
            record.condition_key is not None
            and previous_status not in ACTIVE_INCIDENT_STATUSES
            and target_status in ACTIVE_INCIDENT_STATUSES
        ):
            existing_active = IncidentService.find_active_incident_by_condition(
                session=session,
                condition_key=record.condition_key,
            )
            if existing_active is not None and existing_active.incident_id != record.incident_id:
                raise ActiveIncidentConflictError(
                    f"Cannot update incident '{cleaned_id}' to '{target_status}': "
                    f"active incident '{existing_active.incident_id}' already exists for "
                    f"condition '{record.condition_key}'."
                )

        record.status = target_status

        try:
            session.commit()
            session.refresh(record)
        except IntegrityError as exc:
            session.rollback()
            raise ActiveIncidentConflictError(
                f"Cannot update incident '{cleaned_id}' to '{target_status}': "
                "another active incident already exists for the same monitoring condition."
            ) from exc
        except SQLAlchemyError as exc:
            session.rollback()
            raise IncidentPersistenceError(
                f"Failed to update status for incident '{cleaned_id}' in SQLite."
            ) from exc

        return IncidentResponse.from_orm_record(record)

    @staticmethod
    def find_active_incident_by_condition(
        session: Session,
        condition_key: str,
    ) -> IncidentORM | None:
        """Finds an active incident for a detection condition."""
        stmt = (
            select(IncidentORM)
            .where(
                IncidentORM.condition_key == condition_key,
                IncidentORM.status.in_(ACTIVE_INCIDENT_STATUSES),
            )
            .limit(1)
        )

        try:
            return session.scalars(stmt).first()
        except SQLAlchemyError as exc:
            session.rollback()
            raise IncidentPersistenceError(
                "Failed to find active incident in SQLite."
            ) from exc

    @staticmethod
    def count_active_incidents_by_service(
        session: Session,
    ) -> dict[str, int]:
        """Counts active incidents grouped by service name."""
        stmt = (
            select(
                IncidentORM.service,
                func.count(IncidentORM.incident_id),
            )
            .where(IncidentORM.status.in_(ACTIVE_INCIDENT_STATUSES))
            .group_by(IncidentORM.service)
        )

        try:
            rows = session.execute(stmt).all()
        except SQLAlchemyError as exc:
            session.rollback()
            raise IncidentPersistenceError(
                "Failed to count active incidents in SQLite."
            ) from exc

        return {
            service_name: int(count)
            for service_name, count in rows
        }
