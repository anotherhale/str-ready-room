"""Application-owned port for the durable decision-audit store.

The port is technology-independent: it speaks only in the immutable domain
record and explicit scope arguments.  It deliberately exposes no update method,
so the application boundary cannot rewrite history.  A retried append of the
same ``decision_id`` returns the stored record instead of inserting a duplicate.

Reads take ``squadron_id`` resolved from the authenticated principal, never from
a request field.  An adapter must filter in SQL and raise
``DecisionAuditNotFound`` when a record is outside the caller's squadron, so a
cross-tenant read cannot confirm existence.

The port lives outside the decisioning core on purpose: evidence storage is not
an authority input, and no provider may reach it.
"""
from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from ...domain.decisioning.audit import DecisionAuditRecord


class DecisionAuditError(Exception):
    """An audit write or read failed.

    Application services catch this type; they must never let a failure change a
    decision outcome or grant authority.
    """

    code = "decision_audit_error"


class DecisionAuditNotFound(DecisionAuditError):
    """The record does not exist in the caller's squadron."""

    code = "decision_audit_not_found"


@runtime_checkable
class DecisionAuditPort(Protocol):
    """Append-only persistence for decision provenance."""

    def append(self, record: DecisionAuditRecord) -> DecisionAuditRecord:
        """Persist one record, idempotently by ``decision_id``."""
        ...

    def list(
        self,
        squadron_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
    ) -> list[DecisionAuditRecord]:
        """Return records for one squadron, newest first."""
        ...

    def count(self, squadron_id: str) -> int:
        """Count records for one squadron."""
        ...

    def delete_recorded_before(self, squadron_id: str, cutoff: datetime) -> int:
        """Delete whole records older than ``cutoff``; never mutate one."""
        ...


__all__ = [
    "DecisionAuditError",
    "DecisionAuditNotFound",
    "DecisionAuditPort",
]
