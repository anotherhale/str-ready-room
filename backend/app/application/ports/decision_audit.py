"""Application-owned port for durable decision audit persistence.

The port is intentionally narrow and append-only.  There is no update: evidence
may be added and read, never rewritten.  The one destructive operation is
whole-record retention (``delete_recorded_before``), which removes expired rows
and can never change the content of a surviving record.  Implementations
translate their own failures into ``PersistenceError``; the application service
decides how to report an unwritten record.
"""
from __future__ import annotations

from datetime import datetime
from typing import Protocol, runtime_checkable

from ..dto.decision_audit import DecisionAuditRecord


@runtime_checkable
class DecisionAuditPort(Protocol):
    """Append-only, tenant-scoped storage for decision audit records."""

    def append(self, record: DecisionAuditRecord) -> DecisionAuditRecord:
        """Persist one record and return the stored record.

        Idempotent on ``audit_id``: appending an identical record twice returns
        the existing record and creates no second row.  A different record under
        an existing id is a conflict, not an overwrite.
        """
        ...

    def get_by_id(self, audit_id: str, squadron_id: str) -> DecisionAuditRecord | None:
        """Return a record only when it belongs to ``squadron_id``."""
        ...

    def list_for_squadron(
        self,
        squadron_id: str,
        *,
        limit: int = 50,
        decision_type: str | None = None,
    ) -> list[DecisionAuditRecord]:
        """Return recent records for one squadron, newest first."""
        ...

    def delete_recorded_before(self, squadron_id: str, cutoff: datetime) -> int:
        """Delete whole records recorded before ``cutoff``; return the count.

        Retention removes expired evidence only.  It never mutates a surviving
        record and never crosses the tenant boundary.
        """
        ...


__all__ = ["DecisionAuditPort"]
