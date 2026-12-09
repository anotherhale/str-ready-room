"""Durable decision audit: append one immutable record per evaluation.

The audit store is evidence, never an authority input.  Recording is attempted
after the decision evaluation completes and before the result is returned, and
its outcome is reported explicitly (see
``docs/decision-intelligence/AUDIT-WRITE-FAILURE-SEMANTICS.md``).

Two rules shape this service:

1. **A persistence failure never changes the decision.** Every failure is
   converted into an explicit ``AuditWriteResult``; the caller still returns the
   evaluation it already made.
2. **Tenant scope comes from the principal, never a request field.** The
   squadron id is resolved from the principal's ACTIVE membership in the same
   unit of work that appends the record.
"""
from __future__ import annotations

import logging
from datetime import datetime

from ...domain.authorization.permissions import Permission
from ...domain.shared.errors import AuthorizationError, ValidationError
from ..dto.decision_audit import (
    AUDIT_FAILURE_INVALID_RECORD,
    AUDIT_FAILURE_NO_TENANT,
    AUDIT_FAILURE_PERSISTENCE,
    AuditWriteResult,
    DecisionAuditRecord,
)
from ..dto.decisioning import DecisionEvaluation
from ..ports.clock import Clock, IdGenerator
from ..ports.identity import AuthorizationPort
from ..ports.persistence import DatabaseFactoryPort

logger = logging.getLogger("ready_room.decision_audit")

#: Bound on a single audit read.  A caller may ask for fewer, never more.
MAX_AUDIT_READ_LIMIT = 200

#: One retry with the same immutable record.  The adapter dedupes on
#: ``audit_id``, so a transient failure (or a concurrent duplicate insert)
#: cannot create a second row.
AUDIT_WRITE_ATTEMPTS = 2


class DecisionAuditService:
    """Append and read tenant-scoped decision audit records."""

    def __init__(
        self,
        database: DatabaseFactoryPort,
        authorizer: AuthorizationPort,
        clock: Clock,
        ids: IdGenerator,
    ) -> None:
        self._database = database
        self._authorizer = authorizer
        self._clock = clock
        self._ids = ids

    def record(self, principal, evaluation: DecisionEvaluation) -> AuditWriteResult | None:  # noqa: ANN001
        """Append one record for a completed evaluation.

        Returns ``None`` when there is no provider evaluation to record (the
        feature is disabled or no provider is configured), and an explicit
        ``AuditWriteResult`` otherwise.  This method never raises: a failed
        audit must not take ASK GOOSE down.
        """
        if evaluation.provider_name == "none":
            return None

        record: DecisionAuditRecord | None = None
        for attempt in range(1, AUDIT_WRITE_ATTEMPTS + 1):
            try:
                with self._database.create() as uow:
                    if record is None:
                        roster = uow.squadron.get_roster(principal.id)
                        if roster is None:
                            return self._not_persisted(AUDIT_FAILURE_NO_TENANT, evaluation)
                        # Build once so a retry reuses the same audit_id and
                        # recorded_at; the adapter compares the full record.
                        record = DecisionAuditRecord.create(
                            audit_id=self._ids.new_id(),
                            recorded_at=self._clock.now_utc(),
                            squadron_id=roster.squadron_id,
                            provenance=evaluation.provenance(),
                        )
                    stored = uow.decision_audit.append(record)
                    uow.commit()
                    return AuditWriteResult.persisted_record(stored.audit_id)
            except ValidationError:
                return self._not_persisted(AUDIT_FAILURE_INVALID_RECORD, evaluation)
            except Exception:  # noqa: BLE001 - an audit fault must never escape
                if attempt < AUDIT_WRITE_ATTEMPTS:
                    logger.warning(
                        "decision audit append failed; retrying once: "
                        "failure_code=%s decision_type=%s correlation_id=%s",
                        AUDIT_FAILURE_PERSISTENCE,
                        evaluation.request_kind.value,
                        evaluation.correlation_id,
                    )
        return self._not_persisted(AUDIT_FAILURE_PERSISTENCE, evaluation)

    def list_recent(
        self,
        principal,  # noqa: ANN001
        *,
        limit: int = 50,
        decision_type: str | None = None,
    ) -> list[DecisionAuditRecord]:
        """Return recent records for the principal's squadron, newest first.

        Reading audit evidence requires ``audit:read`` and an ACTIVE membership.
        The tenant is derived from that membership, so a caller can never ask
        for another squadron's records.
        """
        decision = self._authorizer.authorize(principal, Permission.AUDIT_READ)
        if not decision.allowed:
            raise AuthorizationError(decision.reason, code=decision.code)

        bounded = max(1, min(int(limit), MAX_AUDIT_READ_LIMIT))
        with self._database.create() as uow:
            roster = uow.squadron.get_roster(principal.id)
            if roster is None:
                raise AuthorizationError(
                    "no active squadron membership", code="forbidden_membership"
                )
            return uow.decision_audit.list_for_squadron(
                roster.squadron_id,
                limit=bounded,
                decision_type=decision_type,
            )

    def purge_before(self, principal, cutoff: datetime) -> int:  # noqa: ANN001
        """Delete whole audit records recorded before ``cutoff``; return the count.

        Retention is a squadron-management action: it requires
        ``squadron:manage`` and an ACTIVE membership.  It removes expired
        evidence only; it never edits a surviving record and never crosses the
        tenant boundary.
        """
        decision = self._authorizer.authorize(principal, Permission.SQUADRON_MANAGE)
        if not decision.allowed:
            raise AuthorizationError(decision.reason, code=decision.code)
        if not isinstance(cutoff, datetime) or cutoff.tzinfo is not None:
            raise ValidationError("cutoff must be a naive UTC datetime")
        if cutoff > self._clock.now_utc():
            raise ValidationError("cutoff must not be in the future")

        with self._database.create() as uow:
            roster = uow.squadron.get_roster(principal.id)
            if roster is None:
                raise AuthorizationError(
                    "no active squadron membership", code="forbidden_membership"
                )
            removed = uow.decision_audit.delete_recorded_before(roster.squadron_id, cutoff)
            uow.commit()
            logger.info(
                "decision audit retention: squadron=%s removed=%d cutoff=%s",
                roster.squadron_id,
                removed,
                cutoff.isoformat(),
            )
            return removed

    @staticmethod
    def _not_persisted(failure: str, evaluation: DecisionEvaluation) -> AuditWriteResult:
        logger.warning(
            "decision audit not persisted: failure=%s decision_type=%s correlation_id=%s",
            failure,
            evaluation.request_kind.value,
            evaluation.correlation_id,
        )
        return AuditWriteResult.not_persisted(failure)


__all__ = ["DecisionAuditService", "MAX_AUDIT_READ_LIMIT"]
