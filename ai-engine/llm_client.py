"""Modular LLM client abstractions and implementations (Gemini & Mock)."""

from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any

if __package__ in (None, ""):
    from config import EngineConfig  # type: ignore[import-not-found]
    from schemas import IncidentInput, InvestigationReport  # type: ignore[import-not-found]
else:
    from .config import EngineConfig
    from .schemas import IncidentInput, InvestigationReport


class LLMClientError(Exception):
    """Base exception for LLM client failures."""


class MissingAPIKeyError(LLMClientError):
    """Raised when a real LLM provider is selected without a configured API key."""


class LLMAuthenticationError(LLMClientError):
    """Raised when the LLM provider rejects API credentials (HTTP 401/403 or invalid key)."""


class LLMTimeoutError(LLMClientError):
    """Raised when the LLM request times out."""


class LLMResponseError(LLMClientError):
    """Raised when the LLM returns an empty, malformed, or invalid response."""


_KEY_QUERY_PARAM_PATTERN = re.compile(
    r"([?&](?:api_key|key)=)([^&\s'\"<>]+)",
    re.IGNORECASE,
)

_GOOGLE_API_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z\-_]{20,}")

_AUTH_ERROR_INDICATORS = (
    "api_key_invalid",
    "api key not valid",
    "invalid api key",
    "permission_denied",
    "unauthenticated",
    "unauthorized",
    "401",
    "403",
)


def redact_secrets(message: str, api_key: str | None = None) -> str:
    """Redacts the configured API key, Google API key patterns, and key=... URL query parameters."""
    sanitized = message
    if api_key:
        sanitized = sanitized.replace(api_key, "[REDACTED_API_KEY]")
    sanitized = _KEY_QUERY_PARAM_PATTERN.sub(r"\1[REDACTED]", sanitized)
    sanitized = _GOOGLE_API_KEY_PATTERN.sub("[REDACTED_API_KEY]", sanitized)
    return sanitized


def _is_authentication_error(exc: Exception, message: str) -> bool:
    """Detects HTTP 401/403 or API key/permission failures from Gemini SDK exceptions."""
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if status_code in (401, 403):
        return True
    lowered = message.lower()
    return any(indicator in lowered for indicator in _AUTH_ERROR_INDICATORS)


class BaseLLMClient(ABC):
    """Abstract interface for all LLM provider integrations."""

    is_mock: bool = False

    @abstractmethod
    def generate_investigation_json(
        self,
        system_prompt: str,
        user_prompt: str,
        incident: IncidentInput,
    ) -> str:
        """Sends the investigation prompt to the LLM and returns raw JSON text.

        Args:
            system_prompt: System instructions defining the AI On-Call Engineer role.
            user_prompt: Formatted incident telemetry prompt.
            incident: Validated incident input object.

        Returns:
            A raw JSON string conforming to the InvestigationReport schema.

        Raises:
            MissingAPIKeyError: If the required API key is missing.
            LLMTimeoutError: If the provider call times out.
            LLMResponseError: If the response is empty or invalid.
            LLMClientError: For any other provider or network error.
        """


class GeminiLLMClient(BaseLLMClient):
    """Google Gemini LLM provider implementation using the official google-genai SDK."""

    is_mock: bool = False

    def __init__(self, config: EngineConfig, sdk_client: Any | None = None) -> None:
        if not config.gemini_api_key:
            raise MissingAPIKeyError(
                "GEMINI_API_KEY is missing. Set GEMINI_API_KEY in your environment or .env file, "
                "or set LLM_PROVIDER=mock to run in offline mock demonstration mode."
            )
        self.config = config
        self._client = sdk_client

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            from google import genai
        except ImportError as exc:
            raise LLMClientError(
                "The 'google-genai' package is not installed. Run 'pip install google-genai'."
            ) from exc

        self._client = genai.Client(api_key=self.config.gemini_api_key)
        return self._client

    def generate_investigation_json(
        self,
        system_prompt: str,
        user_prompt: str,
        incident: IncidentInput,
    ) -> str:
        client = self._get_client()
        try:
            from google.genai import types

            # google-genai HttpOptions.timeout is specified in milliseconds
            timeout_ms = max(1, int(self.config.timeout_seconds * 1000))
            gen_config = types.GenerateContentConfig(
                system_instruction=system_prompt,
                temperature=self.config.temperature,
                response_mime_type="application/json",
                response_schema=InvestigationReport,
                http_options=types.HttpOptions(timeout=timeout_ms),
            )
            response = client.models.generate_content(
                model=self.config.model_name,
                contents=user_prompt,
                config=gen_config,
            )
        except TimeoutError as exc:
            raise LLMTimeoutError(
                f"Gemini API request timed out after {self.config.timeout_seconds}s."
            ) from exc
        except Exception as exc:
            safe_msg = redact_secrets(str(exc), self.config.gemini_api_key)
            if _is_authentication_error(exc, safe_msg):
                raise LLMAuthenticationError(
                    "Gemini API authentication failed (HTTP 401/403 or invalid API key). "
                    "Verify that GEMINI_API_KEY is valid and has permission to access the selected model."
                ) from exc
            if "timeout" in safe_msg.lower() or "timed out" in safe_msg.lower():
                raise LLMTimeoutError(f"Gemini API request timed out: {safe_msg}") from exc
            raise LLMClientError(f"Gemini API request failed: {safe_msg}") from exc

        text = getattr(response, "text", None)
        if not text or not isinstance(text, str) or not text.strip():
            raise LLMResponseError("Gemini API returned an empty response body.")

        return text.strip()


class MockLLMClient(BaseLLMClient):
    """Deterministic Mock LLM client for offline testing and local demonstration.

    Analyzes strictly the supplied IncidentInput logs and metrics to synthesize
    a realistic, evidence-backed JSON response without making network calls.
    Also supports custom response injection for unit tests.
    """

    is_mock: bool = True

    def __init__(
        self,
        custom_response: str | dict[str, Any] | None = None,
        simulated_error: Exception | None = None,
    ) -> None:
        self.custom_response = custom_response
        self.simulated_error = simulated_error

    def generate_investigation_json(
        self,
        system_prompt: str,
        user_prompt: str,
        incident: IncidentInput,
    ) -> str:
        if self.simulated_error is not None:
            raise self.simulated_error

        if self.custom_response is not None:
            if isinstance(self.custom_response, dict):
                return json.dumps(self.custom_response)
            return self.custom_response

        return json.dumps(self._build_deterministic_report(incident), indent=2)

    def _build_deterministic_report(self, incident: IncidentInput) -> dict[str, Any]:
        """Generates a deterministic, evidence-grounded investigation payload."""
        logs_lower = " ".join(incident.logs).lower()
        metrics_dict = incident.metrics.to_dict()

        evidence: list[dict[str, str]] = []
        for line in incident.logs:
            evidence.append(
                {
                    "source_type": "log",
                    "reference": line,
                    "explanation": f"Observed application log entry in service '{incident.service}'.",
                }
            )

        for key, val in metrics_dict.items():
            evidence.append(
                {
                    "source_type": "metric",
                    "reference": f"{key}={val}",
                    "explanation": f"Observed metric '{key}' recorded at value {val} during incident window.",
                }
            )

        # Detect if evidence is insufficient or vague
        actionable_keywords = (
            "database",
            "db",
            "timeout",
            "connection",
            "500",
            "502",
            "503",
            "504",
            "oom",
            "memory",
            "cpu",
            "disk",
            "exception",
            "failed",
            "error",
            "refused",
            "deadlock",
            "auth",
            "redis",
            "kafka",
        )
        has_specific_log_signal = any(kw in logs_lower for kw in actionable_keywords)
        high_error_rate = (metrics_dict.get("error_rate") or 0.0) >= 0.05
        high_latency = (metrics_dict.get("response_time_ms") or 0.0) >= 1000.0
        high_cpu = (metrics_dict.get("cpu_usage_percent") or 0.0) >= 90.0
        high_memory = (metrics_dict.get("memory_usage_percent") or 0.0) >= 90.0
        has_resource_saturation = high_cpu or high_memory

        if (
            not has_specific_log_signal
            and not high_error_rate
            and not high_latency
            and not has_resource_saturation
        ):
            return {
                "incident_id": incident.incident_id,
                "incident_summary": (
                    f"[MOCK INVESTIGATION] Service '{incident.service}' reported a "
                    f"'{incident.severity.value}' severity incident, but supplied logs and metrics "
                    f"do not contain specific failure signatures."
                ),
                "likely_root_cause": (
                    "Indeterminate root cause: supplied logs and metrics lack specific error patterns "
                    "or threshold breaches."
                ),
                "confidence": {
                    "score": 0.25,
                    "level": "low",
                    "rationale": (
                        "Logs contain generic messages without actionable failure indicators and "
                        "metrics remain within nominal ranges."
                    ),
                },
                "supporting_evidence": evidence,
                "recommended_actions": [
                    {
                        "action": (
                            f"Collect verbose application logs and distributed traces for service "
                            f"'{incident.service}' around the incident timestamp."
                        ),
                        "priority": "immediate",
                        "safety_note": "Read-only diagnostic data collection; safe for human execution.",
                    },
                    {
                        "action": "Verify upstream and downstream health dashboards for unreported degradation.",
                        "priority": "short_term",
                        "safety_note": "Requires human inspection before taking any remediation action.",
                    },
                ],
                "uncertainty": (
                    "Insufficient telemetry to distinguish between transient blip, monitoring false positive, "
                    "or an unlogged failure path."
                ),
                "investigation_status": "insufficient_evidence",
                "is_mock": True,
            }

        incident_summary = (
            f"[MOCK INVESTIGATION] Service '{incident.service}' experienced a "
            f"{incident.severity.value}-severity incident characterized by observed log errors "
            f"and degraded service metrics."
        )

        # Check for database / connection issues (matches sample_incident.json)
        if "database" in logs_lower or "connection" in logs_lower:
            root_cause = (
                f"Database connectivity failure in service '{incident.service}', causing downstream "
                f"request failures and elevated latency."
            )
            confidence_score = 0.85
            confidence_level = "high"
            rationale = (
                "Direct correlation between explicit database connection failure logs, HTTP 500 responses, "
                "and elevated error rate / response time metrics."
            )
            uncertainty = (
                "The supplied evidence confirms a database connection failure from the application's "
                "perspective, but does not reveal whether the underlying cause is database instance downtime, "
                "connection pool exhaustion, network/firewall changes, or expired credentials."
            )
            actions = [
                {
                    "action": (
                        "Verify database instance health, reachability, and active connection count "
                        "from the infrastructure monitoring console."
                    ),
                    "priority": "immediate",
                    "safety_note": "Read-only verification check; do not restart database without DBA review.",
                },
                {
                    "action": (
                        f"Inspect connection pool saturation and recent configuration/credential changes "
                        f"for service '{incident.service}'."
                    ),
                    "priority": "short_term",
                    "safety_note": "Review changes with the on-call engineer before rolling back.",
                },
                {
                    "action": (
                        "Add circuit-breaker timeouts and connection retry backoff metrics to prevent "
                        "cascading latency spikes."
                    ),
                    "priority": "follow_up",
                    "safety_note": "Deploy via standard reviewed CI/CD pipeline after incident resolution.",
                },
            ]
        elif has_resource_saturation:
            sat_parts: list[str] = []
            if high_cpu:
                sat_parts.append(f"cpu_usage_percent={metrics_dict['cpu_usage_percent']}")
            if high_memory:
                sat_parts.append(f"memory_usage_percent={metrics_dict['memory_usage_percent']}")
            metric_details = " and ".join(sat_parts)

            incident_summary = (
                f"[MOCK INVESTIGATION] Service '{incident.service}' experienced a "
                f"{incident.severity.value}-severity resource saturation incident ({metric_details})."
            )
            confidence_score = 0.70
            confidence_level = "medium"
            if high_cpu and high_memory:
                pressure_label = "compute and memory pressure"
            elif high_cpu:
                pressure_label = "compute pressure"
            else:
                pressure_label = "memory pressure"

            if has_specific_log_signal:
                rationale = (
                    f"Observed telemetry exceeds the 90% resource saturation threshold ({metric_details}) "
                    f"with corroborating log signals indicating acute {pressure_label}."
                )
            else:
                rationale = (
                    f"Observed telemetry exceeds the 90% resource saturation threshold ({metric_details}), "
                    f"indicating acute {pressure_label} even without specific error signatures in logs."
                )
            uncertainty = (
                "The supplied metrics confirm resource saturation from the service telemetry perspective, "
                "but do not isolate whether the root driver is an organic traffic spike, inefficient code path, "
                "memory leak, noisy neighbor contention, or undersized container limits."
            )

            if high_cpu and high_memory:
                root_cause = (
                    f"CPU and memory resource saturation in service '{incident.service}' "
                    f"({metric_details}), indicating host or container resource exhaustion."
                )
                actions = [
                    {
                        "action": (
                            f"Capture read-only CPU and memory profiles for service '{incident.service}' "
                            "to identify hot execution paths and allocation growth."
                        ),
                        "priority": "immediate",
                        "safety_note": "Read-only diagnostic profiling; do not restart instances without on-call review.",
                    },
                    {
                        "action": (
                            f"Review container CPU/memory limits, workload concurrency, and autoscaling headroom "
                            f"for service '{incident.service}'."
                        ),
                        "priority": "short_term",
                        "safety_note": "Requires human on-call approval before modifying live capacity or limits.",
                    },
                ]
            elif high_cpu:
                root_cause = (
                    f"CPU saturation in service '{incident.service}' ({metric_details}), "
                    "indicating compute exhaustion or a high-CPU execution loop."
                )
                actions = [
                    {
                        "action": (
                            f"Capture a read-only CPU profile and inspect active worker threads "
                            f"for service '{incident.service}'."
                        ),
                        "priority": "immediate",
                        "safety_note": "Read-only profiling check; do not terminate workers without on-call review.",
                    },
                    {
                        "action": (
                            f"Review CPU quotas, recent deployments, and request concurrency "
                            f"for service '{incident.service}'."
                        ),
                        "priority": "short_term",
                        "safety_note": "Requires human on-call approval before scaling or rolling back.",
                    },
                ]
            else:
                root_cause = (
                    f"Memory saturation in service '{incident.service}' ({metric_details}), "
                    "indicating sustained memory pressure, cache growth, or a potential memory leak."
                )
                actions = [
                    {
                        "action": (
                            f"Inspect heap usage, garbage-collection activity, and in-memory cache growth "
                            f"for service '{incident.service}'."
                        ),
                        "priority": "immediate",
                        "safety_note": "Read-only diagnostic inspection; capture heap evidence before any restart.",
                    },
                    {
                        "action": (
                            f"Review container memory limits and recent release changes "
                            f"for service '{incident.service}'."
                        ),
                        "priority": "short_term",
                        "safety_note": "Requires human on-call approval before adjusting limits or recycling instances.",
                    },
                ]
        else:
            root_cause = (
                f"Application error and performance degradation in service '{incident.service}' "
                f"evidenced by error logs and abnormal operational metrics."
            )
            confidence_score = 0.65
            confidence_level = "medium"
            rationale = (
                "Error indicators are present in logs and/or metrics, but a single specific upstream dependency "
                "is not isolated."
            )
            uncertainty = (
                "Additional stack trace context and dependency health metrics are required to isolate the "
                "exact failing code path or external dependency."
            )
            actions = [
                {
                    "action": (
                        f"Inspect full stack traces and recent deployment diffs for service '{incident.service}'."
                    ),
                    "priority": "immediate",
                    "safety_note": "Read-only diagnostic review.",
                },
                {
                    "action": "Evaluate whether a safe rollback or traffic shift is warranted if errors persist.",
                    "priority": "short_term",
                    "safety_note": "Requires human on-call approval before modifying live traffic.",
                },
            ]

        return {
            "incident_id": incident.incident_id,
            "incident_summary": incident_summary,
            "likely_root_cause": root_cause,
            "confidence": {
                "score": confidence_score,
                "level": confidence_level,
                "rationale": rationale,
            },
            "supporting_evidence": evidence,
            "recommended_actions": actions,
            "uncertainty": uncertainty,
            "investigation_status": "completed",
            "is_mock": True,
        }


def create_llm_client(config: EngineConfig | None = None) -> BaseLLMClient:
    """Factory function to instantiate the configured LLM provider client.

    Args:
        config: Optional EngineConfig; loads from environment if omitted.

    Returns:
        An instance of BaseLLMClient (GeminiLLMClient or MockLLMClient).

    Raises:
        MissingAPIKeyError: If 'gemini' is configured without GEMINI_API_KEY.
        ValueError: If an unsupported provider name is requested.
    """
    cfg = config or EngineConfig.from_env()
    provider = cfg.llm_provider.strip().lower()

    if provider == "mock":
        return MockLLMClient()
    if provider == "gemini":
        return GeminiLLMClient(cfg)

    raise ValueError(
        f"Unsupported LLM_PROVIDER '{cfg.llm_provider}'. Supported providers: 'gemini', 'mock'."
    )
