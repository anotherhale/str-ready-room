"""DecisionService tests: fail closed, abstain explicitly, record provenance."""
from __future__ import annotations

import json

from app.application.dto.decisioning import DecisionPolicy
from app.application.services.decision_service import DecisionService
from app.decisioning.providers.fake import FakeDecisionProvider
from app.domain.decisioning.context import ContextEnvelope, DataClassification
from app.domain.decisioning.decision import (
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


def _request(*, kind: DecisionKind = DecisionKind.INTENT_ROUTING, secret: bool = False) -> DecisionRequest:
    return DecisionRequest.from_context(
        kind,
        _envelope(secret=secret),
        candidates=("a", "b") if kind.is_choice else (),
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
    policy = DecisionPolicy(supported_kinds=frozenset({DecisionKind.INTENT_ROUTING}))

    evaluation = _service(provider, policy=policy).evaluate(
        _request(kind=DecisionKind.RELEVANCE)
    )

    assert evaluation.abstention_reason is AbstentionReason.UNSUPPORTED_DECISION
    assert provider.calls == 0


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
        thresholds={DecisionKind.INTENT_ROUTING: 0.95, DecisionKind.RELEVANCE: 0.4}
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


def test_status_reports_disabled_and_unconfigured_states() -> None:
    disabled = DecisionService(None, enabled=False, policy=DecisionPolicy()).status()
    unconfigured = DecisionService(None, enabled=True, policy=DecisionPolicy()).status()

    assert disabled.available is False and disabled.enabled is False
    assert unconfigured.available is False and unconfigured.enabled is True
