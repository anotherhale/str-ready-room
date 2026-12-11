"""Provider-neutral conversational AI contract.

This is the **conversational/generative** port: it receives bounded messages and
catalog-owned tool specifications and returns free-form text.  It is deliberately
separate from ``application/ports/decisioning.py``, which carries typed,
bounded judgments.  The provider receives no identity, authorization,
repositories, or application services.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: Mapping[str, Any]


@dataclass(frozen=True)
class ToolCall:
    call_id: str
    name: str
    arguments: Mapping[str, Any]


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True)
class ChatRequest:
    messages: tuple[ChatMessage, ...]
    tools: tuple[ToolSpec, ...] = ()
    max_output_tokens: int = 1024
    timeout_seconds: float = 20.0


@dataclass(frozen=True)
class ChatResponse:
    message: ChatMessage
    finish_reason: Literal["stop", "tool_calls", "length", "error"]
    usage: Mapping[str, int] = field(default_factory=dict)


class JevProviderError(Exception):
    """Base class for failures safe to expose at the application boundary."""


class ProviderUnavailableError(JevProviderError):
    """The configured provider cannot serve the request."""


class ProviderTimeoutError(JevProviderError):
    """The provider exceeded the request deadline."""


class MalformedResponseError(JevProviderError):
    """The provider returned an invalid response or tool call."""


class JevProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def available(self) -> bool:
        """Whether the provider is configured and can serve a request."""
        ...

    @property
    def status_detail(self) -> str | None:
        """A safe, human-readable reason when ``available`` is false."""
        ...

    def complete(self, request: ChatRequest) -> ChatResponse: ...
