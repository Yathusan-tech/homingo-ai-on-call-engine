"""Unit tests for modular LLM client implementations and error handling."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from ai_engine.config import DEFAULT_GEMINI_MODEL, EngineConfig
from ai_engine.llm_client import (
    GeminiLLMClient,
    LLMAuthenticationError,
    LLMClientError,
    LLMResponseError,
    LLMTimeoutError,
    MissingAPIKeyError,
    MockLLMClient,
    create_llm_client,
    redact_secrets,
)
from ai_engine.schemas import IncidentInput, InvestigationReport


def make_sample_incident() -> IncidentInput:
    return IncidentInput.model_validate(
        {
            "incident_id": "INC-001",
            "service": "test-api",
            "severity": "high",
            "logs": [
                "Database connection failed",
                "Request returned HTTP 500",
            ],
            "metrics": {
                "error_rate": 0.45,
                "response_time_ms": 3200,
            },
        }
    )


class TestLLMClientFactoryAndConfig:
    """Tests for provider selection and API key checks (Requirements 5E, 6, 7.6-7.8)."""

    def test_default_config_uses_mock_provider(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("LLM_PROVIDER", raising=False)
        monkeypatch.delenv("GEMINI_API_KEY", raising=False)
        config = EngineConfig.from_env()
        assert config.llm_provider == "mock"
        client = create_llm_client(config)
        assert isinstance(client, MockLLMClient)

    def test_missing_api_key_raises_clear_error(self) -> None:
        config = EngineConfig(llm_provider="gemini", gemini_api_key=None)
        with pytest.raises(MissingAPIKeyError, match="GEMINI_API_KEY is missing"):
            create_llm_client(config)

    def test_blank_api_key_raises_clear_error(self) -> None:
        config = EngineConfig(llm_provider="gemini", gemini_api_key="")
        with pytest.raises(MissingAPIKeyError, match="GEMINI_API_KEY is missing"):
            GeminiLLMClient(config)

    def test_create_mock_client_without_api_key(self) -> None:
        config = EngineConfig(llm_provider="mock", gemini_api_key=None)
        client = create_llm_client(config)
        assert isinstance(client, MockLLMClient)
        assert client.is_mock is True

    def test_unsupported_provider_raises_value_error(self) -> None:
        config = EngineConfig(llm_provider="unknown_provider", gemini_api_key="dummy")
        with pytest.raises(ValueError, match="Unsupported LLM_PROVIDER"):
            create_llm_client(config)

    def test_engine_config_repr_hides_api_key(self) -> None:
        secret = "FAKE_SYNTHETIC_SECRET_VALUE_987654321"
        config = EngineConfig(llm_provider="gemini", gemini_api_key=secret)
        config_repr = repr(config)
        assert secret not in config_repr
        assert "gemini_api_key" not in config_repr

    @pytest.mark.parametrize(
        "placeholder",
        [
            "your_gemini_api_key_here",
            "  YOUR_GEMINI_API_KEY_HERE  ",
            "your_api_key_here",
            "changeme",
            "   ",
        ],
    )
    def test_placeholder_api_key_treated_as_missing(
        self,
        monkeypatch: pytest.MonkeyPatch,
        placeholder: str,
    ) -> None:
        monkeypatch.setenv("LLM_PROVIDER", "gemini")
        monkeypatch.setenv("GEMINI_API_KEY", placeholder)
        config = EngineConfig.from_env()
        assert config.gemini_api_key is None
        with pytest.raises(MissingAPIKeyError, match="GEMINI_API_KEY is missing"):
            create_llm_client(config)

    def test_blank_llm_model_falls_back_to_default(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("LLM_MODEL", "   ")
        config = EngineConfig.from_env()
        assert config.model_name == DEFAULT_GEMINI_MODEL

        direct_config = EngineConfig(model_name="   ")
        assert direct_config.model_name == DEFAULT_GEMINI_MODEL


class TestMockLLMClient:
    """Tests for deterministic MockLLMClient operation."""

    def test_mock_client_returns_valid_json(self) -> None:
        client = MockLLMClient()
        incident = make_sample_incident()
        raw_json = client.generate_investigation_json(
            system_prompt="system",
            user_prompt="user",
            incident=incident,
        )
        parsed = json.loads(raw_json)
        assert parsed["incident_id"] == "INC-001"
        assert parsed["is_mock"] is True
        assert parsed["investigation_status"] == "completed"


class TestGeminiLLMClientWithStubSDK:
    """Tests GeminiLLMClient behavior using an injected stub SDK client (no real network call)."""

    def test_gemini_client_passes_timeout_and_response_schema_to_sdk(self) -> None:
        captured_kwargs: dict = {}

        class StubModels:
            @staticmethod
            def generate_content(model: str, contents: str, config: object) -> object:
                captured_kwargs["model"] = model
                captured_kwargs["contents"] = contents
                captured_kwargs["config"] = config
                return SimpleNamespace(text='{"incident_id": "INC-001"}')

        stub_sdk = SimpleNamespace(models=StubModels())
        config = EngineConfig(
            llm_provider="gemini",
            gemini_api_key="test-fake-key",
            timeout_seconds=15.0,
        )
        client = GeminiLLMClient(config=config, sdk_client=stub_sdk)

        result = client.generate_investigation_json("sys", "usr", make_sample_incident())
        assert json.loads(result)["incident_id"] == "INC-001"
        gen_cfg = captured_kwargs["config"]
        assert gen_cfg.response_mime_type == "application/json"
        assert gen_cfg.response_schema is InvestigationReport
        assert gen_cfg.http_options.timeout == 15000

    def test_gemini_client_handles_timeout_error(self) -> None:
        class TimeoutModels:
            @staticmethod
            def generate_content(model: str, contents: str, config: object) -> object:
                raise TimeoutError("Connection timed out")

        stub_sdk = SimpleNamespace(models=TimeoutModels())
        config = EngineConfig(llm_provider="gemini", gemini_api_key="test-fake-key")
        client = GeminiLLMClient(config=config, sdk_client=stub_sdk)

        with pytest.raises(LLMTimeoutError, match="timed out"):
            client.generate_investigation_json("sys", "usr", make_sample_incident())

    def test_gemini_client_handles_api_exception(self) -> None:
        class FailingModels:
            @staticmethod
            def generate_content(model: str, contents: str, config: object) -> object:
                raise RuntimeError("503 Service Unavailable from upstream API")

        stub_sdk = SimpleNamespace(models=FailingModels())
        config = EngineConfig(llm_provider="gemini", gemini_api_key="test-fake-key")
        client = GeminiLLMClient(config=config, sdk_client=stub_sdk)

        with pytest.raises(LLMClientError, match="Gemini API request failed"):
            client.generate_investigation_json("sys", "usr", make_sample_incident())

    def test_gemini_client_handles_empty_response(self) -> None:
        class EmptyModels:
            @staticmethod
            def generate_content(model: str, contents: str, config: object) -> object:
                return SimpleNamespace(text="   ")

        stub_sdk = SimpleNamespace(models=EmptyModels())
        config = EngineConfig(llm_provider="gemini", gemini_api_key="test-fake-key")
        client = GeminiLLMClient(config=config, sdk_client=stub_sdk)

        with pytest.raises(LLMResponseError, match="empty response"):
            client.generate_investigation_json("sys", "usr", make_sample_incident())

    def test_gemini_client_redacts_api_key_from_provider_errors(self) -> None:
        secret = "FAKE_SYNTHETIC_KEY_ABC123"

        class LeakingErrorModels:
            @staticmethod
            def generate_content(model: str, contents: str, config: object) -> object:
                raise RuntimeError(
                    f"Request to https://generativelanguage.googleapis.com/v1beta/models?key={secret}&alt=json "
                    f"failed with token {secret}"
                )

        stub_sdk = SimpleNamespace(models=LeakingErrorModels())
        config = EngineConfig(llm_provider="gemini", gemini_api_key=secret)
        client = GeminiLLMClient(config=config, sdk_client=stub_sdk)

        with pytest.raises(LLMClientError) as exc_info:
            client.generate_investigation_json("sys", "usr", make_sample_incident())

        err_msg = str(exc_info.value)
        assert secret not in err_msg
        assert "[REDACTED_API_KEY]" in err_msg

    def test_gemini_client_redacts_query_param_key_from_timeout_errors(self) -> None:
        secret = "FAKE_TIMEOUT_SECRET_XYZ"

        class LeakingTimeoutModels:
            @staticmethod
            def generate_content(model: str, contents: str, config: object) -> object:
                raise RuntimeError(
                    "HTTP request timed out calling https://example.googleapis.com/v1?key=OTHER_LEAKED_TOKEN&foo=bar"
                )

        stub_sdk = SimpleNamespace(models=LeakingTimeoutModels())
        config = EngineConfig(llm_provider="gemini", gemini_api_key=secret)
        client = GeminiLLMClient(config=config, sdk_client=stub_sdk)

        with pytest.raises(LLMTimeoutError) as exc_info:
            client.generate_investigation_json("sys", "usr", make_sample_incident())

        err_msg = str(exc_info.value)
        assert "OTHER_LEAKED_TOKEN" not in err_msg
        assert "key=[REDACTED]" in err_msg

    @pytest.mark.parametrize(
        "auth_error_text",
        [
            "401 UNAUTHENTICATED: Request had invalid authentication credentials.",
            "403 PERMISSION_DENIED: API_KEY_INVALID for key=FAKE_AUTH_KEY_001",
            "API key not valid. Please pass a valid API key.",
        ],
    )
    def test_gemini_client_detects_authentication_failures_safely(
        self,
        auth_error_text: str,
    ) -> None:
        secret = "FAKE_AUTH_KEY_001"

        class AuthFailingModels:
            @staticmethod
            def generate_content(model: str, contents: str, config: object) -> object:
                raise RuntimeError(auth_error_text)

        stub_sdk = SimpleNamespace(models=AuthFailingModels())
        config = EngineConfig(llm_provider="gemini", gemini_api_key=secret)
        client = GeminiLLMClient(config=config, sdk_client=stub_sdk)

        with pytest.raises(LLMAuthenticationError) as exc_info:
            client.generate_investigation_json("sys", "usr", make_sample_incident())

        err_msg = str(exc_info.value)
        assert isinstance(exc_info.value, LLMClientError)
        assert "authentication failed" in err_msg.lower()
        assert secret not in err_msg

    def test_redact_secrets_helper_handles_multiple_patterns(self) -> None:
        raw = "GET https://api.example.com/v1?api_key=SECRET1&key=SECRET2 header=MY_KEY"
        redacted = redact_secrets(raw, api_key="MY_KEY")
        assert "SECRET1" not in redacted
        assert "SECRET2" not in redacted
        assert "MY_KEY" not in redacted
        assert "api_key=[REDACTED]" in redacted
        assert "key=[REDACTED]" in redacted
        assert "[REDACTED_API_KEY]" in redacted

    def test_redact_secrets_helper_redacts_google_api_key_pattern_without_explicit_key(self) -> None:
        synthetic_token = "AIza" + "SyFakeTestToken1234567890abcd"
        raw = f"Upstream rejected credential {synthetic_token} during call"
        redacted = redact_secrets(raw, api_key=None)
        assert synthetic_token not in redacted
        assert "[REDACTED_API_KEY]" in redacted
