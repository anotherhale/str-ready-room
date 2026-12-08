"""Durable decision audit: record an evaluation, never change it.

The service is the only application path to ``DecisionAuditPort``.  It records
after an evaluation is finalised, resolves the squadron from the authenticated
principal (never from a request field), and reports an explicit audit status.

Failure semantics (design gate, Issue #166): a failed write never raises into the
decision path, never changes a decision, and is never reported as durably
audited.  One bounded retry reuses the same ``decision_id`` so the adapter
deduplicates instead of duplicating.  Strict mode
(``READY_ROOM_DECISION_AUDIT_REQUIRED``) turns a failed write into an
``audit_unavailable`` abstention at the use-case layer; failing closed here means
"no decision", never "allow".
"""
from __future__ import annotations

import logging

from ...domain.authorization.permissions import Permission
from ...domain.shared.errors import AuthorizationError, ValidationError
from ..dto.decision_audit import (
    AuditedEvaluation,
    AuditStatus,
    DecisionAuditPage,
    audit_record_from_provenance,
)
from ..dto.decisioning import DecisionEvaluation
from ..ports.clock import Clock, IdGenerator
from ..ports.decision_audit import DecisionAuditError
from ..ports.identity import AuthorizationPort
from ..ports.persistence import DatabaseFactoryPort

DEFAULT_PAGE_LIMIT = 50
MAX_PAGE_LIMIT = 200
MAX_AUDIT_ATTEMPTS = 2

WRITE_FAILED_CODE = "audit_write_failed"
INVALID_RECORD_CODE = "audit_record_invalid"
UNSCOPED_CODE = "audit_scope_unresolved"

logger = logging.getLogger(__name__)


class DecisionAuditService:
    """Append-only decision provenance, scoped to the actor's squadron."""

    def __init__(
        self,
        database: DatabaseFactoryPort,
        clock: Clock,
        ids: IdGenerator,
        authorizer: AuthorizationPort,
        *,
        enabled: bool = True,
        required: bool = False,
        max_attempts: int = MAX_AUDIT_ATTEMPTS,
    ) -> None:
        if required and not enabled:
            raise ValidationError(
                "required auditing cannot be enabled while the store is disabled"
            )
        if max_attempts < 1:
            raise ValidationError("max_attempts must be at least 1")
        self._database = database
        self._clock = clock
        self._ids = ids
        self._authorizer = authorizer
        self._enabled = enabled
        self._required = required
        self._max_attempts = max_attempts

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def required(self) -> bool:
        return self._required

    def record(self, evaluation: DecisionEvaluation, *, user_id: str) -> AuditedEvaluation:
        """Persist one evaluation; never raise into the decision path."""
        if not self._enabled:
            return AuditedEvaluation(evaluation, AuditStatus.SKIPPED_DISABLED)

        decision_id = self._ids.new_id()
        recorded_at = self._clock.now_utc()
        provenance = evaluation.provenance()

        for attempt in range(1, self._max_attempts + 1):
            try:
                with self._database.create() as uow:
                    roster = uow.squadron.get_roster(user_id)
                    if roster is None:
                        return AuditedEvaluation(
                            evaluation, AuditStatus.FAILED, error=UNSCOPED_CODE, attempts=attempt
                        )
                    record = audit_record_from_provenance(
                        provenance,
                        decision_id=decision_id,
                        squadron_id=roster.squadron_id,
                        recorded_at=recorded_at,
                    )
                    stored = uow.decision_audit.append(record)
                    uow.commit()
                return AuditedEvaluation(
                    evaluation, AuditStatus.PERSISTED, record=stored, attempts=attempt
                )
            except ValidationError:
                return AuditedEvaluation(
                    evaluation, AuditStatus.FAILED, error=INVALID_RECORD_CODE, attempts=attempt
                )
            except DecisionAuditError:
                code = WRITE_FAILED_CODE
            except Exception:  # noqa: BLE001 - persistence must not break a decision
                code = WRITE_FAILED_CODE
            logger.warning(
                "decision_audit_write_failed",
                extra={"decision_id": decision_id, "attempt": attempt, "error_code": code},
            )

        return AuditedEvaluation(
            evaluation, AuditStatus.FAILED, error=code, attempts=self._max_attempts
        )

    def list_records(
        self,
        principal,  # noqa: ANN001 - domain Principal
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> DecisionAuditPage:
        """Return the caller's squadron records, newest first."""
        self._require_audit_read(principal)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE_LIMIT:
            raise ValidationError(f"limit must be between 1 and {MAX_PAGE_LIMIT}")
        if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
            raise ValidationError("offset must be zero or greater")

        with self._database.create() as uow:
            roster = uow.squadron.get_roster(principal.id)
            if roster is None:
                raise AuthorizationError(
                    "an ACTIVE squadron membership is required", code="forbidden_membership"
                )
            records = uow.decision_audit.list(roster.squadron_id, limit=limit, offset=offset)
            total = uow.decision_audit.count(roster.squadron_id)
        return DecisionAuditPage(tuple(records), total, limit, offset)

    def _require_audit_read(self, principal) -> None:  # noqa: ANN001
        decision = self._authorizer.authorize(principal, Permission.AUDIT_READ)
        if not decision.allowed:
            raise AuthorizationError(decision.reason, code=decision.code)


__all__ = [
    "DEFAULT_PAGE_LIMIT",
    "MAX_AUDIT_ATTEMPTS",
    "MAX_PAGE_LIMIT",
    "DecisionAuditService",
]
