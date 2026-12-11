"""OpenHands SDK-backed Jev provider adapter.

This is the only module that imports the vendor SDK.  It implements the
application-owned ``JevProvider`` port: the application still decides which
records are authorised, which citation ids exist, and whether an answer is
grounded.  The SDK performs one bounded text completion; no agent, tool,
workspace, shell, or autonomous loop is constructed.
"""
from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from typing import Any, Literal

from ...application.ports.ai import (
    ChatMessage,
    ChatRequest,
    ChatResponse,
    MalformedResponseError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)

LLMFactory = Callable[..., Any]
MessageBuilder = Callable[[ChatMessage], Any]

# Fixed, safe messages.  Vendor exception text and credentials are never
# interpolated into anything the application boundary can expose.
_AUTH_MESSAGE = "The OpenHands LLM provider rejected the configured credential."
_TIMEOUT_MESSAGE = "The OpenHands LLM provider timed out."
_RATE_LIMIT_MESSAGE = "The OpenHands LLM provider is rate limiting requests."
_MODEL_MESSAGE = "The configured OpenHands model is unavailable."
_UNAVAILABLE_MESSAGE = "The OpenHands LLM provider is unavailable."
_EMPTY_MESSAGE = "The OpenHands LLM provider returned an empty response."

_AUTH_ERRORS = frozenset({"LLMAuthenticationError", "AuthenticationError", "PermissionDeniedError"})
_RATE_LIMIT_ERRORS = frozenset({"LLMRateLimitError", "RateLimitError"})
_TIMEOUT_ERRORS = frozenset({"LLMTimeoutError", "TimeoutError", "ReadTimeout", "APITimeoutError"})
_MODEL_ERRORS = frozenset(
    {
        "LLMBadRequestError",
        "LLMContextWindowExceedError",
        "LLMContextWindowTooSmallError",
        "NotFoundError",
    }
)


def _prepare_sdk_environment() -> None:
    # The SDK banner is written to stdout on import. It carries no operational
    # information and would pollute the backend log on every startup.
    os.environ.setdefault("OPENHANDS_SUPPRESS_BANNER", "1")
    # LiteLLM loads a .env file at import time when LITELLM_MODE=DEV (its
    # default). That would inject unrelated application settings into this
    # process; the adapter is configured explicitly, so keep the environment
    # authoritative.
    os.environ.setdefault("LITELLM_MODE", "PRODUCTION")


def _default_llm_factory() -> LLMFactory:
    _prepare_sdk_environment()
    from openhands.sdk import LLM

    return LLM


def _default_message_builder() -> MessageBuilder:
    _prepare_sdk_environment()
    from openhands.sdk.llm import Message, TextContent

    def build(message: ChatMessage) -> Any:
        return Message(role=message.role, content=[TextContent(text=message.content)])

    return build


class OpenHandsJevProvider:
    """A direct text-completion adapter over the OpenHands SDK ``LLM``."""

    def __init__(
        self,
        *,
        model: str,
        api_key: str | None,
        timeout_seconds: float = 30.0,
        max_output_tokens: int = 4000,
        reasoning_effort: str = "none",
        llm_factory: LLMFactory | None = None,
        message_builder: MessageBuilder | None = None,
    ) -> None:
        self._model = model.strip()
        self._timeout_seconds = timeout_seconds
        self._max_output_tokens = max_output_tokens
        self._reasoning_effort = reasoning_effort
        self._llm: Any | None = None
        self._message_builder: MessageBuilder | None = message_builder
        self._init_error: str | None = None

        if not self._model:
            self._init_error = "No OpenHands model is configured."
            return
        if not self._model.startswith("openhands/"):
            # The key is only ever sent to the OpenHands LLM proxy; a bare or
            # vendor-prefixed model could route it to a host the operator did
            # not choose.
            self._init_error = "The OpenHands model must use the 'openhands/' prefix."
            return
        if not api_key:
            self._init_error = "No OpenHands LLM API key is configured."
            return
        try:
            factory = llm_factory or _default_llm_factory()
            self._llm = factory(
                model=self._model,
                api_key=api_key,
                # The SDK's LLM timeout is an integer number of seconds.
                timeout=max(1, int(round(timeout_seconds))),
                max_output_tokens=max_output_tokens,
                num_retries=0,
                reasoning_effort=reasoning_effort,
            )
            self._message_builder = message_builder or _default_message_builder()
        except Exception:
            # Do not chain the vendor exception: it may embed request details.
            self._llm = None
            self._init_error = _UNAVAILABLE_MESSAGE

    @property
    def name(self) -> str:
        return self._model

    @property
    def available(self) -> bool:
        return self._llm is not None

    @property
    def status_detail(self) -> str | None:
        return self._init_error

    def complete(self, request: ChatRequest) -> ChatResponse:
        if self._llm is None:
            raise ProviderUnavailableError(self._init_error or _UNAVAILABLE_MESSAGE)
        if request.max_output_tokens < 1 or request.timeout_seconds <= 0:
            raise ValueError("output token and timeout limits must be positive")
        if self._message_builder is None:
            raise ProviderUnavailableError(_UNAVAILABLE_MESSAGE)

        messages = [self._message_builder(message) for message in request.messages]
        try:
            response = self._llm.completion(
                messages=messages,
                tools=None,
                max_tokens=request.max_output_tokens,
            )
            text = self._text(response)
            finish_reason = self._finish_reason(response)
            usage = self._usage(response)
        except Exception as exc:
            raise self._map_error(exc) from None

        if not text.strip():
            raise MalformedResponseError(_EMPTY_MESSAGE)
        return ChatResponse(
            message=ChatMessage(role="assistant", content=text),
            finish_reason=finish_reason,
            usage=usage,
        )

    @staticmethod
    def _map_error(exc: Exception) -> Exception:
        name = type(exc).__name__
        if name in _TIMEOUT_ERRORS or "timeout" in name.lower():
            return ProviderTimeoutError(_TIMEOUT_MESSAGE)
        if name in _AUTH_ERRORS:
            return ProviderUnavailableError(_AUTH_MESSAGE)
        if name in _RATE_LIMIT_ERRORS:
            return ProviderUnavailableError(_RATE_LIMIT_MESSAGE)
        if name in _MODEL_ERRORS:
            return ProviderUnavailableError(_MODEL_MESSAGE)
        return ProviderUnavailableError(_UNAVAILABLE_MESSAGE)

    @staticmethod
    def _text(response: Any) -> str:
        content = getattr(getattr(response, "message", None), "content", None)
        if isinstance(content, str):
            return content.strip()
        parts: list[str] = []
        for block in content or ():
            text = getattr(block, "text", None)
            if isinstance(text, str) and text:
                parts.append(text)
        return "\n".join(parts).strip()

    @staticmethod
    def _finish_reason(response: Any) -> Literal["stop", "tool_calls", "length", "error"]:
        reason = OpenHandsJevProvider._raw_finish_reason(
            getattr(response, "raw_response", None)
        )
        if reason == "length":
            return "length"
        if reason in {"tool_calls", "tool_call"}:
            return "tool_calls"
        if reason in {"error", "content_filter", "failed", "cancelled"}:
            return "error"
        return "stop"

    @staticmethod
    def _raw_finish_reason(raw: Any) -> str | None:
        if raw is None:
            return None
        choices = raw.get("choices") if isinstance(raw, Mapping) else getattr(raw, "choices", None)
        if choices:
            first = choices[0]
            if isinstance(first, Mapping):
                return first.get("finish_reason")
            return getattr(first, "finish_reason", None)

        status = raw.get("status") if isinstance(raw, Mapping) else getattr(raw, "status", None)
        if status == "incomplete":
            details = (
                raw.get("incomplete_details")
                if isinstance(raw, Mapping)
                else getattr(raw, "incomplete_details", None)
            )
            reason = (
                details.get("reason")
                if isinstance(details, Mapping)
                else getattr(details, "reason", None)
            )
            return "length" if reason in {"max_output_tokens", "max_tokens"} else "error"
        if status in {"failed", "cancelled"}:
            return "error"
        if status == "completed":
            return "stop"
        return None

    @staticmethod
    def _usage(response: Any) -> dict[str, int]:
        metrics = getattr(response, "metrics", None)
        usage_value = (
            metrics.get("accumulated_token_usage")
            if isinstance(metrics, Mapping)
            else getattr(metrics, "accumulated_token_usage", None)
        )
        data = OpenHandsJevProvider._as_mapping(usage_value)
        if not data:
            raw = getattr(response, "raw_response", None)
            data = OpenHandsJevProvider._as_mapping(
                raw.get("usage") if isinstance(raw, Mapping) else getattr(raw, "usage", None)
            )
        return {
            str(key): int(value)
            for key, value in data.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
        }

    @staticmethod
    def _as_mapping(value: Any) -> Mapping[str, Any]:
        if value is None:
            return {}
        if hasattr(value, "model_dump"):
            value = value.model_dump()
        if isinstance(value, Mapping):
            return value
        return {
            key: getattr(value, key)
            for key in ("prompt_tokens", "completion_tokens", "total_tokens")
            if hasattr(value, key)
        }
