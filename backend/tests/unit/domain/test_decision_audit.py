"""Decision audit record: append-only evidence with no raw content."""
from __future__ import annotations

from dataclasses import FrozenInstanceError, fields
from datetime import UTC, datetime

import pytest

from app.application.dto.decision_audit import audit_record_from_provenance
from app.application.dto.decisioning import DecisionProvenance
from app.domain.decisioning.audit import DecisionAuditRecord
from app.domain.decisioning.context import WithheldField, WithholdingReason
from app.domain.decisioning.decision import AbstentionReason
from app.domain.shared.errors import ValidationError

HASH = "a" * 64
RECORDED_AT = datetime(2026, 3, 10, 13, 0, 0)
RAW_QUESTION = "which task should I defer this afternoon"


def _record(**overrides) -> DecisionAuditRecord:
    values = {
        "decision_id": "decision-1",
        "squadron_id": "squadron-1",
        "recorded_at": RECORDED_AT,
        "decision_type": "intent_routing",
        "context_hash": HASH,
        "context_schema_version": "1.0",
        "classification_ceiling": "internal",
        "provider": "fake",
        "provider_version": "1.0",
        "contract_version": "1.0",
        "confidence": 0.9,
        "threshold": 0.5,
        "policy_version": "1.0",
        "timeout_seconds": 20.0,
        "outcome": "decided",
        "latency_ms": 12.5,
        "abstention_reason": None,
        "correlation_id": "corr-1",
        "excluded_fields": (),
        "over_cap_fields": (),
        "withheld_fields": (),
        "resource_refs": (),
    }
    values.update(overrides)
    return DecisionAuditRecord(**values)


def _provenance(**overrides) -> DecisionProvenance:
    values = {
        "decision_type": "intent_routing",
        "context_hash": HASH,
        "context_schema_version": "1.0",
        "classification_ceiling": "internal",
        "provider": "fake",
        "provider_version": "1.0",
        "contract_version": "1.0",
        "confidence": 0.9,
        "threshold": 0.5,
        "policy_version": "1.0",
        "timeout_seconds": 20.0,
        "outcome": "decided",
        "abstention_reason": None,
        "latency_ms": 12.5,
        "correlation_id": "corr-1",
        "excluded_fields": (),
        "over_cap_fields": (),
        "withheld_fields": (),
        "resource_refs": (),
    }
    values.update(overrides)
    return DecisionProvenance(**values)


def test_record_is_immutable_and_has_no_editable_state() -> None:
    record = _record()

    with pytest.raises(FrozenInstanceError):
        record.outcome = "abstained"  # type: ignore[misc]

    assert not hasattr(record, "__dict__")


def test_record_has_nowhere_to_put_raw_context_or_identity() -> None:
    forbidden = {
        "context",
        "context_text",
        "email",
        "message",
        "message_text",
        "principal",
        "principal_id",
        "prompt",
        "question",
        "secret",
        "token",
        "user_id",
    }

    assert not forbidden & {item.name for item in fields(DecisionAuditRecord)}


def test_decided_record_rejects_an_abstention_reason() -> None:
    with pytest.raises(ValidationError, match="must not carry an abstention reason"):
        _record(abstention_reason="low_confidence")


def test_abstained_record_requires_a_known_reason() -> None:
    with pytest.raises(ValidationError, match="requires an AbstentionReason"):
        _record(outcome="abstained", abstention_reason=None)
    with pytest.raises(ValidationError, match="requires an AbstentionReason"):
        _record(outcome="abstained", abstention_reason="invented")

    record = _record(outcome="abstained", abstention_reason="disabled", confidence=0.0)
    assert record.is_decided is False


def test_restricted_context_may_never_be_recorded() -> None:
    with pytest.raises(ValidationError, match="restricted context may never be recorded"):
        _record(classification_ceiling="restricted")


def test_unknown_decision_type_and_outcome_are_rejected() -> None:
    with pytest.raises(ValidationError, match="unknown decision type"):
        _record(decision_type="invented")
    with pytest.raises(ValidationError, match="unknown decision outcome"):
        _record(outcome="invented")


def test_recorded_at_must_be_naive_utc() -> None:
    with pytest.raises(ValidationError, match="naive UTC"):
        _record(recorded_at=datetime(2026, 3, 10, 13, 0, 0, tzinfo=UTC))


def test_context_hash_must_be_a_hex_digest() -> None:
    with pytest.raises(ValidationError, match="64-character hex digest"):
        _record(context_hash="raw context text")


def test_withheld_names_and_reasons_must_agree() -> None:
    with pytest.raises(ValidationError, match="over-cap fields must also be excluded"):
        _record(over_cap_fields=("question",))

    with pytest.raises(ValidationError, match="exactly the excluded fields"):
        _record(
            excluded_fields=("question",),
            withheld_fields=(),
        )

    with pytest.raises(ValidationError, match="must be 'over_cap'"):
        _record(
            excluded_fields=("question",),
            over_cap_fields=("question",),
            withheld_fields=(WithheldField("question", WithholdingReason.ABOVE_CEILING),),
        )

    record = _record(
        excluded_fields=("question", "mail_subject"),
        over_cap_fields=("question",),
        withheld_fields=(
            WithheldField("question", WithholdingReason.OVER_CAP),
            WithheldField("mail_subject", WithholdingReason.ABOVE_CEILING),
        ),
    )
    assert record.over_cap_fields == ("question",)


def test_bounds_hold_for_confidence_latency_and_timeout() -> None:
    with pytest.raises(ValidationError, match="confidence must be between"):
        _record(confidence=1.5)
    with pytest.raises(ValidationError, match="latency_ms must be a finite"):
        _record(latency_ms=-1)
    with pytest.raises(ValidationError, match="timeout_seconds must be greater than 0"):
        _record(timeout_seconds=0)


def test_strict_audit_mode_has_an_abstention_reason() -> None:
    assert AbstentionReason("audit_unavailable") is AbstentionReason.AUDIT_UNAVAILABLE

    record = _record(outcome="abstained", abstention_reason="audit_unavailable")
    assert record.is_decided is False


def test_mapping_keeps_names_and_drops_withheld_values() -> None:
    provenance = _provenance(
        excluded_fields=("question",),
        over_cap_fields=("question",),
        withheld_fields=(WithheldField("question", WithholdingReason.OVER_CAP),),
    )

    record = audit_record_from_provenance(
        provenance,
        decision_id="decision-2",
        squadron_id="squadron-1",
        recorded_at=RECORDED_AT,
    )

    assert record.decision_id == "decision-2"
    assert record.excluded_fields == ("question",)
    assert record.withheld_fields == (WithheldField("question", WithholdingReason.OVER_CAP),)

    serialised = record.to_dict()
    assert serialised["withheld_fields"] == [{"name": "question", "reason": "over_cap"}]
    assert RAW_QUESTION not in repr(serialised)
