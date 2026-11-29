"""Main AI Investigation Engine orchestration, validation logic, and CLI demonstration."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from pydantic import ValidationError

# Allow running investigator.py directly as a script (`python ai-engine/investigator.py`)
# or importing it as part of the package.
if __package__ in (None, ""):
    _ENGINE_DIR = Path(__file__).resolve().parent
    if str(_ENGINE_DIR) not in sys.path:
        sys.path.insert(0, str(_ENGINE_DIR))
    from config import EngineConfig  # type: ignore[import-not-found]
    from llm_client import (  # type: ignore[import-not-found]
        BaseLLMClient,
        LLMClientError,
        LLMTimeoutError,
        MissingAPIKeyError,
        create_llm_client,
    )
    from prompts import SYSTEM_PROMPT, build_investigation_prompt  # type: ignore[import-not-found]
    from schemas import IncidentInput, InvestigationReport  # type: ignore[import-not-found]
else:
    from .config import EngineConfig
    from .llm_client import (
        BaseLLMClient,
        LLMClientError,
        LLMTimeoutError,
        MissingAPIKeyError,
        create_llm_client,
    )
    from .prompts import SYSTEM_PROMPT, build_investigation_prompt
    from .schemas import IncidentInput, InvestigationReport


class InvestigationError(Exception):
    """Base exception for all incident investigation errors."""


class IncidentValidationError(InvestigationError):
    """Raised when incoming incident input fails schema or type validation (HTTP 422)."""


class LLMProviderError(InvestigationError):
    """Raised when the upstream LLM provider fails or returns an error (HTTP 502)."""


class InvestigationTimeoutError(LLMProviderError):
    """Raised when the upstream LLM request times out (HTTP 504)."""


class InvalidReportError(InvestigationError):
    """Raised when the LLM output is malformed JSON, fails schema validation, or hallucinates evidence (HTTP 502)."""


_INDEX_PREFIX_PATTERN = re.compile(r"^\[\d+\]\s*")


class IncidentInvestigator:
    """Orchestrates end-to-end AI incident investigation.

    Responsibilities:
    1. Validate raw or structured incident input against IncidentInput schema.
    2. Prepare sanitized evidence prompt with prompt-injection defenses.
    3. Dispatch investigation request to the configured LLM client.
    4. Parse and validate the LLM JSON response against InvestigationReport schema.
    5. Verify that cited supporting evidence corresponds to actual supplied incident data.
    """

    def __init__(
        self,
        llm_client: BaseLLMClient | None = None,
        config: EngineConfig | None = None,
    ) -> None:
        self.config = config or EngineConfig.from_env()
        self._llm_client = llm_client

    @property
    def llm_client(self) -> BaseLLMClient:
        """Lazily initializes or returns the configured LLM client."""
        if self._llm_client is None:
            self._llm_client = create_llm_client(self.config)
        return self._llm_client

    def validate_incident(self, incident_data: IncidentInput | dict[str, Any]) -> IncidentInput:
        """Validates raw dictionary or existing IncidentInput object."""
        if isinstance(incident_data, IncidentInput):
            return incident_data
        if not isinstance(incident_data, dict):
            raise IncidentValidationError(
                f"Incident input must be a dictionary or IncidentInput instance, got {type(incident_data).__name__}."
            )
        try:
            return IncidentInput.model_validate(incident_data)
        except ValidationError as exc:
            raise IncidentValidationError(f"Invalid incident input data: {exc}") from exc

    def investigate(
        self,
        incident_data: IncidentInput | dict[str, Any],
    ) -> InvestigationReport:
        """Executes a full investigation on the supplied incident data.

        Args:
            incident_data: Validated IncidentInput or raw dictionary matching the input schema.

        Returns:
            Validated InvestigationReport object.

        Raises:
            IncidentValidationError: If input validation fails.
            MissingAPIKeyError: If a live LLM provider is configured without an API key.
            InvestigationTimeoutError: If the LLM provider times out.
            LLMProviderError: If the LLM provider fails.
            InvalidReportError: If JSON parsing, schema validation, or evidence grounding fails.
        """
        incident = self.validate_incident(incident_data)
        user_prompt = build_investigation_prompt(incident)

        try:
            client = self.llm_client
            raw_response = client.generate_investigation_json(
                system_prompt=SYSTEM_PROMPT,
                user_prompt=user_prompt,
                incident=incident,
            )
        except MissingAPIKeyError:
            raise
        except LLMTimeoutError as exc:
            raise InvestigationTimeoutError(
                f"Investigation timed out while contacting LLM: {exc}"
            ) from exc
        except LLMClientError as exc:
            raise LLMProviderError(
                f"LLM provider failure during investigation: {exc}"
            ) from exc
        except Exception as exc:
            raise LLMProviderError(
                f"Unexpected error calling LLM provider: {exc}"
            ) from exc

        parsed_payload = self._parse_json_response(raw_response)

        # Ensure is_mock accurately reflects whether the client is a mock client
        parsed_payload["is_mock"] = bool(getattr(client, "is_mock", False))

        try:
            report = InvestigationReport.model_validate(parsed_payload)
        except ValidationError as exc:
            raise InvalidReportError(
                f"LLM response failed InvestigationReport schema validation: {exc}"
            ) from exc

        if report.incident_id != incident.incident_id:
            raise InvalidReportError(
                f"Report incident_id mismatch: expected '{incident.incident_id}', got '{report.incident_id}'."
            )

        self._verify_evidence_grounding(incident, report)
        return report

    @staticmethod
    def _parse_json_response(raw_text: str) -> dict[str, Any]:
        """Extracts and parses JSON object from raw LLM text response."""
        if not raw_text or not isinstance(raw_text, str) or not raw_text.strip():
            raise InvalidReportError("LLM returned an empty response.")

        cleaned = raw_text.strip()

        # Search for a markdown code fence anywhere in the response (handles brief intro text)
        fence_match = re.search(
            r"```(?:json)?\s*\n?(.*?)\n?```",
            cleaned,
            flags=re.DOTALL | re.IGNORECASE,
        )
        if fence_match:
            cleaned = fence_match.group(1).strip()

        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            raise InvalidReportError(
                f"LLM response is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}."
            ) from exc

        if not isinstance(parsed, dict):
            raise InvalidReportError(
                f"Expected a JSON object from LLM, but got {type(parsed).__name__}."
            )
        return parsed

    @staticmethod
    def _verify_evidence_grounding(
        incident: IncidentInput,
        report: InvestigationReport,
    ) -> None:
        """Verifies that every supporting_evidence entry references actual supplied logs or metrics.

        Prevents hallucinated log entries, non-existent metric names, or trivial 1-character
        substring matches from passing validation.
        """
        logs_lower = [line.strip().lower() for line in incident.logs]
        metrics_dict = incident.metrics.to_dict()
        metric_keys_lower = [k.lower() for k in metrics_dict.keys()]

        for item in report.supporting_evidence:
            # Strip optional "[1] " index prefix that the prompt adds to log lines
            normalized_ref = _INDEX_PREFIX_PATTERN.sub("", item.reference.strip()).strip()
            ref_lower = normalized_ref.lower()

            if not ref_lower:
                raise InvalidReportError(
                    f"Hallucinated or empty evidence reference detected: '{item.reference}'."
                )

            if item.source_type == "log":
                matched = False
                for log_line in logs_lower:
                    if ref_lower == log_line:
                        matched = True
                        break
                    # To prevent trivial 1-3 character substring false positives, require
                    # substring excerpts to be at least 5 characters (or at least half the log length).
                    min_excerpt_len = min(5, len(log_line))
                    if len(ref_lower) >= min_excerpt_len and (
                        ref_lower in log_line or log_line in ref_lower
                    ):
                        matched = True
                        break

                if not matched:
                    raise InvalidReportError(
                        f"Hallucinated log evidence detected: '{item.reference}' does not match any supplied incident log."
                    )
            elif item.source_type == "metric":
                matched = any(m_key in ref_lower for m_key in metric_keys_lower)
                if not matched:
                    raise InvalidReportError(
                        f"Hallucinated metric evidence detected: '{item.reference}' does not match any supplied metric key ({list(metrics_dict.keys())})."
                    )


def investigate_incident(
    incident_data: IncidentInput | dict[str, Any],
    config: EngineConfig | None = None,
    llm_client: BaseLLMClient | None = None,
) -> InvestigationReport:
    """High-level convenience entrypoint for FastAPI backend integration.

    Args:
        incident_data: Validated IncidentInput or raw dictionary payload.
        config: Optional EngineConfig override.
        llm_client: Optional custom or mock LLM client instance.

    Returns:
        Validated InvestigationReport instance.
    """
    investigator = IncidentInvestigator(llm_client=llm_client, config=config)
    return investigator.investigate(incident_data)


def run_cli_demo(argv: list[str] | None = None) -> int:
    """Runs the local CLI demonstration for an incident JSON file."""
    default_sample = Path(__file__).resolve().parent.parent / "examples" / "sample_incident.json"
    parser = argparse.ArgumentParser(
        description="AI On-Call Engineer - Incident Investigation Engine Demo"
    )
    parser.add_argument(
        "--input",
        "-i",
        type=Path,
        default=default_sample,
        help="Path to the incident JSON file (defaults to examples/sample_incident.json).",
    )
    parser.add_argument(
        "--provider",
        "-p",
        choices=["mock", "gemini"],
        default=None,
        help="Override LLM provider ('mock' for offline demo, 'gemini' for live Gemini API).",
    )
    args = parser.parse_args(argv)

    if not args.input.exists():
        print(f"ERROR: Incident file not found: {args.input}", file=sys.stderr)
        return 1

    try:
        raw_incident = json.loads(args.input.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"ERROR: Failed to parse incident JSON file: {exc}", file=sys.stderr)
        return 1

    config = EngineConfig.from_env(provider_override=args.provider)
    investigator = IncidentInvestigator(config=config)

    try:
        report = investigator.investigate(raw_incident)
    except (InvestigationError, MissingAPIKeyError) as exc:
        print(f"INVESTIGATION FAILED: {exc}", file=sys.stderr)
        return 1

    banner = (
        "====================================================================\n"
        " [MOCK DEMONSTRATION MODE] - Generated by deterministic MockLLMClient\n"
        " (No real LLM API call was made. Set LLM_PROVIDER=gemini with GEMINI_API_KEY for live AI)\n"
        "===================================================================="
        if report.is_mock
        else (
            "====================================================================\n"
            f" [LIVE LLM INVESTIGATION] - Generated by {config.llm_provider} ({config.model_name})\n"
            "===================================================================="
        )
    )
    print(banner)
    print(json.dumps(report.model_dump(mode="json"), indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(run_cli_demo())
