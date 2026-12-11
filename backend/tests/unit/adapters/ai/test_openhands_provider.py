"""Unit tests for the OpenHands SDK Jev adapter.

These tests use a fake LLM factory and a fake message builder, so they exercise
the adapter's mapping and failure behaviour without a live credential or a
network call.  The live SDK spike is recorded separately.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from types import SimpleNamespace
from typing import Any

import pytest

from app.ai.providers.openhands import OpenHandsJevProvider, _prepare_sdk_environment
from app.application.ports.ai import (
    ChatMessage,
    ChatRequest,
    MalformedResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)

SECRET = "sk-test-secret-value"
MODEL = "openhands/deepseek-v4.1-flash"


@dataclass
class TextBlock:
    text: str


@dataclass
class FakeMessage:
    content: Any


@dataclass
class FakeResponse:
    message: FakeMessage
    metrics: Any = field(
        default_factory=lambda: SimpleNamespace(
            accumulated_token_usage={"prompt_tokens": 5, "completion_tokens": 3}
        )
    )
    raw_response: Any = field(
        default_factory=lambda: {
            "choices": [{"finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 3},
        }
    )


class FakeLLM:
    def __init__(self, response: FakeResponse | None = None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[tuple[Any, Any, dict[str, Any]]] = []

    def completion(self, messages: Any, tools: Any = None, **kwargs: Any) -> FakeResponse:
        self.calls.append((messages, tools, kwargs))
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


class LLMAuthenticationError(Exception):
    pass


class LLMTimeoutError(Exception):
    pass


class LLMRateLimitError(Exception):
    pass


class LLMBadRequestError(Exception):
    pass


def _provider(llm: FakeLLM, *, api_key: str | None = SECRET, model: str = MODEL) -> OpenHandsJevProvider:
    return OpenHandsJevProvider(
        model=model,
        api_key=api_key,
        llm_factory=lambda **_: llm,
        message_builder=lambda message: {"role": message.role, "content": message.content},
    )


def _request(*, timeout_seconds: float = 5.0) -> ChatRequest:
    return ChatRequest(
        messages=(ChatMessage(role="user", content="hello"),),
        max_output_tokens=100,
        timeout_seconds=timeout_seconds,
    )


def test_provider_requires_api_key() -> None:
    provider = OpenHandsJevProvider(model=MODEL, api_key=None, llm_factory=lambda **_: FakeLLM())

    assert provider.available is False
    assert provider.status_detail is not None
    assert "API key" in provider.status_detail


def test_provider_requires_openhands_prefix() -> None:
    provider = _provider(FakeLLM(), model="deepseek-v4.1-flash")

    assert provider.available is False
    assert provider.status_detail is not None
    assert "openhands/" in provider.status_detail


def test_provider_constructs_llm_with_configured_model_and_limits() -> None:
    captured: dict[str, Any] = {}

    def factory(**kwargs: Any) -> FakeLLM:
        captured.update(kwargs)
        return FakeLLM()

    provider = OpenHandsJevProvider(
        model=MODEL,
        api_key=SECRET,
        timeout_seconds=12.5,
        max_output_tokens=321,
        reasoning_effort="low",
        llm_factory=factory,
        message_builder=lambda message: message.content,
    )

    assert provider.available is True
    assert provider.name == MODEL
    assert captured == {
        "model": MODEL,
        "api_key": SECRET,
        "timeout": 12,
        "max_output_tokens": 321,
        "num_retries": 0,
        "reasoning_effort": "low",
    }


def test_completion_returns_text_and_usage_without_tools() -> None:
    llm = FakeLLM(FakeResponse(message=FakeMessage([TextBlock("READY")])))
    provider = _provider(llm)

    response = provider.complete(_request())

    assert response.message.role == "assistant"
    assert response.message.content == "READY"
    assert response.message.tool_calls == ()
    assert response.finish_reason == "stop"
    assert response.usage == {"prompt_tokens": 5, "completion_tokens": 3}
    assert llm.calls == [([{"role": "user", "content": "hello"}], None, {"max_tokens": 100})]


def test_completion_preserves_length_finish_reason() -> None:
    llm = FakeLLM(
        FakeResponse(
            message=FakeMessage([TextBlock("partial")]),
            raw_response={"choices": [{"finish_reason": "length"}]},
        )
    )

    response = _provider(llm).complete(_request())

    assert response.finish_reason == "length"


def test_prepare_sdk_environment_forces_production(monkeypatch) -> None:
    monkeypatch.setenv("LITELLM_MODE", "DEV")

    _prepare_sdk_environment()

    assert os.environ["LITELLM_MODE"] == "PRODUCTION"


def test_completion_reads_usage_from_metrics_snapshot(monkeypatch) -> None:
    monkeypatch.setenv("LITELLM_MODE", "PRODUCTION")
    from openhands.sdk.llm.utils.metrics import MetricsSnapshot, TokenUsage

    metrics = MetricsSnapshot(
        model_name=MODEL,
        accumulated_cost=0.0,
        accumulated_token_usage=TokenUsage(
            model=MODEL,
            prompt_tokens=11,
            completion_tokens=7,
        ),
    )
    llm = FakeLLM(FakeResponse(message=FakeMessage([TextBlock("READY")]), metrics=metrics))

    response = _provider(llm).complete(_request())

    assert response.usage["prompt_tokens"] == 11
    assert response.usage["completion_tokens"] == 7


def test_completion_maps_content_filter_to_error_finish_reason() -> None:
    llm = FakeLLM(
        FakeResponse(
            message=FakeMessage([TextBlock("blocked")]),
            raw_response={"choices": [{"finish_reason": "content_filter"}]},
        )
    )

    response = _provider(llm).complete(_request())

    assert response.finish_reason == "error"


def test_completion_reads_responses_api_incomplete_status() -> None:
    llm = FakeLLM(
        FakeResponse(
            message=FakeMessage([TextBlock("partial")]),
            raw_response={
                "status": "incomplete",
                "incomplete_details": {"reason": "max_output_tokens"},
            },
        )
    )

    response = _provider(llm).complete(_request())

    assert response.finish_reason == "length"


@pytest.mark.parametrize(
    ("error", "expected", "needle"),
    [
        (LLMAuthenticationError("bad key"), ProviderUnavailableError, "credential"),
        (LLMTimeoutError("slow"), ProviderTimeoutError, "timed out"),
        (LLMRateLimitError("slow down"), ProviderUnavailableError, "rate limiting"),
        (LLMBadRequestError("bad model"), ProviderUnavailableError, "model"),
    ],
)
def test_completion_maps_sdk_errors_to_safe_provider_errors(
    error: Exception, expected: type[Exception], needle: str
) -> None:
    provider = _provider(FakeLLM(error=error))

    with pytest.raises(expected) as caught:
        provider.complete(_request())

    assert needle in str(caught.value)
    assert SECRET not in str(caught.value)


def test_completion_maps_unknown_error_without_leaking_vendor_text() -> None:
    provider = _provider(FakeLLM(error=RuntimeError(f"vendor failure for {SECRET}")))

    with pytest.raises(ProviderUnavailableError) as caught:
        provider.complete(_request())

    assert SECRET not in str(caught.value)
    assert "vendor failure" not in str(caught.value)


def test_completion_rejects_empty_response() -> None:
    provider = _provider(FakeLLM(FakeResponse(message=FakeMessage([]))))

    with pytest.raises(MalformedResponseError):
        provider.complete(_request())


def test_completion_rejects_invalid_budget() -> None:
    provider = _provider(FakeLLM(FakeResponse(message=FakeMessage([TextBlock("READY")]))))

    with pytest.raises(ValueError, match="positive"):
        provider.complete(_request(timeout_seconds=0))
