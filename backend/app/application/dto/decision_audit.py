"""Application-owned durable decision audit contract.

A ``DecisionAuditRecord`` is the immutable, persistable evidence of one
completed decision evaluation. It wraps the already-bounded
``DecisionProvenance`` and adds only the facts needed to store and retrieve it:
an audit id, a recorded-at instant, and the tenant scope.

There is deliberately no field for the question, raw context, a withheld
value, a principal identifier, a permission, or a secret.  The record is
evidence, never an authority input.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from ...domain.decisioning.decision import DecisionKind, DecisionOutcome
from ...domain.shared.errors import ValidationError
from .decisioning import DecisionProvenance, closed_candidates

MAX_AUDIT_ID_CHARS = 64
MAX_SQUADRON_ID_CHARS = 36

#: Bounded failure codes surfaced when an audit record is not persisted.
AUDIT_FAILURE_NO_TENANT = "no_tenant"
AUDIT_FAILURE_PERSISTENCE = "persistence_unavailable"
AUDIT_FAILURE_INVALID_RECORD = "invalid_record"
AUDIT_FAILURE_NOT_CONFIGURED = "audit_not_configured"

AUDIT_FAILURE_CODES: frozenset[str] = frozenset(
    {
        AUDIT_FAILURE_NO_TENANT,
        AUDIT_FAILURE_PERSISTENCE,
        AUDIT_FAILURE_INVALID_RECORD,
        AUDIT_FAILURE_NOT_CONFIGURED,
    }
)


def validate_decision_audit_invariant(provenance: DecisionProvenance) -> None:
    """Enforce the invariant a *newly written* audit row must satisfy.

    A decided choice decision names the option it chose and no score; a decided
    score decision records its score and no chosen value; an abstention carries
    neither.  This is the single definition shared by ``DecisionAuditRecord``
    (built through ``create``) and the append-only repository (called from
    ``append``), so no write path can persist an inconsistent new row.

    It is deliberately **not** called on the read path.  A legacy (pre-v4) row
    may carry a decided outcome with a null ``chosen_value`` because the value
    was never stored, and ``DecisionAuditRecord`` must still read it back.
    """
    kind = DecisionKind(provenance.decision_type)
    if provenance.outcome == DecisionOutcome.DECIDED.value:
        if kind.is_choice:
            if provenance.chosen_value is None:
                raise ValidationError("a decided choice evaluation must record chosen_value")
            closed = closed_candidates(kind)
            if closed is None:
                # Fail closed: a choice kind with no application-defined closed
                # set cannot prove the value is a bounded identifier, so a new
                # row for it must not be persisted rather than store free text.
                raise ValidationError(
                    f"{kind.value} has no closed candidate set; refusing an unbounded chosen_value"
                )
            if provenance.chosen_value not in closed:
                raise ValidationError(
                    f"chosen_value {provenance.chosen_value!r} is not a member "
                    f"of the closed set for {kind.value}"
                )
            if provenance.score is not None:
                raise ValidationError("a decided choice evaluation cannot carry a score")
        else:
            if provenance.score is None:
                raise ValidationError("a decided score evaluation must record a score")
            if provenance.chosen_value is not None:
                raise ValidationError("a decided score evaluation cannot carry a chosen_value")
    else:
        if provenance.chosen_value is not None or provenance.score is not None:
            raise ValidationError("an abstained evaluation carries no chosen_value and no score")


@dataclass(frozen=True, slots=True)
class DecisionAuditRecord:
    """One immutable, tenant-scoped decision audit record."""

    audit_id: str
    recorded_at: datetime
    squadron_id: str
    provenance: DecisionProvenance

    def __post_init__(self) -> None:
        if not isinstance(self.audit_id, str) or not self.audit_id.strip():
            raise ValidationError("audit_id must be a non-empty string")
        if len(self.audit_id) > MAX_AUDIT_ID_CHARS:
            raise ValidationError(f"audit_id must be {MAX_AUDIT_ID_CHARS} characters or fewer")
        if not isinstance(self.squadron_id, str) or not self.squadron_id.strip():
            raise ValidationError("squadron_id must be a non-empty string")
        if len(self.squadron_id) > MAX_SQUADRON_ID_CHARS:
            raise ValidationError(
                f"squadron_id must be {MAX_SQUADRON_ID_CHARS} characters or fewer"
            )
        if not isinstance(self.recorded_at, datetime):
            raise ValidationError("recorded_at must be a datetime")
        if self.recorded_at.tzinfo is not None:
            raise ValidationError("recorded_at must be naive UTC")
        if not isinstance(self.provenance, DecisionProvenance):
            raise ValidationError("provenance must be a DecisionProvenance")

    @classmethod
    def create(
        cls,
        *,
        audit_id: str,
        recorded_at: datetime,
        squadron_id: str,
        provenance: DecisionProvenance,
    ) -> DecisionAuditRecord:
        # The forward contract for *new* evidence: a decided choice decision
        # must name the option it chose, and a decided score decision must
        # record its score.  The direct constructor stays tolerant so a legacy
        # (pre-v4) row, which never stored the chosen value, still reads back.
        validate_decision_audit_invariant(provenance)
        return cls(
            audit_id=audit_id,
            recorded_at=recorded_at,
            squadron_id=squadron_id,
            provenance=provenance,
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "audit_id": self.audit_id,
            "recorded_at": self.recorded_at.isoformat() + "Z",
            "squadron_id": self.squadron_id,
            "provenance": self.provenance.to_dict(),
        }


@dataclass(frozen=True, slots=True)
class AuditWriteResult:
    """Explicit outcome of an attempt to append one audit record.

    ``persisted`` is the only field a caller needs to decide whether the
    decision has durable provenance.  It is never inferred from the decision
    result, and a failure never changes the decision.
    """

    persisted: bool
    audit_id: str | None = None
    failure: str | None = None

    def __post_init__(self) -> None:
        if self.persisted:
            if not self.audit_id:
                raise ValidationError("a persisted audit result requires an audit_id")
            if self.failure is not None:
                raise ValidationError("a persisted audit result cannot carry a failure code")
        else:
            if self.audit_id is not None:
                raise ValidationError("an unpersisted audit result cannot carry an audit_id")
            if self.failure not in AUDIT_FAILURE_CODES:
                raise ValidationError("an unpersisted audit result requires a known failure code")

    @classmethod
    def persisted_record(cls, audit_id: str) -> AuditWriteResult:
        return cls(persisted=True, audit_id=audit_id)

    @classmethod
    def not_persisted(cls, failure: str) -> AuditWriteResult:
        return cls(persisted=False, failure=failure)


__all__ = [
    "AUDIT_FAILURE_CODES",
    "AUDIT_FAILURE_INVALID_RECORD",
    "AUDIT_FAILURE_NOT_CONFIGURED",
    "AUDIT_FAILURE_NO_TENANT",
    "AUDIT_FAILURE_PERSISTENCE",
    "AuditWriteResult",
    "DecisionAuditRecord",
    "validate_decision_audit_invariant",
]
