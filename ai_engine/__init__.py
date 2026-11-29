"""Clean Python package interface bridging to the `ai-engine/` implementation directory.

Allows FastAPI or external services to import directly via:
    from ai_engine import IncidentInvestigator, IncidentInput, InvestigationReport, investigate_incident
without adding `ai-engine/` to sys.path or risking top-level `config`/`schemas` module collisions.
"""

from __future__ import annotations

from pathlib import Path

# Extend package __path__ so submodules inside `ai-engine/` (e.g. `ai_engine.schemas`,
# `ai_engine.investigator`, `ai_engine.config`) resolve transparently as part of `ai_engine`.
_HYPHENATED_DIR = Path(__file__).resolve().parent.parent / "ai-engine"
if _HYPHENATED_DIR.is_dir() and str(_HYPHENATED_DIR) not in __path__:
    __path__.append(str(_HYPHENATED_DIR))

from .config import EngineConfig  # noqa: E402
from .investigator import (  # noqa: E402
    IncidentInvestigator,
    IncidentValidationError,
    InvalidReportError,
    InvestigationError,
    InvestigationTimeoutError,
    LLMProviderError,
    investigate_incident,
)
from .llm_client import (  # noqa: E402
    BaseLLMClient,
    GeminiLLMClient,
    LLMAuthenticationError,
    LLMClientError,
    LLMResponseError,
    LLMTimeoutError,
    MissingAPIKeyError,
    MockLLMClient,
    create_llm_client,
)
from .prompts import (  # noqa: E402
    SYSTEM_PROMPT,
    build_investigation_prompt,
    contains_suspicious_prompt_injection,
    sanitize_log_entry,
    sanitize_metric_key,
)
from .schemas import (  # noqa: E402
    ConfidenceLevel,
    ConfidenceScore,
    IncidentInput,
    IncidentMetrics,
    InvestigationReport,
    InvestigationStatus,
    RecommendedAction,
    SeverityLevel,
    SupportingEvidence,
)

__all__ = [
    "EngineConfig",
    "IncidentInvestigator",
    "investigate_incident",
    "InvestigationError",
    "IncidentValidationError",
    "LLMProviderError",
    "InvestigationTimeoutError",
    "InvalidReportError",
    "BaseLLMClient",
    "GeminiLLMClient",
    "MockLLMClient",
    "LLMClientError",
    "LLMAuthenticationError",
    "LLMTimeoutError",
    "LLMResponseError",
    "MissingAPIKeyError",
    "create_llm_client",
    "SYSTEM_PROMPT",
    "build_investigation_prompt",
    "contains_suspicious_prompt_injection",
    "sanitize_log_entry",
    "sanitize_metric_key",
    "SeverityLevel",
    "ConfidenceLevel",
    "ConfidenceScore",
    "InvestigationStatus",
    "IncidentMetrics",
    "IncidentInput",
    "SupportingEvidence",
    "RecommendedAction",
    "InvestigationReport",
]
