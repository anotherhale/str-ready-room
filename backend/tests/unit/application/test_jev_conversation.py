"""Unit tests for ASK GOOSE provider fallback and grounding validation."""
from __future__ import annotations

from datetime import date, datetime
from typing import cast

from app.ai.providers.fake import FakeJevProvider
from app.application.dto.jev import ContextItem, JevContext
from app.application.ports.ai import (
    ChatMessage,
    ChatRequest,
    ChatResponse,
    ProviderUnavailableError,
)
from app.application.services.jev_context import JevContextAssembler
from app.application.services.jev_conversation import JevConversationService
from app.domain.authorization.authorization_service import AuthorizationDecision
from app.domain.identity.principal import Principal
from app.domain.shared.clock import FixedClock

PRINCIPAL = Principal(
    id="maverick",
    display_name="Maverick",
    timezone="America/Denver",
    roles=frozenset({"operator"}),
)
NOW = datetime(2026, 3, 10, 13, 0, 0)


class AllowAuthorizer:
    def authorize(self, principal, permission, resource=None, context=None):  # noqa: ANN001
        return AuthorizationDecision.allow(permission)


class StaticAssembler:
    def __init__(self, context: JevContext) -> None:
        self.context = context

    def assemble(self, principal, question):  # noqa: ANN001
        return self.context


class FailingProvider:
    name = "openhands/deepseek-v4.1-flash"
    available = True
    status_detail: str | None = None

    def __init__(self, message: str = "The OpenHands LLM provider rejected the configured credential.") -> None:
        self.message = message

    def complete(self, request: ChatRequest) -> ChatResponse:
        raise ProviderUnavailableError(self.message)


class UnavailableProvider(FailingProvider):
    available = False
    status_detail: str | None = "No OpenHands LLM API key is configured."


class StaticProvider:
    name = "openhands/deepseek-v4.1-flash"
    available = True
    status_detail = None

    def __init__(self, text: str) -> None:
        self.text = text
        self.requests: list[ChatRequest] = []

    def complete(self, request: ChatRequest) -> ChatResponse:
        self.requests.append(request)
        return ChatResponse(
            message=ChatMessage(role="assistant", content=self.text),
            finish_reason="stop",
            usage={"prompt_tokens": 1, "completion_tokens": 1},
        )


def _context() -> JevContext:
    return JevContext(
        question="What is due?",
        today=date(2026, 3, 10),
        timezone="America/Denver",
        generated_at=NOW,
        squadron_id="sqn-vfa101",
        squadron_name="VFA-101 Detachment",
        items=(
            ContextItem(
                kind="task",
                id="t1",
                title="Reconcile fuel card receipts",
                data={
                    "task_id": "t1",
                    "status": "open",
                    "urgency": "due",
                    "category": "Flight Administration",
                    "work_type": "administrative",
                },
            ),
        ),
    )


def _service(provider, *, fallback=None, max_output_tokens: int = 900, timeout_seconds: float = 20.0):  # noqa: ANN001
    return JevConversationService(
        cast(JevContextAssembler, StaticAssembler(_context())),
        provider,
        AllowAuthorizer(),
        FixedClock(NOW),
        fallback_provider=fallback,
        max_output_tokens=max_output_tokens,
        timeout_seconds=timeout_seconds,
    )


def test_live_provider_failure_falls_back_to_deterministic_analysis() -> None:
    service = _service(FailingProvider(), fallback=FakeJevProvider())

    answer = service.ask(PRINCIPAL, "Where is the administrative work concentrated?")
    assert answer.available is True
    assert answer.provider == "fake"
    assert answer.provider_kind == "deterministic_fake"
    assert answer.grounded is True
    assert answer.citations
    assert any("Live provider unavailable; deterministic analysis shown." in w for w in answer.warnings)
    assert answer.detail == "The OpenHands LLM provider rejected the configured credential."


def test_live_provider_failure_without_fallback_is_unavailable() -> None:
    service = _service(FailingProvider())

    answer = service.ask(PRINCIPAL, "What is due today?")

    assert answer.available is False
    assert answer.provider_kind == "live"
    assert answer.citations == ()
    assert any("Provider failure" in w for w in answer.warnings)


def test_unconfigured_live_provider_reports_status_and_falls_back() -> None:
    service = _service(UnavailableProvider(), fallback=FakeJevProvider())

    status = service.status()
    answer = service.ask(PRINCIPAL, "What is due today?")

    assert status.available is False
    assert status.detail == "No OpenHands LLM API key is configured."
    assert answer.provider == "fake"
    assert answer.provider_kind == "deterministic_fake"
    assert answer.detail == "No OpenHands LLM API key is configured."


def test_fabricated_citations_and_urls_are_removed() -> None:
    provider = StaticProvider(
        "Real record [task:t1]. Fabricated [task:invented]. Invented kind [source:abc]. "
        "The cutoff was UTC:14:30 and ISO:8601 is the standard. "
        "See https://example.invalid/record, www.example.invalid/record, "
        "and example.invalid/foo."
    )
    service = _service(provider)

    answer = service.ask(PRINCIPAL, "What is due today?")

    assert [citation.citation_id for citation in answer.citations] == ["task:t1"]
    assert "invented" not in answer.answer
    assert "source:abc" not in answer.answer
    assert "UTC:14:30" in answer.answer
    assert "ISO:8601" in answer.answer
    assert "https://example.invalid" not in answer.answer
    assert "www.example.invalid" not in answer.answer
    assert "example.invalid/foo" not in answer.answer
    assert any("did not resolve to authorised context" in w for w in answer.warnings)
    assert any("unverified URL" in w for w in answer.warnings)
    assert answer.grounded is True


def test_fabricated_prefix_does_not_corrupt_a_valid_citation() -> None:
    provider = StaticProvider("Fabricated [task:t]. Valid [task:t1].")
    service = _service(provider)

    answer = service.ask(PRINCIPAL, "What is due today?")

    assert [citation.citation_id for citation in answer.citations] == ["task:t1"]
    assert "[task:t1]" in answer.answer
    assert "[task:t]" not in answer.answer
    assert answer.grounded is True


def test_answer_without_authorised_citation_is_ungrounded() -> None:
    service = _service(StaticProvider("No citation here."))

    answer = service.ask(PRINCIPAL, "What is due today?")

    assert answer.grounded is False
    assert any("shown as ungrounded" in w for w in answer.warnings)


def test_live_provider_receives_the_deterministic_analysis() -> None:
    live = StaticProvider("Live explanation [task:t1].")
    service = _service(live, fallback=FakeJevProvider())

    service.ask(PRINCIPAL, "Where is the administrative work concentrated?")

    user_message = live.requests[0].messages[-1].content
    assert "DETERMINISTIC ANALYSIS" in user_message
    assert "Administrative and mission-support work accounts for 1 of 1 open tasks" in user_message


def test_live_provider_without_baseline_reports_the_gap() -> None:
    live = StaticProvider("Live explanation [task:t1].")
    service = _service(live, fallback=UnavailableProvider())

    answer = service.ask(PRINCIPAL, "Where is the administrative work concentrated?")

    assert any("deterministic baseline was unavailable" in warning for warning in answer.warnings)


def test_configured_limits_are_passed_to_the_provider() -> None:
    provider = StaticProvider("Answer [task:t1].")
    service = _service(provider, max_output_tokens=123, timeout_seconds=9.5)

    service.ask(PRINCIPAL, "What is due today?")

    request = provider.requests[0]
    assert request.max_output_tokens == 123
    assert request.timeout_seconds == 9.5
    assert request.tools == ()


def test_disabled_provider_reports_none() -> None:
    service = _service(None)

    status = service.status()
    answer = service.ask(PRINCIPAL, "What is due today?")

    assert status.available is False
    assert status.provider_kind == "none"
    assert answer.available is False
    assert answer.provider_kind == "none"
    assert answer.citations == ()
