"""Decision-audit service semantics: failure modes, scoping, and read policy."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime

import pytest

from app.application.dto.decision_audit import AuditStatus
from app.application.dto.decisioning import DecisionEvaluation
from app.application.ports.decision_audit import DecisionAuditError
from app.application.services.decision_audit import DecisionAuditService
from app.domain.decisioning.context import WithheldField, WithholdingReason
from app.domain.decisioning.decision import Decision, DecisionKind, DecisionOutcome
from app.domain.identity.principal import Principal
from app.domain.shared.errors import AuthorizationError, ValidationError

SQUADRON = "squadron-alpha"
OTHER_SQUADRON = "squadron-bravo"


class _Roster:
    def __init__(self, squadron_id: str) -> None:
        self.squadron_id = squadron_id


class _SquadronRepository:
    def __init__(self, rosters: dict[str, str]) -> None:
        self._rosters = rosters

    def get_roster(self, user_id: str) -> _Roster | None:
        squadron_id = self._rosters.get(user_id)
        return _Roster(squadron_id) if squadron_id is not None else None


class _AuditRepository:
    def __init__(self, *, fail_times: int = 0) -> None:
        self.records: list = []
        self.attempted_decision_ids: list[str] = []
        self._fail_times = fail_times

    def append(self, record):
        self.attempted_decision_ids.append(record.decision_id)
        if self._fail_times > 0:
            self._fail_times -= 1
            raise DecisionAuditError("store unavailable")
        self.records.append(record)
        return record

    def list(self, squadron_id: str, *, limit: int = 50, offset: int = 0):
        scoped = [r for r in self.records if r.squadron_id == squadron_id]
        scoped.sort(key=lambda r: (r.recorded_at, r.decision_id), reverse=True)
        return scoped[offset : offset + limit]

    def count(self, squadron_id: str) -> int:
        return sum(1 for r in self.records if r.squadron_id == squadron_id)


class _UnitOfWork:
    def __init__(self, squadron, audit) -> None:
        self.squadron = squadron
        self.decision_audit = audit
        self.committed = False

    def commit(self) -> None:
        self.committed = True

    def __enter__(self):
        return self

    def __exit__(self, *exc_info) -> None:
        return None


class _Database:
    def __init__(self, audit, *, rosters: dict[str, str] | None = None) -> None:
        self.squadron = _SquadronRepository(
            rosters if rosters is not None else {"user-1": SQUADRON}
        )
        self.audit = audit

    def create(self) -> _UnitOfWork:
        return _UnitOfWork(self.squadron, self.audit)


class _Clock:
    def now_utc(self) -> datetime:
        return datetime(2026, 3, 10, 13, 0, 0)


class _Ids:
    def __init__(self) -> None:
        self._n = 0

    def new_id(self) -> str:
        self._n += 1
        return f"decision-{self._n}"


class _Allow:
    def __init__(self, allowed: bool = True, code: str = "forbidden") -> None:
        self.allowed = allowed
        self.code = code
        self.reason = "not permitted"

    def authorize(self, _principal, _permission):
        return self


def _evaluation() -> DecisionEvaluation:
    decision = Decision(
        kind=DecisionKind.INTENT_ROUTING,
        outcome=DecisionOutcome.DECIDED,
        confidence=0.91,
        choice="administrative_load",
    )
    return DecisionEvaluation(
        request_kind=DecisionKind.INTENT_ROUTING,
        context_hash="b" * 64,
        context_schema_version="context.v1",
        classification_ceiling="internal",
        correlation_id=None,
        provider_name="fake",
        provider_version="1.0.0",
        contract_version="decision.v1",
        decision=decision,
        latency_ms=4.0,
        threshold=0.5,
        policy_version="policy.v1",
        timeout_seconds=20.0,
        excluded_context_fields=("briefing_text",),
        withheld_context_fields=(
            WithheldField(name="briefing_text", reason=WithholdingReason.ABOVE_CEILING),
        ),
    )


def _service(audit=None, *, allowed: bool = True, **kwargs) -> DecisionAuditService:
    return DecisionAuditService(
        _Database(audit if audit is not None else _AuditRepository()),
        _Clock(),
        _Ids(),
        _Allow(allowed),
        **kwargs,
    )


def _principal(user_id: str = "user-1") -> Principal:
    return Principal(id=user_id, display_name="User", timezone="America/New_York")


def test_record_persists_one_scoped_record() -> None:
    audit = _AuditRepository()
    result = _service(audit).record(_evaluation(), user_id="user-1")

    assert result.status is AuditStatus.PERSISTED
    assert result.attempts == 1
    assert result.record is not None
    assert result.record.squadron_id == SQUADRON
    assert len(audit.records) == 1


def test_retry_reuses_the_decision_id_so_append_stays_idempotent() -> None:
    audit = _AuditRepository(fail_times=1)
    result = _service(audit).record(_evaluation(), user_id="user-1")

    assert result.status is AuditStatus.PERSISTED
    assert result.attempts == 2
    assert audit.attempted_decision_ids[0] == audit.attempted_decision_ids[1]
    assert len(audit.records) == 1


def test_persistent_failure_is_reported_and_never_raised() -> None:
    result = _service(_AuditRepository(fail_times=5)).record(_evaluation(), user_id="user-1")

    assert result.status is AuditStatus.FAILED
    assert result.error == "audit_write_failed"
    assert result.record is None


def test_unresolved_membership_records_nothing() -> None:
    audit = _AuditRepository()
    result = _service(audit).record(_evaluation(), user_id="stranger")

    assert result.status is AuditStatus.FAILED
    assert result.error == "audit_scope_unresolved"
    assert audit.records == []


def test_disabled_store_skips_without_writing() -> None:
    audit = _AuditRepository()
    result = _service(audit, enabled=False).record(_evaluation(), user_id="user-1")

    assert result.status is AuditStatus.SKIPPED_DISABLED
    assert audit.records == []


def test_required_auditing_cannot_be_enabled_while_disabled() -> None:
    with pytest.raises(ValidationError):
        _service(enabled=False, required=True)


def test_list_records_requires_the_audit_permission() -> None:
    with pytest.raises(AuthorizationError) as excinfo:
        _service(allowed=False).list_records(_principal())
    assert excinfo.value.code == "forbidden"


def test_list_records_is_scoped_to_the_callers_squadron() -> None:
    audit = _AuditRepository()
    service = _service(audit)
    service.record(_evaluation(), user_id="user-1")
    audit.records.append(
        replace(audit.records[0], decision_id="other-1", squadron_id=OTHER_SQUADRON)
    )

    page = service.list_records(_principal())

    assert page.total == 1
    assert [r.squadron_id for r in page.records] == [SQUADRON]


def test_list_records_rejects_unbounded_or_negative_paging() -> None:
    service = _service()
    for kwargs in ({"limit": 0}, {"limit": 201}, {"offset": -1}):
        with pytest.raises(ValidationError):
            service.list_records(_principal(), **kwargs)


def test_list_records_requires_active_membership() -> None:
    with pytest.raises(AuthorizationError) as excinfo:
        _service().list_records(_principal("stranger"))
    assert excinfo.value.code == "forbidden_membership"
