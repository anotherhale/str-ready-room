"""Build a durable audit record from safe-to-record decision provenance.

This is a pure mapping.  It copies field *names and reasons* for withheld
context and never reaches into the assembled context or the provider's answer
beyond the facts already present in ``DecisionProvenance``.

The surrounding DTOs carry the audit *outcome* back to the caller, so a failed
durable write is reported rather than assumed: a provider response is not the
same thing as a durably audited evaluation.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from ...domain.decisioning.audit import DecisionAuditRecord
from .decisioning import DecisionEvaluation, DecisionProvenance


class AuditStatus(str, Enum):
    """Whether an evaluation's record is durably stored."""

    PERSISTED = "persisted"
    FAILED = "failed"
    SKIPPED_DISABLED = "skipped_disabled"


@dataclass(frozen=True, slots=True)
class AuditedEvaluation:
    """One evaluation plus the result of trying to record it."""

    evaluation: DecisionEvaluation
    status: AuditStatus
    record: DecisionAuditRecord | None = None
    error: str | None = None
    attempts: int = 0

    @property
    def audit_record_id(self) -> str | None:
        return self.record.decision_id if self.record is not None else None

    @property
    def is_durably_audited(self) -> bool:
        return self.status is AuditStatus.PERSISTED


@dataclass(frozen=True, slots=True)
class DecisionAuditPage:
    """One squadron-scoped page of audit records, newest first."""

    records: tuple[DecisionAuditRecord, ...]
    total: int
    limit: int
    offset: int


def audit_record_from_provenance(
    provenance: DecisionProvenance,
    *,
    decision_id: str,
    squadron_id: str,
    recorded_at: datetime,
) -> DecisionAuditRecord:
    return DecisionAuditRecord(
        decision_id=decision_id,
        squadron_id=squadron_id,
        recorded_at=recorded_at,
        decision_type=provenance.decision_type,
        context_hash=provenance.context_hash,
        context_schema_version=provenance.context_schema_version,
        classification_ceiling=provenance.classification_ceiling,
        provider=provenance.provider,
        provider_version=provenance.provider_version,
        contract_version=provenance.contract_version,
        confidence=provenance.confidence,
        threshold=provenance.threshold,
        policy_version=provenance.policy_version,
        timeout_seconds=provenance.timeout_seconds,
        outcome=provenance.outcome,
        abstention_reason=provenance.abstention_reason,
        latency_ms=provenance.latency_ms,
        correlation_id=provenance.correlation_id,
        excluded_fields=provenance.excluded_fields,
        over_cap_fields=provenance.over_cap_fields,
        withheld_fields=provenance.withheld_fields,
        resource_refs=provenance.resource_refs,
    )


__all__ = [
    "AuditStatus",
    "AuditedEvaluation",
    "DecisionAuditPage",
    "audit_record_from_provenance",
]
