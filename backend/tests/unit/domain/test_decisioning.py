"""Decision contract tests: bounded shapes and explicit abstention."""
from __future__ import annotations

import pytest

from app.domain.decisioning.context import (
    ContextEnvelope,
    DataClassification,
    WithheldField,
    WithholdingReason,
)
from app.domain.decisioning.decision import (
    DEFAULT_TIMEOUT_SECONDS,
    MAX_CANDIDATES,
    MAX_TIMEOUT_SECONDS,
    AbstentionReason,
    Decision,
    DecisionKind,
    DecisionOutcome,
    DecisionRequest,
    validate_against,
    validate_provider_name,
    validate_provider_version,
)
from app.domain.shared.errors import ValidationError


def _request(*, kind: DecisionKind = DecisionKind.INTENT_ROUTING, candidates=("a", "b")):
    envelope = ContextEnvelope.from_candidates([("question", DataClassification.INTERNAL, "which?")])
    return DecisionRequest.from_context(kind, envelope, candidates=candidates)


def test_choice_must_be_one_of_the_offered_candidates() -> None:
    request = _request()
    decision = Decision(
        kind=DecisionKind.INTENT_ROUTING,
        outcome=DecisionOutcome.DECIDED,
        confidence=0.9,
        choice="invented",
    )

    with pytest.raises(ValidationError, match="not one of the offered candidates"):
        validate_against(request, decision)


def test_probability_labels_must_be_offered_candidates() -> None:
    request = _request()
    decision = Decision(
        kind=DecisionKind.INTENT_ROUTING,
        outcome=DecisionOutcome.DECIDED,
        confidence=0.9,
        choice="a",
        probabilities=(("a", 0.9), ("invented", 0.1)),
    )

    with pytest.raises(ValidationError, match="not one of the offered candidates"):
        validate_against(request, decision)


def test_answering_a_different_kind_is_malformed() -> None:
    request = _request()
    decision = Decision(
        kind=DecisionKind.WORK_CLASSIFICATION,
        outcome=DecisionOutcome.DECIDED,
        confidence=0.9,
        choice="a",
    )

    with pytest.raises(ValidationError, match="provider answered"):
        validate_against(request, decision)


def test_abstention_must_name_a_reason_and_carry_no_answer() -> None:
    with pytest.raises(ValidationError, match="must be an AbstentionReason"):
        Decision(
            kind=DecisionKind.INTENT_ROUTING,
            outcome=DecisionOutcome.ABSTAINED,
            confidence=0.0,
            reason="disabled",  # type: ignore[arg-type]
        )

    with pytest.raises(ValidationError, match="carries no choice"):
        Decision(
            kind=DecisionKind.INTENT_ROUTING,
            outcome=DecisionOutcome.ABSTAINED,
            confidence=0.0,
            reason=AbstentionReason.LOW_CONFIDENCE,
            choice="a",
        )


def test_confidence_and_score_are_bounded() -> None:
    with pytest.raises(ValidationError, match="confidence must be between"):
        Decision(
            kind=DecisionKind.RELEVANCE,
            outcome=DecisionOutcome.DECIDED,
            confidence=1.1,
            score=0.5,
        )

    with pytest.raises(ValidationError, match="score must be between"):
        Decision(
            kind=DecisionKind.RELEVANCE,
            outcome=DecisionOutcome.DECIDED,
            confidence=0.9,
            score=-0.1,
        )


def test_choice_kind_rejects_candidates_when_it_is_a_score_kind() -> None:
    with pytest.raises(ValidationError, match="does not take candidates"):
        _request(kind=DecisionKind.RELEVANCE, candidates=("a",))


def test_request_requires_a_minted_context_hash() -> None:
    with pytest.raises(ValidationError, match="ContextHash"):
        DecisionRequest(
            kind=DecisionKind.INTENT_ROUTING,
            context_hash="a" * 64,  # type: ignore[arg-type]
            candidates=("a",),
        )


def test_over_cap_fields_must_be_a_subset_of_excluded_fields() -> None:
    envelope = ContextEnvelope.from_candidates([("question", DataClassification.INTERNAL, "which?")])
    with pytest.raises(ValidationError, match="must also be excluded"):
        DecisionRequest(
            kind=DecisionKind.INTENT_ROUTING,
            context_hash=envelope.context_hash,
            candidates=("a",),
            over_cap_context_fields=("title",),
        )


def test_resource_references_are_bounded() -> None:
    envelope = ContextEnvelope.from_candidates([("question", DataClassification.INTERNAL, "which?")])
    with pytest.raises(ValidationError, match="at most 20 resource references"):
        DecisionRequest.from_context(
            DecisionKind.INTENT_ROUTING,
            envelope,
            candidates=("a",),
            resource_refs=tuple(f"task:{index}" for index in range(21)),
        )


def test_from_context_records_withholding_reasons() -> None:
    envelope = ContextEnvelope.from_candidates(
        [
            ("question", DataClassification.INTERNAL, "which?"),
            ("note", DataClassification.CONFIDENTIAL, "codeword-blue"),
            ("long_title", DataClassification.PUBLIC, "x" * 201),
        ]
    )
    request = DecisionRequest.from_context(
        DecisionKind.INTENT_ROUTING, envelope, candidates=("a",)
    )

    assert request.withheld_fields == (
        WithheldField(name="long_title", reason=WithholdingReason.OVER_CAP),
        WithheldField(name="note", reason=WithholdingReason.ABOVE_CEILING),
    )


def test_withholding_reasons_must_match_the_exclusion_cause() -> None:
    envelope = ContextEnvelope.from_candidates([("question", DataClassification.INTERNAL, "which?")])

    with pytest.raises(ValidationError, match="must be 'over_cap'"):
        DecisionRequest(
            kind=DecisionKind.INTENT_ROUTING,
            context_hash=envelope.context_hash,
            candidates=("a",),
            excluded_context_fields=("long_title",),
            over_cap_context_fields=("long_title",),
            withheld_fields=(
                WithheldField(name="long_title", reason=WithholdingReason.ABOVE_CEILING),
            ),
        )


def test_withheld_fields_must_cover_every_excluded_field() -> None:
    envelope = ContextEnvelope.from_candidates([("question", DataClassification.INTERNAL, "which?")])

    with pytest.raises(ValidationError, match="describe exactly the excluded"):
        DecisionRequest(
            kind=DecisionKind.INTENT_ROUTING,
            context_hash=envelope.context_hash,
            candidates=("a",),
            excluded_context_fields=("note",),
        )


def test_provider_identity_must_be_an_identifier() -> None:
    assert validate_provider_name("fake") == "fake"
    assert validate_provider_version("1.0") == "1.0"

    with pytest.raises(ValidationError, match="lowercase identifier"):
        validate_provider_name("Fake Provider\n")
    with pytest.raises(ValidationError, match="identifier"):
        validate_provider_version("1.0\ninjected")


def test_candidate_count_is_bounded() -> None:
    too_many = tuple(f"candidate-{index}" for index in range(MAX_CANDIDATES + 1))

    with pytest.raises(ValidationError, match=f"at most {MAX_CANDIDATES} candidates"):
        _request(candidates=too_many)


def test_an_abstention_may_not_carry_probabilities() -> None:
    with pytest.raises(ValidationError, match="carries no probabilities"):
        Decision(
            kind=DecisionKind.INTENT_ROUTING,
            outcome=DecisionOutcome.ABSTAINED,
            confidence=0.0,
            reason=AbstentionReason.MALFORMED_OUTPUT,
            probabilities=(("a", 0.5),),
        )


def test_from_context_records_envelope_metadata() -> None:
    request = _request()

    assert request.context_schema_version == "1.0"
    assert request.classification_ceiling == "internal"
    assert request.contract_version == "1.0"


def test_timeout_defaults_and_can_be_set_per_request() -> None:
    envelope = ContextEnvelope.from_candidates([("question", DataClassification.INTERNAL, "which?")])

    assert _request().timeout_seconds == DEFAULT_TIMEOUT_SECONDS
    request = DecisionRequest.from_context(
        DecisionKind.INTENT_ROUTING, envelope, candidates=("a",), timeout_seconds=2.5
    )
    assert request.timeout_seconds == 2.5


def test_timeout_is_bounded() -> None:
    envelope = ContextEnvelope.from_candidates([("question", DataClassification.INTERNAL, "which?")])

    for bad in (0, -1, MAX_TIMEOUT_SECONDS + 1, True):
        with pytest.raises(ValidationError, match="timeout_seconds"):
            DecisionRequest(
                kind=DecisionKind.INTENT_ROUTING,
                context_hash=envelope.context_hash,
                candidates=("a",),
                timeout_seconds=bad,  # type: ignore[arg-type]
            )
