"""Deterministic, offline Jev provider used by demos and tests."""
from __future__ import annotations

from ...application.ports.ai import ChatMessage, ChatRequest, ChatResponse


class FakeJevProvider:
    """Conservative fake: abstain until an authorised context is supplied.

    The provider is intentionally unable to retrieve application data. The
    conversation service will provide bounded, authorised context in P4-04.
    """

    @property
    def name(self) -> str:
        return "fake"

    def complete(self, request: ChatRequest) -> ChatResponse:
        if request.max_output_tokens < 1 or request.timeout_seconds <= 0:
            raise ValueError("output token and timeout limits must be positive")
        return ChatResponse(
            message=ChatMessage(
                role="assistant",
                content="I cannot answer from the authorised context I was given.",
            ),
            finish_reason="stop",
            usage={"prompt_tokens": 0, "completion_tokens": 0},
        )
