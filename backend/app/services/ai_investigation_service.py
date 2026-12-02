"""Integration service connecting the FastAPI backend + SQLite to the standalone `ai_engine` package.

Responsibilities:
1. Map backend `IncidentResponse` records to validated `ai_engine.IncidentInput`.
2. Prevent simultaneous duplicate investigations per `incident_id` via an in-flight lock.
3. Run blocking `ai_engine.investigate_incident()` inside `asyncio.to_thread()`.
4. Validate and persist `InvestigationReport` rows into SQLite (`investigation_reports`).
5. Scrub provider error details so secrets/API keys can never leak into HTTP responses.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ..models.incident import (
    IncidentORM,
    IncidentResponse,
    IncidentStatus,
    utc_now,
    validate_incident_id_format,
)
from ..models.investigation import (
    InvestigationReportORM,
    PersistedInvestigationResponse,
)
from .incident_service import (
    IncidentNotFoundError,
    IncidentService,
    InvalidIncidentIdError,
)

# Ensure the repository root is on sys.path if uvicorn is launched from inside `backend/`
_REPO_ROOT = Path(__file__).resolve().parents[3]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from ai_engine import (  # noqa: E402
    BaseLLMClient,
    EngineConfig,
    IncidentInput,
    IncidentValidationError,
    InvalidReportError,
    InvestigationError,
    InvestigationReport,
    InvestigationTimeoutError,
    LLMAuthenticationError,
    LLMProviderError,
    MissingAPIKeyError,
    investigate_incident,
)
from ai_engine.llm_client import redact_secrets  # noqa: E402


class InvestigationNotFoundError(Exception):
    """Raised when an incident exists but has no persisted AI investigation report (HTTP 404)."""


class InvestigationInProgressError(Exception):
    """Raised when a concurrent investigation is already running for the same incident (HTTP 409)."""


class InvestigationPersistenceError(Exception):
    """Raised when persisting or reading an investigation report in SQLite fails (HTTP 500)."""


class AIInvestigationBridge:
    """Adapter mapping backend Incident records into `ai_engine.IncidentInput`."""

    @staticmethod
    def is_engine_available() -> bool:
        """Returns True if the `ai_engine` package is importable."""
        return importlib.util.find_spec("ai_engine") is not None

    @staticmethod
    def to_engine_input(incident: IncidentResponse) -> IncidentInput:
        """Maps a backend `IncidentResponse` into a validated `ai_engine.IncidentInput`.

        Raises:
            IncidentValidationError: If the mapped incident fails `ai_engine.IncidentInput` validation.
        """
        logs = incident.logs or [f"Incident reported: {incident.description}"]
        metrics = incident.metrics or {"error_rate": 0.0}
        try:
            return IncidentInput(
                incident_id=incident.incident_id,
                service=incident.service,
                severity=incident.severity.value,
                logs=logs,
                metrics=metrics,
            )
        except ValidationError as exc:
            raise IncidentValidationError(
                f"Incident '{incident.incident_id}' could not be validated for AI investigation: {exc}"
            ) from exc

    @classmethod
    def run_mock_preview_investigation(cls, incident: IncidentResponse) -> InvestigationReport:
        """Runs an explicit on-demand mock investigation (never makes external API calls)."""
        engine_input = cls.to_engine_input(incident)
        mock_config = EngineConfig(llm_provider="mock")
        return investigate_incident(engine_input, config=mock_config)


class InvestigationService:
    """Orchestrates non-blocking AI investigation execution, concurrency control, and SQLite persistence."""

    def __init__(
        self,
        config_provider: Callable[[], EngineConfig] | None = None,
        llm_client_override: BaseLLMClient | None = None,
        investigate_fn: Callable[..., InvestigationReport] | None = None,
    ) -> None:
        self._config_provider = config_provider or EngineConfig.from_env
        self._llm_client_override = llm_client_override
        self._investigate_fn = investigate_fn or investigate_incident
        self._lock = threading.Lock()
        self._in_flight: set[str] = set()

    def _acquire_slot(self, incident_id: str) -> None:
        with self._lock:
            if incident_id in self._in_flight:
                raise InvestigationInProgressError(
                    f"An AI investigation is already in progress for incident '{incident_id}'. "
                    "Wait for the active run to complete before retrying."
                )
            self._in_flight.add(incident_id)

    def _release_slot(self, incident_id: str) -> None:
        with self._lock:
            self._in_flight.discard(incident_id)

    @staticmethod
    def _validate_id(incident_id: str) -> str:
        try:
            return validate_incident_id_format(incident_id)
        except ValueError as exc:
            raise InvalidIncidentIdError(str(exc)) from exc

    def get_investigation(
        self,
        session: Session,
        incident_id: str,
    ) -> PersistedInvestigationResponse:
        """Retrieves the persisted investigation report for `incident_id`.

        Raises:
            InvalidIncidentIdError: Malformed incident ID (HTTP 422).
            IncidentNotFoundError: Incident does not exist (HTTP 404).
            InvestigationNotFoundError: Incident exists but no investigation report is persisted (HTTP 404).
            InvestigationPersistenceError: Database error or corrupted persisted JSON (HTTP 500).
        """
        cleaned_id = self._validate_id(incident_id)
        # Ensure the parent incident exists first
        IncidentService.get_incident(session=session, incident_id=cleaned_id)

        try:
            stmt = select(InvestigationReportORM).where(
                InvestigationReportORM.incident_id == cleaned_id
            )
            record = session.scalars(stmt).first()
        except SQLAlchemyError as exc:
            session.rollback()
            raise InvestigationPersistenceError(
                "Failed to query investigation report from SQLite."
            ) from exc

        if record is None:
            raise InvestigationNotFoundError(
                f"No AI investigation report exists yet for incident '{cleaned_id}'."
            )

        try:
            return PersistedInvestigationResponse.from_orm_record(record)
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            raise InvestigationPersistenceError(
                f"Persisted investigation report for '{cleaned_id}' is corrupted."
            ) from exc

    async def trigger_investigation(
        self,
        session: Session,
        incident_id: str,
    ) -> PersistedInvestigationResponse:
        """Loads an incident, runs `ai_engine.investigate_incident` off the event loop, and persists the report.

        Behavior on repeated calls:
        - Simultaneous concurrent calls for the same `incident_id` receive `InvestigationInProgressError` (HTTP 409).
        - Sequential calls explicitly execute a fresh AI investigation and atomically update the stored report
          (`attempt_count += 1`, `updated_at = utc_now()`), never returning a stale/unrelated report silently.
        """
        cleaned_id = self._validate_id(incident_id)
        incident = IncidentService.get_incident(session=session, incident_id=cleaned_id)

        self._acquire_slot(cleaned_id)
        try:
            engine_input = AIInvestigationBridge.to_engine_input(incident)
            engine_config = self._config_provider()

            try:
                raw_report = await asyncio.to_thread(
                    self._investigate_fn,
                    engine_input,
                    engine_config,
                    self._llm_client_override,
                )
            except MissingAPIKeyError:
                raise
            except LLMAuthenticationError:
                raise
            except InvestigationTimeoutError:
                raise
            except IncidentValidationError:
                raise
            except InvalidReportError:
                raise
            except LLMProviderError as exc:
                # Re-classify authentication failure if wrapped by IncidentInvestigator
                if isinstance(exc.__cause__, LLMAuthenticationError):
                    raise LLMAuthenticationError(
                        "AI provider authentication failed. Verify configured LLM credentials."
                    ) from None
                safe_msg = redact_secrets(str(exc), engine_config.gemini_api_key)
                raise LLMProviderError(safe_msg) from None
            except InvestigationError as exc:
                safe_msg = redact_secrets(str(exc), engine_config.gemini_api_key)
                raise LLMProviderError(safe_msg) from None
            except Exception as exc:
                safe_msg = redact_secrets(str(exc), engine_config.gemini_api_key)
                raise LLMProviderError(f"Unexpected AI investigation failure: {safe_msg}") from None

            # Defense-in-depth validation of the returned InvestigationReport
            try:
                validated_report = (
                    raw_report
                    if isinstance(raw_report, InvestigationReport)
                    else InvestigationReport.model_validate(raw_report)
                )
            except ValidationError as exc:
                raise InvalidReportError(
                    f"AI investigation returned an invalid report structure: {exc}"
                ) from exc

            if validated_report.incident_id != cleaned_id:
                raise InvalidReportError(
                    f"AI investigation report incident_id mismatch: expected '{cleaned_id}', "
                    f"got '{validated_report.incident_id}'."
                )

            return self._persist_report(session=session, report=validated_report)
        finally:
            self._release_slot(cleaned_id)

    @staticmethod
    def _persist_report(
        session: Session,
        report: InvestigationReport,
    ) -> PersistedInvestigationResponse:
        """Atomically upserts the validated report into SQLite and advances `detected` incidents to `investigating`."""
        now = utc_now()
        try:
            existing = session.scalars(
                select(InvestigationReportORM).where(
                    InvestigationReportORM.incident_id == report.incident_id
                )
            ).first()

            confidence_json = report.confidence.model_dump_json()
            evidence_json = json.dumps(
                [item.model_dump(mode="json") for item in report.supporting_evidence]
            )
            actions_json = json.dumps(
                [item.model_dump(mode="json") for item in report.recommended_actions]
            )

            if existing is None:
                record = InvestigationReportORM(
                    incident_id=report.incident_id,
                    incident_summary=report.incident_summary,
                    likely_root_cause=report.likely_root_cause,
                    confidence_json=confidence_json,
                    supporting_evidence_json=evidence_json,
                    recommended_actions_json=actions_json,
                    uncertainty=report.uncertainty,
                    investigation_status=report.investigation_status.value,
                    is_mock=report.is_mock,
                    attempt_count=1,
                    created_at=now,
                    updated_at=now,
                )
                session.add(record)
            else:
                existing.incident_summary = report.incident_summary
                existing.likely_root_cause = report.likely_root_cause
                existing.confidence_json = confidence_json
                existing.supporting_evidence_json = evidence_json
                existing.recommended_actions_json = actions_json
                existing.uncertainty = report.uncertainty
                existing.investigation_status = report.investigation_status.value
                existing.is_mock = report.is_mock
                existing.attempt_count = existing.attempt_count + 1
                existing.updated_at = now
                record = existing

            # Transition newly detected incidents into `investigating` while leaving
            # resolved/dismissed incidents untouched.
            incident_row = session.get(IncidentORM, report.incident_id)
            if incident_row is not None and incident_row.status == IncidentStatus.DETECTED.value:
                incident_row.status = IncidentStatus.INVESTIGATING.value

            session.commit()
            session.refresh(record)
            return PersistedInvestigationResponse.from_orm_record(record)
        except SQLAlchemyError as exc:
            session.rollback()
            raise InvestigationPersistenceError(
                "Failed to persist AI investigation report in SQLite."
            ) from exc
