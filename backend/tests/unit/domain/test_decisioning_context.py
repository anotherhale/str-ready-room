"""Context envelope tests: classification is enforced before the hash."""
from __future__ import annotations

import pytest

from app.domain.decisioning.context import (
    ContextEnvelope,
    ContextField,
    ContextHash,
    DataClassification,
    WithheldField,
    WithholdingReason,
)
from app.domain.shared.errors import ValidationError


def _envelope(*fields: ContextField, ceiling: DataClassification = DataClassification.INTERNAL):
    return ContextEnvelope.from_fields(fields, ceiling=ceiling)


def test_above_ceiling_field_cannot_influence_hash_or_state() -> None:
    public = ContextField("task_id", DataClassification.PUBLIC, "task-1")
    internal = ContextField("question", DataClassification.INTERNAL, "what is due?")
    secret = ContextField("secret_note", DataClassification.CONFIDENTIAL, "codeword-blue")

    with_secret = _envelope(public, internal, secret)
    without_secret = _envelope(public, internal)

    assert with_secret.context_hash == without_secret.context_hash
    assert "codeword-blue" not in with_secret.approved_state
    assert "secret_note" in with_secret.excluded_field_names
    assert with_secret.withheld_fields == (
        WithheldField(name="secret_note", reason=WithholdingReason.ABOVE_CEILING),
    )


def test_restricted_can_never_be_a_ceiling() -> None:
    with pytest.raises(ValidationError, match="restricted context may never leave"):
        ContextEnvelope.from_fields([], ceiling=DataClassification.RESTRICTED)


def test_over_cap_value_is_withheld_and_named_not_hashed() -> None:
    envelope = ContextEnvelope.from_candidates(
        [
            ("task_id", DataClassification.PUBLIC, "task-1"),
            ("long_title", DataClassification.INTERNAL, "x" * 201),
        ]
    )

    assert "long_title" in envelope.excluded_field_names
    assert "long_title" in envelope.over_cap_field_names
    assert "x" * 201 not in envelope.approved_state
    assert envelope.context_hash == ContextEnvelope.from_candidates(
        [("task_id", DataClassification.PUBLIC, "task-1")]
    ).context_hash


def test_hash_is_stable_and_order_independent() -> None:
    first = ContextField("a", DataClassification.PUBLIC, "1")
    second = ContextField("b", DataClassification.PUBLIC, "2")

    assert _envelope(first, second).context_hash == _envelope(second, first).context_hash


def test_hash_describes_the_normalized_value_that_travels() -> None:
    raw = _envelope(ContextField("note", DataClassification.INTERNAL, "a\x00b"))
    rendered = _envelope(ContextField("note", DataClassification.INTERNAL, "a b"))

    assert raw.context_hash == rendered.context_hash
    assert raw.approved_state == "note: a b"
    assert "\x00" not in raw.approved_state


def test_duplicate_field_names_are_rejected() -> None:
    with pytest.raises(ValidationError, match="duplicate context field"):
        ContextEnvelope.from_fields(
            [
                ContextField("task_id", DataClassification.PUBLIC, "a"),
                ContextField("task_id", DataClassification.PUBLIC, "b"),
            ]
        )


def test_field_names_must_be_identifiers() -> None:
    with pytest.raises(ValidationError, match="lowercase identifier"):
        ContextField("Task ID", DataClassification.PUBLIC, "a")


def test_a_context_hash_cannot_be_constructed_by_a_caller() -> None:
    with pytest.raises(ValidationError, match="may only be minted"):
        ContextHash("a" * 64)


def test_schema_version_is_recorded() -> None:
    envelope = ContextEnvelope.from_fields(
        [ContextField("a", DataClassification.PUBLIC, "1")], schema_version="1.0"
    )

    assert envelope.schema_version == "1.0"


def test_withheld_and_included_cannot_describe_one_field() -> None:
    with pytest.raises(ValidationError, match="both included and withheld"):
        ContextEnvelope(
            fields=(ContextField("a", DataClassification.PUBLIC, "1"),),
            withheld_field_names=("a",),
        )
