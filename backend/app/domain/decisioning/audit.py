"""Immutable decision-audit record: evidence, never authority.

A record is written *after* a decision evaluation is finalised.  It carries the
bounded provenance facts needed to explain the evaluation later and deliberately
has nowhere to put raw context, prompt text, secrets, credentials, or a
principal.  Withheld context is represented by field *names and reasons* only.

Records are append-only.  The type is frozen and has no mutator, so the
application boundary cannot edit history in place; retention removes whole
records, it never rewrites one.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime

from ..shared.errors import ValidationError
from .context import DataClassification, WithheldField, WithholdingReason
from .decision import (
    MAX_CORRELATION_LENGTH,
    MAX_RESOURCE_REF_LENGTH,
    MAX_RESOURCE_REFS,
    MAX_TIMEOUT_SECONDS,
    AbstentionReason,
    DecisionKind,
    DecisionOutcome,
    validate_provider_name,
    validate_provider_version,
)

MAX_IDENTIFIER_LENGTH = 64
_HASH_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class DecisionAuditRecord:
    """One durable, append-only decision evaluation record."""

    decision_id: str
    squadron_id: str
    recorded_at: datetime
    decision_type: str
    context_hash: str
    context_schema_version: str
    classification_ceiling: str
    provider: str
    provider_version: str
    contract_version: str
    confidence: float
    threshold: float
    policy_version: str
    timeout_seconds: float
    outcome: str
    latency_ms: float
    abstention_reason: str | None = None
    correlation_id: str | None = None
    excluded_fields: tuple[str, ...] = ()
    over_cap_fields: tuple[str, ...] = ()
    withheld_fields: tuple[WithheldField, ...] = ()
    resource_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        _require_identifier(self.decision_id, "decision_id")
        _require_identifier(self.squadron_id, "squadron_id")
        _require_naive_utc(self.recorded_at)

        try:
            DecisionKind(self.decision_type)
        except ValueError as exc:
            raise ValidationError(f"unknown decision type: {self.decision_type!r}") from exc
        try:
            DecisionOutcome(self.outcome)
        except ValueError as exc:
            raise ValidationError(f"unknown decision outcome: {self.outcome!r}") from exc

        _validate_abstention(self.outcome, self.abstention_reason)

        if not isinstance(self.context_hash, str) or not _HASH_RE.fullmatch(self.context_hash):
            raise ValidationError("context_hash must be a lowercase 64-character hex digest")

        try:
            ceiling = DataClassification(self.classification_ceiling)
        except ValueError as exc:
            raise ValidationError(
                f"unknown classification ceiling: {self.classification_ceiling!r}"
            ) from exc
        if ceiling is DataClassification.RESTRICTED:
            raise ValidationError("restricted context may never be recorded")

        validate_provider_name(self.provider)
        validate_provider_version(self.provider_version)
        _require_non_empty(self.contract_version, "contract_version")
        _require_non_empty(self.policy_version, "policy_version")
        _require_non_empty(self.context_schema_version, "context_schema_version")

        _require_unit_interval(self.confidence, "confidence")
        _require_unit_interval(self.threshold, "threshold")
        _require_non_negative(self.latency_ms, "latency_ms")
        _require_timeout(self.timeout_seconds)

        if self.correlation_id is not None:
            _require_optional_bounded(self.correlation_id, "correlation_id", MAX_CORRELATION_LENGTH)

        _validate_field_names(self.excluded_fields, "excluded_fields")
        _validate_field_names(self.over_cap_fields, "over_cap_fields")
        if not set(self.over_cap_fields) <= set(self.excluded_fields):
            raise ValidationError("over-cap fields must also be excluded fields")
        _validate_withheld(self.excluded_fields, self.over_cap_fields, self.withheld_fields)

        if len(self.resource_refs) > MAX_RESOURCE_REFS:
            raise ValidationError(f"at most {MAX_RESOURCE_REFS} resource references are allowed")
        for ref in self.resource_refs:
            if not isinstance(ref, str) or not ref.strip():
                raise ValidationError("resource references must be non-empty strings")
            if len(ref) > MAX_RESOURCE_REF_LENGTH:
                raise ValidationError(
                    f"a resource reference may be at most {MAX_RESOURCE_REF_LENGTH} characters"
                )

    @property
    def is_decided(self) -> bool:
        return self.outcome == DecisionOutcome.DECIDED.value

    def to_dict(self) -> dict[str, object]:
        """Flat, JSON-safe view for adapters and tests.

        Only names are kept for withheld context; there is no field holding a
        withheld value.
        """
        return {
            "decision_id": self.decision_id,
            "squadron_id": self.squadron_id,
            "recorded_at": self.recorded_at.isoformat(),
            "decision_type": self.decision_type,
            "context_hash": self.context_hash,
            "context_schema_version": self.context_schema_version,
            "classification_ceiling": self.classification_ceiling,
            "provider": self.provider,
            "provider_version": self.provider_version,
            "contract_version": self.contract_version,
            "confidence": self.confidence,
            "threshold": self.threshold,
            "policy_version": self.policy_version,
            "timeout_seconds": self.timeout_seconds,
            "outcome": self.outcome,
            "abstention_reason": self.abstention_reason,
            "latency_ms": self.latency_ms,
            "correlation_id": self.correlation_id,
            "excluded_fields": list(self.excluded_fields),
            "over_cap_fields": list(self.over_cap_fields),
            "withheld_fields": [
                {"name": withheld.name, "reason": withheld.reason.value}
                for withheld in self.withheld_fields
            ],
            "resource_refs": list(self.resource_refs),
        }


def _require_identifier(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{label} must be a non-empty string")
    if len(value) > MAX_IDENTIFIER_LENGTH:
        raise ValidationError(f"{label} may be at most {MAX_IDENTIFIER_LENGTH} characters")
    return value


def _require_non_empty(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{label} must be a non-empty string")
    return value


def _require_optional_bounded(value: object, label: str, limit: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{label} must be a string")
    if len(value) > limit:
        raise ValidationError(f"{label} may be at most {limit} characters")
    return value


def _require_naive_utc(value: object) -> None:
    if not isinstance(value, datetime):
        raise ValidationError("recorded_at must be a datetime")
    if value.tzinfo is not None:
        raise ValidationError("recorded_at must be naive UTC")


def _require_unit_interval(value: object, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{label} must be a number")
    if not 0.0 <= float(value) <= 1.0:
        raise ValidationError(f"{label} must be between 0.0 and 1.0")


def _require_non_negative(value: object, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{label} must be a number")
    if not math.isfinite(float(value)) or float(value) < 0.0:
        raise ValidationError(f"{label} must be a finite non-negative number")


def _require_timeout(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError("timeout_seconds must be a number")
    if not 0.0 < float(value) <= MAX_TIMEOUT_SECONDS:
        raise ValidationError(
            f"timeout_seconds must be greater than 0 and at most {MAX_TIMEOUT_SECONDS}"
        )


def _validate_abstention(outcome: str, reason: str | None) -> None:
    if outcome == DecisionOutcome.DECIDED.value:
        if reason is not None:
            raise ValidationError("a decided record must not carry an abstention reason")
        return
    try:
        AbstentionReason(reason)  # type: ignore[arg-type]
    except ValueError as exc:
        raise ValidationError("an abstained record requires an AbstentionReason") from exc


def _validate_field_names(names: tuple[str, ...], label: str) -> None:
    if len(set(names)) != len(names):
        raise ValidationError(f"{label} must not repeat")
    for name in names:
        WithheldField(name=name, reason=WithholdingReason.ABOVE_CEILING)


def _validate_withheld(
    excluded: tuple[str, ...],
    over_cap: tuple[str, ...],
    withheld: tuple[WithheldField, ...],
) -> None:
    by_name: dict[str, WithholdingReason] = {}
    for field in withheld:
        if not isinstance(field, WithheldField):
            raise ValidationError("withheld_fields must contain WithheldField values")
        if field.name in by_name:
            raise ValidationError(f"duplicate withheld field: {field.name!r}")
        by_name[field.name] = field.reason
    if set(by_name) != set(excluded):
        raise ValidationError("withheld fields must describe exactly the excluded fields")
    over_cap_names = set(over_cap)
    for name, reason in by_name.items():
        expected = (
            WithholdingReason.OVER_CAP if name in over_cap_names else WithholdingReason.ABOVE_CEILING
        )
        if reason is not expected:
            raise ValidationError(f"withholding reason for {name!r} must be {expected.value!r}")


__all__ = [
    "DecisionAuditRecord",
    "MAX_IDENTIFIER_LENGTH",
]
