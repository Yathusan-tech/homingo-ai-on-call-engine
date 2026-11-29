"""Pydantic schemas for incident input validation and structured investigation output."""

from __future__ import annotations

import math
from enum import Enum
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)


class SeverityLevel(str, Enum):
    """Allowed incident severity levels."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ConfidenceLevel(str, Enum):
    """Categorical confidence rating paired with numerical confidence score."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class InvestigationStatus(str, Enum):
    """Result status of the AI investigation."""

    COMPLETED = "completed"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    INCONCLUSIVE = "inconclusive"


class IncidentMetrics(BaseModel):
    """Validated operational metrics associated with an incident.

    Supports common service health metrics as well as arbitrary numeric metrics
    supplied by upstream telemetry collectors.
    """

    model_config = ConfigDict(extra="allow", strict=False)

    error_rate: float | None = Field(
        default=None,
        description="Fraction of failed requests between 0.0 and 1.0 (or percentage 0 to 100 if normalized, strictly 0.0-1.0 here).",
    )
    response_time_ms: float | None = Field(
        default=None,
        description="Service latency in milliseconds (must be >= 0).",
    )
    cpu_usage_percent: float | None = Field(
        default=None,
        description="CPU utilization percentage between 0.0 and 100.0.",
    )
    memory_usage_percent: float | None = Field(
        default=None,
        description="Memory utilization percentage between 0.0 and 100.0.",
    )

    @field_validator("error_rate", mode="before")
    @classmethod
    def validate_error_rate(cls, value: Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("error_rate must be a valid number.")
        if math.isnan(value) or math.isinf(value):
            raise ValueError("error_rate cannot be NaN or infinite.")
        if not (0.0 <= float(value) <= 1.0):
            raise ValueError("error_rate must be between 0.0 and 1.0.")
        return float(value)

    @field_validator("response_time_ms", mode="before")
    @classmethod
    def validate_response_time(cls, value: Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("response_time_ms must be a valid number.")
        if math.isnan(value) or math.isinf(value):
            raise ValueError("response_time_ms cannot be NaN or infinite.")
        if float(value) < 0.0:
            raise ValueError("response_time_ms cannot be negative.")
        return float(value)

    @field_validator("cpu_usage_percent", "memory_usage_percent", mode="before")
    @classmethod
    def validate_percentage(cls, value: Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Percentage metric must be a valid number.")
        if math.isnan(value) or math.isinf(value):
            raise ValueError("Percentage metric cannot be NaN or infinite.")
        if not (0.0 <= float(value) <= 100.0):
            raise ValueError("Percentage metric must be between 0.0 and 100.0.")
        return float(value)

    @model_validator(mode="after")
    def validate_extra_metrics(self) -> IncidentMetrics:
        """Validates any extra metrics passed dynamically in the dictionary."""
        if self.__pydantic_extra__:
            for key, val in self.__pydantic_extra__.items():
                if isinstance(val, bool) or not isinstance(val, (int, float)):
                    raise ValueError(
                        f"Metric '{key}' must be a numeric value (got {type(val).__name__})."
                    )
                if math.isnan(val) or math.isinf(val):
                    raise ValueError(f"Metric '{key}' cannot be NaN or infinite.")
                if float(val) < 0:
                    raise ValueError(f"Metric '{key}' cannot be negative.")
        return self

    def to_dict(self) -> dict[str, float]:
        """Returns a dictionary of all non-null metrics."""
        data = self.model_dump(exclude_none=True)
        return {k: float(v) for k, v in data.items()}


class IncidentInput(BaseModel):
    """Structured incoming incident data to be investigated."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Unique identifier for the incident (e.g., INC-001).",
    )
    service: str = Field(
        ...,
        min_length=1,
        max_length=128,
        description="Name of the affected service or component.",
    )
    severity: SeverityLevel = Field(
        ...,
        description="Severity classification of the incident (low, medium, high, critical).",
    )
    logs: list[str] = Field(
        ...,
        min_length=1,
        description="Non-empty list of application log lines captured during the incident.",
    )
    metrics: IncidentMetrics = Field(
        ...,
        description="Dictionary of application metrics captured during the incident.",
    )

    @field_validator("incident_id", "service", mode="before")
    @classmethod
    def validate_non_blank_string(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("Field must be a string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned

    @field_validator("severity", mode="before")
    @classmethod
    def normalize_severity(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower()
        return value

    @field_validator("logs", mode="before")
    @classmethod
    def validate_logs_list(cls, value: Any) -> list[str]:
        if not isinstance(value, list):
            raise ValueError("logs must be a list of log strings.")
        if len(value) == 0:
            raise ValueError("logs cannot be empty; at least one log entry is required.")

        cleaned_logs: list[str] = []
        for idx, item in enumerate(value):
            if not isinstance(item, str):
                raise ValueError(f"Log entry at index {idx} must be a string.")
            stripped = item.strip()
            if not stripped:
                raise ValueError(f"Log entry at index {idx} cannot be empty or whitespace.")
            cleaned_logs.append(stripped)
        return cleaned_logs

    @field_validator("metrics", mode="after")
    @classmethod
    def validate_non_empty_metrics(cls, value: IncidentMetrics) -> IncidentMetrics:
        if not value.to_dict():
            raise ValueError("metrics must contain at least one valid metric value.")
        return value


class ConfidenceScore(BaseModel):
    """Consistent, validated representation of investigation confidence."""

    model_config = ConfigDict(extra="forbid")

    score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Numerical confidence score between 0.0 (no confidence) and 1.0 (certain).",
    )
    level: ConfidenceLevel = Field(
        ...,
        description="Categorical confidence tier ('low', 'medium', 'high').",
    )
    rationale: str = Field(
        ...,
        min_length=5,
        description="Brief explanation of why this confidence score was assigned.",
    )

    @model_validator(mode="after")
    def validate_score_matches_level(self) -> ConfidenceScore:
        """Ensures the categorical level is consistent with the numerical score.

        Thresholds:
        - low:    0.0 <= score < 0.4
        - medium: 0.4 <= score < 0.75
        - high:   0.75 <= score <= 1.0
        """
        if self.level == ConfidenceLevel.LOW and self.score >= 0.4:
            raise ValueError(
                f"Confidence score {self.score} is too high for confidence level 'low' (expected < 0.4)."
            )
        if self.level == ConfidenceLevel.MEDIUM and not (0.4 <= self.score < 0.75):
            raise ValueError(
                f"Confidence score {self.score} is out of range for confidence level 'medium' (expected 0.4 <= score < 0.75)."
            )
        if self.level == ConfidenceLevel.HIGH and self.score < 0.75:
            raise ValueError(
                f"Confidence score {self.score} is too low for confidence level 'high' (expected >= 0.75)."
            )
        return self


class SupportingEvidence(BaseModel):
    """An individual piece of evidence linking a finding to the supplied logs or metrics."""

    model_config = ConfigDict(extra="forbid")

    source_type: str = Field(
        ...,
        pattern="^(log|metric)$",
        description="Origin of the evidence: either 'log' or 'metric'.",
    )
    reference: str = Field(
        ...,
        min_length=1,
        description="Exact log excerpt or metric key/value from the supplied incident input.",
    )
    explanation: str = Field(
        ...,
        min_length=5,
        description="How this observed evidence supports the root cause hypothesis.",
    )

    @field_validator("reference", mode="before")
    @classmethod
    def validate_non_blank_reference(cls, value: Any) -> str:
        if not isinstance(value, str):
            raise ValueError("Evidence reference must be a string.")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Evidence reference cannot be empty or whitespace only.")
        return cleaned


class RecommendedAction(BaseModel):
    """A safe, human-reviewable corrective action recommendation."""

    model_config = ConfigDict(extra="forbid")

    action: str = Field(
        ...,
        min_length=5,
        description="Clear description of the recommended corrective or diagnostic step.",
    )
    priority: str = Field(
        ...,
        pattern="^(immediate|short_term|follow_up)$",
        description="Urgency tier: 'immediate', 'short_term', or 'follow_up'.",
    )
    safety_note: str = Field(
        default="Requires human review and approval before execution.",
        min_length=5,
        description="Safety caveat or verification check before performing the action.",
    )


class InvestigationReport(BaseModel):
    """Structured output report produced by the AI Investigation Engine."""

    model_config = ConfigDict(extra="forbid")

    incident_id: str = Field(
        ...,
        min_length=1,
        description="The unique incident ID matching the input incident.",
    )
    incident_summary: str = Field(
        ...,
        min_length=10,
        description="Concise executive summary of what occurred based on observed evidence.",
    )
    likely_root_cause: str = Field(
        ...,
        min_length=5,
        description="Most probable root cause hypothesis derived from logs and metrics.",
    )
    confidence: ConfidenceScore = Field(
        ...,
        description="Validated confidence assessment (score, level, rationale).",
    )
    supporting_evidence: list[SupportingEvidence] = Field(
        ...,
        min_length=1,
        description="List of specific log and metric evidence supporting the conclusion.",
    )
    recommended_actions: list[RecommendedAction] = Field(
        ...,
        min_length=1,
        description="Safe, practical corrective actions for the on-call engineer to review.",
    )
    uncertainty: str = Field(
        ...,
        min_length=5,
        description="Explicit statement of missing context, alternative hypotheses, or ambiguity.",
    )
    investigation_status: InvestigationStatus = Field(
        ...,
        description="Overall outcome of the investigation (completed, insufficient_evidence, inconclusive).",
    )
    is_mock: bool = Field(
        default=False,
        description="Flag indicating whether this report was generated by the Mock LLM client.",
    )
