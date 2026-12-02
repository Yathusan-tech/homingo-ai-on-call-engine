
"""Incident management, AI investigation, and Human Review REST API routes (`/api/v1/incidents`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..dependencies import get_db, get_human_review_service, get_investigation_service
from ..models.human_review import (
    HumanReviewCreate,
    HumanReviewHistoryResponse,
    HumanReviewResponse,
)
from ..models.incident import (
    IncidentCreate,
    IncidentResponse,
    IncidentSeverity,
    IncidentStatus,
    IncidentStatusUpdate,
)
from ..models.investigation import PersistedInvestigationResponse
from ..services.ai_investigation_service import (
    IncidentValidationError,
    InvalidReportError,
    InvestigationInProgressError,
    InvestigationNotFoundError,
    InvestigationPersistenceError,
    InvestigationService,
    InvestigationTimeoutError,
    LLMAuthenticationError,
    LLMProviderError,
    MissingAPIKeyError,
)
from ..services.human_review_service import (
    HumanReviewService,
    InvalidRecommendationReferenceError,
    InvalidReviewIdError,
    ReviewNotFoundError,
    ReviewPersistenceError,
)
from ..services.incident_service import (
    ActiveIncidentConflictError,
    DuplicateIncidentError,
    IncidentNotFoundError,
    IncidentPersistenceError,
    IncidentService,
    InvalidIncidentIdError,
)

router = APIRouter(prefix="/api/v1/incidents", tags=["Incidents"])


@router.get(
    "",
    response_model=list[IncidentResponse],
    summary="List incidents",
)
def list_incidents(
    service: str | None = Query(default=None, description="Filter by service name."),
    incident_status: IncidentStatus | None = Query(
        default=None,
        alias="status",
        description="Filter by incident lifecycle status.",
    ),
    severity: IncidentSeverity | None = Query(
        default=None,
        description="Filter by incident severity.",
    ),
    db: Session = Depends(get_db),
) -> list[IncidentResponse]:
    """Returns recorded incidents ordered newest-first, with optional filtering."""
    try:
        return IncidentService.list_incidents(
            session=db,
            service=service,
            status=incident_status,
            severity=severity,
        )
    except IncidentPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.get(
    "/{incident_id}",
    response_model=IncidentResponse,
    summary="Retrieve a specific incident",
)
def get_incident(
    incident_id: str,
    db: Session = Depends(get_db),
) -> IncidentResponse:
    """Retrieves an incident by its unique `incident_id`."""
    try:
        return IncidentService.get_incident(session=db, incident_id=incident_id)
    except InvalidIncidentIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except IncidentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except IncidentPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post(
    "",
    response_model=IncidentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new incident",
)
def create_incident(
    payload: IncidentCreate,
    db: Session = Depends(get_db),
) -> IncidentResponse:
    """Creates a new incident in SQLite (does not auto-trigger AI investigation)."""
    try:
        return IncidentService.create_incident(session=db, payload=payload)
    except DuplicateIncidentError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except IncidentPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.patch(
    "/{incident_id}/status",
    response_model=IncidentResponse,
    summary="Update incident lifecycle status",
)
def update_incident_status(
    incident_id: str,
    payload: IncidentStatusUpdate,
    db: Session = Depends(get_db),
) -> IncidentResponse:
    """Updates an incident's status (`detected`, `investigating`, `resolved`, `dismissed`)."""
    try:
        return IncidentService.update_incident_status(
            session=db,
            incident_id=incident_id,
            update=payload,
        )
    except InvalidIncidentIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except IncidentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except ActiveIncidentConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except IncidentPersistenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post(
    "/{incident_id}/investigate",
    response_model=PersistedInvestigationResponse,
    summary="Run AI investigation for an incident and persist the report",
)
async def investigate_incident_endpoint(
    incident_id: str,
    db: Session = Depends(get_db),
    investigation_service: InvestigationService = Depends(get_investigation_service),
) -> PersistedInvestigationResponse:
    """Executes the standalone `ai_engine` investigation off the event loop and persists the report in SQLite.

    - Uses mock mode by default unless `LLM_PROVIDER=gemini` with a valid key is configured.
    - Returns HTTP 409 Conflict if an investigation for this `incident_id` is already in progress.
    - Never exposes raw API keys or sensitive provider details in error responses.
    """
    try:
        return await investigation_service.trigger_investigation(
            session=db,
            incident_id=incident_id,
        )
    except (InvalidIncidentIdError, IncidentValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except IncidentNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except InvestigationInProgressError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except MissingAPIKeyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except LLMAuthenticationError:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="AI provider authentication failed. Verify configured LLM credentials.",
        ) from None
    except InvestigationTimeoutError as exc:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail=str(exc),
        ) from exc
    except (InvalidReportError, LLMProviderError) as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=str(exc),
        ) from exc
    except (IncidentPersistenceError, InvestigationPersistenceError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.get(
    "/{incident_id}/investigation",
    response_model=PersistedInvestigationResponse,
    summary="Retrieve the persisted AI investigation report for an incident",
)
def get_incident_investigation(
    incident_id: str,
    db: Session = Depends(get_db),
    investigation_service: InvestigationService = Depends(get_investigation_service),
) -> PersistedInvestigationResponse:
    """Returns the persisted AI investigation report from SQLite, or HTTP 404 if none exists."""
    try:
        return investigation_service.get_investigation(
            session=db,
            incident_id=incident_id,
        )
    except InvalidIncidentIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (IncidentNotFoundError, InvestigationNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (IncidentPersistenceError, InvestigationPersistenceError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.post(
    "/{incident_id}/investigation/reviews",
    response_model=HumanReviewResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record a human approval or rejection decision for an AI recommendation",
)
def create_human_review(
    incident_id: str,
    payload: HumanReviewCreate,
    db: Session = Depends(get_db),
    review_service: HumanReviewService = Depends(get_human_review_service),
) -> HumanReviewResponse:
    """Appends an immutable human review decision to the SQLite audit trail.

    - Strictly advisory: approving or rejecting NEVER executes commands or remediation.
    - Original AI recommendations in the investigation report remain immutable.
    """
    try:
        return review_service.record_review(
            session=db,
            incident_id=incident_id,
            payload=payload,
        )
    except (InvalidIncidentIdError, InvalidRecommendationReferenceError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (IncidentNotFoundError, InvestigationNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (
        IncidentPersistenceError,
        InvestigationPersistenceError,
        ReviewPersistenceError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.get(
    "/{incident_id}/investigation/reviews",
    response_model=HumanReviewHistoryResponse,
    summary="Retrieve human review history for an incident's investigation",
)
def list_human_reviews(
    incident_id: str,
    db: Session = Depends(get_db),
    review_service: HumanReviewService = Depends(get_human_review_service),
) -> HumanReviewHistoryResponse:
    """Returns the append-only human review audit history and latest status per recommendation."""
    try:
        return review_service.list_reviews(
            session=db,
            incident_id=incident_id,
        )
    except InvalidIncidentIdError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (IncidentNotFoundError, InvestigationNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (
        IncidentPersistenceError,
        InvestigationPersistenceError,
        ReviewPersistenceError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc


@router.get(
    "/{incident_id}/investigation/reviews/{review_id}",
    response_model=HumanReviewResponse,
    summary="Retrieve a specific human review decision",
)
def get_human_review(
    incident_id: str,
    review_id: str,
    db: Session = Depends(get_db),
    review_service: HumanReviewService = Depends(get_human_review_service),
) -> HumanReviewResponse:
    """Returns a single persisted review record after verifying strict incident ownership."""
    try:
        return review_service.get_review(
            session=db,
            incident_id=incident_id,
            review_id=review_id,
        )
    except (InvalidIncidentIdError, InvalidReviewIdError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except (IncidentNotFoundError, InvestigationNotFoundError, ReviewNotFoundError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except (
        IncidentPersistenceError,
        InvestigationPersistenceError,
        ReviewPersistenceError,
    ) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc
