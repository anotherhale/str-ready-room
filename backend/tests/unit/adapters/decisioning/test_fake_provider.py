"""Fake decision provider: deterministic, honest, and a real adapter."""
from __future__ import annotations

from app.decisioning.providers.fake import FakeDecisionProvider
from app.domain.decisioning.context import ContextEnvelope, DataClassification
from app.domain.decisioning.decision import (
    AbstentionReason,
    DecisionKind,
    DecisionRequest,
)


def _request(*, kind: DecisionKind = DecisionKind.INTENT_ROUTING, candidates=None):
    if candidates is None:
        candidates = ("b", "a") if kind.is_choice else ()
    envelope = ContextEnvelope.from_candidates([("question", DataClassification.INTERNAL, "which?")])
    return DecisionRequest.from_context(kind, envelope, candidates=candidates)


def test_choice_is_a_stable_lexical_tie_break() -> None:
    provider = FakeDecisionProvider(confidence=0.9)

    first = provider.decide(_request())
    second = provider.decide(_request())

    assert first == second
    assert first.choice == "a"
    assert first.confidence == 0.9


def test_score_is_the_midpoint_with_no_lean() -> None:
    provider = FakeDecisionProvider(confidence=0.9)

    decision = provider.decide(_request(kind=DecisionKind.RELEVANCE))

    assert decision.score == 0.5


def test_no_approved_context_abstains_with_insufficient_context() -> None:
    provider = FakeDecisionProvider()

    class _EmptyChoiceRequest:
        kind = DecisionKind.INTENT_ROUTING
        candidates: tuple[str, ...] = ()
        state = ""

    decision = provider.decide(_EmptyChoiceRequest())  # type: ignore[arg-type]

    assert decision.reason is AbstentionReason.INSUFFICIENT_CONTEXT


def test_no_candidates_abstains_with_insufficient_context() -> None:
    provider = FakeDecisionProvider()

    class _NoCandidatesRequest:
        kind = DecisionKind.INTENT_ROUTING
        candidates: tuple[str, ...] = ()
        state = "question: which?"

    decision = provider.decide(_NoCandidatesRequest())  # type: ignore[arg-type]

    assert decision.reason is AbstentionReason.INSUFFICIENT_CONTEXT


def test_provider_identity_is_stable() -> None:
    provider = FakeDecisionProvider()

    assert provider.name == "fake"
    assert provider.version == "1.0"
