"""DecisionService tests: fail closed, abstain explicitly, record provenance."""
from __future__ import annotations

import json

from app.application.dto.decisioning import DecisionPolicy
from app.application.services.decision_service import DecisionService
from app.decisioning.providers.fake import FakeDecisionProvider
from app.domain.decisioning.context import ContextEnvelope, DataClassification
from app.domain.decisioning.decision import (
    DEFAULT_TIMEOUT_SECONDS,
    AbstentionReason,
    Decision,
    DecisionKind,
    DecisionOutcome,
    DecisionRequest,
)
from app.domain.shared.errors import ValidationError


def _envelope(*, secret: bool = False) -> ContextEnvelope:
    candidates = [("question", DataClassification.INTERNAL, "which intent?")]
    if secret:
        candidates.append(("note", DataClassification.CONFIDENTIAL, "codeword-blue"))
    return ContextEnvelope.from_candidates(candidates)


def _request(
    *,
    kind: DecisionKind = DecisionKind.INTENT_ROUTING,
    secret: bool = False,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> DecisionRequest:
    return DecisionRequest.from_context(
        kind,
        _envelope(secret=secret),
        candidates=("a", "b") if kind.is_choice else (),
        timeout_seconds=timeout_seconds,
    )


class _RecordingProvider:
    """Captures the request exactly as the provider would receive it."""

    name = "recording"
    version = "1.0"

    def __init__(self) -> None:
        self.seen: DecisionRequest | None = None

    def decide(self, request: DecisionRequest) -> Decision:
        self.seen = request
        return Decision(
            kind=request.kind,
            outcome=DecisionOutcome.DECIDED,
            confidence=0.9,
            choice="a",
        )


class _RaisingProvider:
    name = "raising"
    version = "1.0"

    def decide(self, request: DecisionRequest) -> Decision:
        raise RuntimeError("socket closed")


class _WrongTypeProvider:
    name = "wrong_type"
    version = "1.0"

    def decide(self, request: DecisionRequest) -> Decision:
        return "not a decision"  # type: ignore[return-value]


class _WrongKindProvider:
    name = "wrong_kind"
    version = "1.0"

    def decide(self, request: DecisionRequest) -> Decision:
        return Decision(
            kind=DecisionKind.WORK_CLASSIFICATION,
            outcome=DecisionOutcome.DECIDED,
            confidence=0.9,
            choice="a",
        )


class _UnlistedChoiceProvider:
    name = "unlisted"
    version = "1.0"

    def decide(self, request: DecisionRequest) -> Decision:
        return Decision(
            kind=request.kind,
            outcome=DecisionOutcome.DECIDED,
            confidence=0.9,
            choice="invented",
        )


class _InvalidNameProvider(FakeDecisionProvider):
    @property
    def name(self) -> str:
        return "Invalid Name\n"


class _UncalledProvider:
    name = "uncalled"
    version = "1.0"

    def __init__(self) -> None:
        self.calls = 0

    def decide(self, request: DecisionRequest) -> Decision:
        self.calls += 1
        raise AssertionError("provider must not be called")


def _service(provider, *, enabled: bool = True, policy: DecisionPolicy | None = None) -> DecisionService:
    return DecisionService(provider, enabled=enabled, policy=policy or DecisionPolicy())


def test_a_confident_valid_decision_is_accepted() -> None:
    evaluation = _service(FakeDecisionProvider(confidence=0.9)).evaluate(_request())

    assert evaluation.is_decided
    assert evaluation.choice in {"a", "b"}
    assert evaluation.threshold == 0.5
    assert evaluation.policy_version == "1.0"
    assert evaluation.confidence == 0.9


def test_low_confidence_abstains() -> None:
    evaluation = _service(FakeDecisionProvider()).evaluate(_request())

    assert not evaluation.is_decided
    assert evaluation.abstention_reason is AbstentionReason.LOW_CONFIDENCE


def test_disabled_never_calls_the_provider() -> None:
    provider = _UncalledProvider()

    evaluation = _service(provider, enabled=False).evaluate(_request())

    assert evaluation.abstention_reason is AbstentionReason.DISABLED
    assert provider.calls == 0


def test_unsupported_kind_abstains_without_calling_the_provider() -> None:
    provider = _UncalledProvider()

    evaluation = _service(provider).evaluate(_request(kind=DecisionKind.RELEVANCE))

    assert evaluation.abstention_reason is AbstentionReason.UNSUPPORTED_DECISION
    assert provider.calls == 0


def test_only_the_wired_use_case_is_supported_by_default() -> None:
    assert DecisionPolicy().supported_kinds == frozenset({DecisionKind.INTENT_ROUTING})


def test_provider_exception_becomes_provider_error() -> None:
    evaluation = _service(_RaisingProvider()).evaluate(_request())

    assert evaluation.abstention_reason is AbstentionReason.PROVIDER_ERROR


def test_non_decision_payload_becomes_malformed_output() -> None:
    evaluation = _service(_WrongTypeProvider()).evaluate(_request())

    assert evaluation.abstention_reason is AbstentionReason.MALFORMED_OUTPUT


def test_wrong_kind_becomes_malformed_output() -> None:
    evaluation = _service(_WrongKindProvider()).evaluate(_request())

    assert evaluation.abstention_reason is AbstentionReason.MALFORMED_OUTPUT


def test_unoffered_choice_becomes_malformed_output() -> None:
    evaluation = _service(_UnlistedChoiceProvider()).evaluate(_request())

    assert evaluation.abstention_reason is AbstentionReason.MALFORMED_OUTPUT


def test_contract_violation_from_a_provider_becomes_malformed_output() -> None:
    class _ContractViolatingProvider:
        name = "contract"
        version = "1.0"

        def decide(self, request: DecisionRequest) -> Decision:
            raise ValidationError("bad payload")

    evaluation = _service(_ContractViolatingProvider()).evaluate(_request())

    assert evaluation.abstention_reason is AbstentionReason.MALFORMED_OUTPUT


def test_an_unusable_provider_name_is_recorded_as_unidentified() -> None:
    evaluation = _service(_InvalidNameProvider(confidence=0.9)).evaluate(_request())

    assert evaluation.provider_name == "unidentified"
    assert evaluation.is_decided


def test_thresholds_are_per_decision_kind() -> None:
    policy = DecisionPolicy(
        thresholds={DecisionKind.INTENT_ROUTING: 0.95, DecisionKind.RELEVANCE: 0.4},
        supported_kinds=frozenset({DecisionKind.INTENT_ROUTING, DecisionKind.RELEVANCE}),
    )
    provider = FakeDecisionProvider(confidence=0.5)

    intent = _service(provider, policy=policy).evaluate(_request())
    relevance = _service(provider, policy=policy).evaluate(
        _request(kind=DecisionKind.RELEVANCE)
    )

    assert intent.abstention_reason is AbstentionReason.LOW_CONFIDENCE
    assert relevance.is_decided


def test_provenance_never_contains_withheld_context_values() -> None:
    evaluation = _service(FakeDecisionProvider(confidence=0.9)).evaluate(_request(secret=True))

    rendered = json.dumps(evaluation.provenance().to_dict())

    assert "codeword-blue" not in rendered
    assert "note" in evaluation.excluded_context_fields
    assert evaluation.provenance().excluded_fields == ("note",)
    assert evaluation.provenance().withheld_fields[0].name == "note"
    assert evaluation.provenance().withheld_fields[0].reason.value == "above_ceiling"
    assert evaluation.provenance().decision_type == "intent_routing"
    assert evaluation.provenance().timeout_seconds == DEFAULT_TIMEOUT_SECONDS


def test_latency_is_recorded() -> None:
    ticks = iter([1.0, 1.25])
    service = DecisionService(
        FakeDecisionProvider(confidence=0.9),
        enabled=True,
        policy=DecisionPolicy(),
        timer=lambda: next(ticks),
    )

    evaluation = service.evaluate(_request())

    assert evaluation.latency_ms == 250.0


def test_above_ceiling_context_never_reaches_the_provider() -> None:
    provider = _RecordingProvider()

    evaluation = _service(provider).evaluate(_request(secret=True))

    assert provider.seen is not None
    assert provider.seen.state == "question: which intent?"
    assert "codeword-blue" not in provider.seen.state
    assert provider.seen.context_hash.digest == _request(secret=False).context_hash.digest
    assert "note" in provider.seen.excluded_context_fields
    assert evaluation.is_decided


def test_answer_within_the_deadline_is_accepted() -> None:
    ticks = iter([0.0, 0.5])
    service = DecisionService(
        FakeDecisionProvider(confidence=0.9),
        enabled=True,
        policy=DecisionPolicy(),
        timer=lambda: next(ticks),
    )

    evaluation = service.evaluate(_request(timeout_seconds=1.0))

    assert evaluation.is_decided
    assert evaluation.latency_ms == 500.0


def test_late_valid_answer_is_rejected_as_provider_error() -> None:
    ticks = iter([0.0, 2.0])
    service = DecisionService(
        FakeDecisionProvider(confidence=0.9),
        enabled=True,
        policy=DecisionPolicy(),
        timer=lambda: next(ticks),
    )

    evaluation = service.evaluate(_request(timeout_seconds=1.0))

    assert not evaluation.is_decided
    assert evaluation.abstention_reason is AbstentionReason.PROVIDER_ERROR
    assert evaluation.latency_ms == 2000.0


def test_status_reports_disabled_and_unconfigured_states() -> None:
    disabled = DecisionService(None, enabled=False, policy=DecisionPolicy()).status()
    unconfigured = DecisionService(None, enabled=True, policy=DecisionPolicy()).status()

    assert disabled.available is False and disabled.enabled is False
    assert unconfigured.available is False and unconfigured.enabled is True
