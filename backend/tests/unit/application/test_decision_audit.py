"""Decision audit contract and write-failure semantics.

The audit trail records evidence only.  These tests pin the invariants that keep
it from becoming an authority: a record carries no question text, no principal,
and no raw context; a persistence failure is reported as a failure and never
silently swallowed; and a skipped write is distinguishable from a stored one.
"""
from __future__ import annotations

import logging
from dataclasses import fields
from datetime import UTC, datetime, timedelta
from typing import cast

import pytest

from app.application.dto.decision_audit import (
    AUDIT_FAILURE_INVALID_RECORD,
    AUDIT_FAILURE_NO_TENANT,
    AUDIT_FAILURE_PERSISTENCE,
    AuditWriteResult,
    DecisionAuditRecord,
)
from app.application.dto.decisioning import DecisionEvaluation
from app.application.ports.persistence import (
    CalendarEventRepository,
    CategoryRepository,
    DatabasePort,
    EmailSourceRepository,
    PersistenceError,
    RecurrenceRuleRepository,
    SettingsRepository,
    TaskRepository,
)
from app.application.services.decision_audit import (
    AUDIT_WRITE_ATTEMPTS,
    MAX_AUDIT_READ_LIMIT,
    DecisionAuditService,
)
from app.domain.authorization.authorization_service import (
    AuthorizationContext,
    AuthorizationDecision,
)
from app.domain.authorization.permissions import Permission
from app.domain.decisioning.decision import (
    AbstentionReason,
    Decision,
    DecisionKind,
    DecisionOutcome,
)
from app.domain.identity.principal import Principal
from app.domain.shared.clock import FixedClock
from app.domain.shared.errors import AuthorizationError, ValidationError
from app.domain.squadron.entities import Membership, Squadron
from app.domain.squadron.roster import SquadronRoster
from app.domain.squadron.teams import DutyPosition, DutyPositionAssignment, Team, TeamMembership

NOW = datetime(2026, 3, 10, 13, 0, 0)


class _SequentialIds:
    def __init__(self) -> None:
        self._next = 0

    def new_id(self) -> str:
        self._next += 1
        return f"audit-{self._next}"


class _Principal:
    def __init__(self, user_id: str = "maverick") -> None:
        self.id = user_id


class _Roster:
    squadron_id = "squadron-1"


class _SquadronRepo:
    """``SquadronRepository`` double: the audit path only reads the roster.

    Unused members raise so this double cannot drift from the port unnoticed.
    """

    _UNUSED = "the decision-audit path only calls get_roster"

    def __init__(self, roster: _Roster | None) -> None:
        self._roster = roster
        self.lookups: list[str] = []

    def get_roster(self, user_id: str) -> SquadronRoster | None:
        self.lookups.append(user_id)
        return cast(SquadronRoster | None, self._roster)

    def save_squadron(self, squadron: Squadron) -> Squadron:
        raise AssertionError(self._UNUSED)

    def save_membership(self, membership: Membership) -> Membership:
        raise AssertionError(self._UNUSED)

    def save_team(self, team: Team) -> Team:
        raise AssertionError(self._UNUSED)

    def save_team_membership(self, membership: TeamMembership, *, squadron_id: str) -> TeamMembership:
        raise AssertionError(self._UNUSED)

    def save_duty_position(self, position: DutyPosition) -> DutyPosition:
        raise AssertionError(self._UNUSED)

    def save_assignment(
        self, assignment: DutyPositionAssignment, *, squadron_id: str
    ) -> DutyPositionAssignment:
        raise AssertionError(self._UNUSED)

    def exists_any(self) -> bool:
        raise AssertionError(self._UNUSED)

    def clear(self) -> int:
        raise AssertionError(self._UNUSED)


class _AuditRepo:
    def __init__(
        self,
        *,
        existing: DecisionAuditRecord | None = None,
        fail_on: str | None = None,
        removed: int = 0,
        fail_times: int = 0,
    ):
        self.existing = existing
        self.fail_on = fail_on
        self.removed = removed
        self.fail_times = fail_times
        self.appended: list[DecisionAuditRecord] = []
        self.attempts: list[DecisionAuditRecord] = []
        self.list_calls: list[tuple[str, int, str | None]] = []
        self.retention_calls: list[tuple[str, datetime]] = []

    def append(self, record: DecisionAuditRecord) -> DecisionAuditRecord:
        self.attempts.append(record)
        if self.fail_on == "append":
            raise PersistenceError("simulated append failure")
        if self.fail_on == "invalid":
            raise ValidationError("simulated invalid record")
        if self.fail_times and len(self.attempts) <= self.fail_times:
            raise PersistenceError("simulated transient append failure")
        if self.existing is not None:
            return self.existing
        self.appended.append(record)
        return record

    def list_for_squadron(
        self,
        squadron_id: str,
        *,
        limit: int = 50,
        decision_type: str | None = None,
    ) -> list[DecisionAuditRecord]:
        self.list_calls.append((squadron_id, limit, decision_type))
        return list(self.appended)

    def delete_recorded_before(self, squadron_id: str, cutoff: datetime) -> int:
        self.retention_calls.append((squadron_id, cutoff))
        return self.removed

    def get_by_id(self, audit_id: str, squadron_id: str) -> DecisionAuditRecord | None:
        raise AssertionError("the decision-audit service never reads a single record")


class _UnitOfWork:
    """Honest ``DatabasePort`` double: the audit service only reaches two repos.

    The unused members raise instead of returning a stub so the double cannot
    drift from the port without a type error (the #142/#174 gate).
    """

    _UNUSED = "the decision-audit tests only use squadron and decision_audit"

    def __init__(
        self,
        squadron: _SquadronRepo,
        audit: _AuditRepo,
        *,
        fail_on_commit: bool = False,
    ) -> None:
        self.squadron = squadron
        self.decision_audit = audit
        self._fail_on_commit = fail_on_commit
        self.committed = False
        self.rolled_back = False

    @property
    def tasks(self) -> TaskRepository:
        raise AssertionError(self._UNUSED)

    @property
    def recurrence_rules(self) -> RecurrenceRuleRepository:
        raise AssertionError(self._UNUSED)

    @property
    def settings(self) -> SettingsRepository:
        raise AssertionError(self._UNUSED)

    @property
    def categories(self) -> CategoryRepository:
        raise AssertionError(self._UNUSED)

    @property
    def calendar_events(self) -> CalendarEventRepository:
        raise AssertionError(self._UNUSED)

    @property
    def email_sources(self) -> EmailSourceRepository:
        raise AssertionError(self._UNUSED)

    def commit(self) -> None:
        if self._fail_on_commit:
            raise PersistenceError("simulated commit failure")
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True

    def __enter__(self) -> DatabasePort:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None


class _Database:
    def __init__(self, uow: _UnitOfWork) -> None:
        self._uow = uow

    def create(self) -> DatabasePort:
        return self._uow

    def init_schema(self) -> None:
        return None


class _Authorizer:
    def __init__(self, *, allowed: bool = True, reason: str = "ok", code: str = "ok") -> None:
        self._allowed = allowed
        self._reason = reason
        self._code = code
        self.calls: list[object] = []

    def authorize(
        self,
        principal: Principal,
        permission: Permission,
        resource: object | None = None,
        context: AuthorizationContext | None = None,
    ) -> AuthorizationDecision:
        self.calls.append(permission)
        return AuthorizationDecision(
            allowed=self._allowed,
            permission=permission,
            reason=self._reason,
            code=self._code,
        )


def _evaluation(*, outcome: DecisionOutcome = DecisionOutcome.DECIDED) -> DecisionEvaluation:
    decision = (
        Decision(
            kind=DecisionKind.INTENT_ROUTING,
            outcome=DecisionOutcome.DECIDED,
            confidence=0.91,
            choice="administrative_load",
        )
        if outcome is DecisionOutcome.DECIDED
        else Decision(
            kind=DecisionKind.INTENT_ROUTING,
            outcome=DecisionOutcome.ABSTAINED,
            confidence=0.2,
            reason=AbstentionReason.LOW_CONFIDENCE,
        )
    )
    return DecisionEvaluation(
        request_kind=DecisionKind.INTENT_ROUTING,
        context_hash="a" * 64,
        context_schema_version="1.0",
        classification_ceiling="internal",
        correlation_id="corr-1",
        provider_name="fake",
        provider_version="1.0",
        contract_version="1.0",
        decision=decision,
        latency_ms=3.5,
        threshold=0.5,
        policy_version="1.0",
        timeout_seconds=20.0,
    )


def _service(
    *,
    roster: _Roster | None = _Roster(),
    audit: _AuditRepo | None = None,
    fail_on_commit: bool = False,
    authorizer: _Authorizer | None = None,
) -> tuple[DecisionAuditService, _UnitOfWork, _Authorizer]:
    uow = _UnitOfWork(_SquadronRepo(roster), audit or _AuditRepo(), fail_on_commit=fail_on_commit)
    authorizer = authorizer or _Authorizer()
    service = DecisionAuditService(_Database(uow), authorizer, FixedClock(NOW), _SequentialIds())
    return service, uow, authorizer


def test_record_carries_evidence_but_no_subject_text_or_principal() -> None:
    record = DecisionAuditRecord.create(
        audit_id="audit-1",
        recorded_at=NOW,
        squadron_id="squadron-1",
        provenance=_evaluation().provenance(),
    )

    assert {field.name for field in fields(record)} == {
        "audit_id",
        "recorded_at",
        "squadron_id",
        "provenance",
    }
    payload = record.to_dict()
    assert set(payload) == {"audit_id", "recorded_at", "squadron_id", "provenance"}
    provenance = payload["provenance"]
    assert isinstance(provenance, dict)
    assert provenance["outcome"] == "decided"
    assert provenance["decision_type"] == "intent_routing"
    assert "question" not in provenance


def test_record_rejects_aware_timestamps() -> None:
    with pytest.raises(ValidationError):
        DecisionAuditRecord.create(
            audit_id="audit-1",
            recorded_at=datetime(2026, 3, 10, 13, 0, tzinfo=UTC),
            squadron_id="squadron-1",
            provenance=_evaluation().provenance(),
        )


def test_record_requires_tenant_identity() -> None:
    with pytest.raises(ValidationError):
        DecisionAuditRecord.create(
            audit_id="audit-1",
            recorded_at=NOW,
            squadron_id=" ",
            provenance=_evaluation().provenance(),
        )


def test_successful_write_reports_persisted_record() -> None:
    service, uow, _ = _service()

    result = service.record(_Principal(), _evaluation())

    assert result is not None
    assert result.persisted is True
    assert result.audit_id == "audit-1"
    assert result.failure is None
    assert uow.committed is True
    assert len(uow.decision_audit.appended) == 1
    stored = uow.decision_audit.appended[0]
    assert stored.squadron_id == "squadron-1"
    assert stored.recorded_at == NOW


def test_abstentions_are_recorded_too() -> None:
    service, uow, _ = _service()

    result = service.record(_Principal(), _evaluation(outcome=DecisionOutcome.ABSTAINED))

    assert result is not None and result.persisted is True
    stored = uow.decision_audit.appended[0]
    assert stored.provenance.outcome == "abstained"
    assert stored.provenance.abstention_reason == "low_confidence"


def test_no_provider_write_is_skipped_not_faked() -> None:
    evaluation = _evaluation()
    evaluation = DecisionEvaluation(
        request_kind=evaluation.request_kind,
        context_hash=evaluation.context_hash,
        context_schema_version=evaluation.context_schema_version,
        classification_ceiling=evaluation.classification_ceiling,
        correlation_id=evaluation.correlation_id,
        provider_name="none",
        provider_version=evaluation.provider_version,
        contract_version=evaluation.contract_version,
        decision=evaluation.decision,
        latency_ms=evaluation.latency_ms,
        threshold=evaluation.threshold,
        policy_version=evaluation.policy_version,
        timeout_seconds=evaluation.timeout_seconds,
    )
    service, uow, _ = _service()

    result = service.record(_Principal(), evaluation)

    assert result is None
    assert uow.decision_audit.appended == []
    assert uow.committed is False


def test_append_failure_is_reported_and_does_not_raise() -> None:
    service, _, _ = _service(audit=_AuditRepo(fail_on="append"))

    result = service.record(_Principal(), _evaluation())

    assert result is not None
    assert result.persisted is False
    assert result.audit_id is None
    assert result.failure == AUDIT_FAILURE_PERSISTENCE


def test_commit_failure_is_reported_and_does_not_raise() -> None:
    service, _, _ = _service(fail_on_commit=True)

    result = service.record(_Principal(), _evaluation())

    assert result is not None
    assert result.persisted is False
    assert result.failure == AUDIT_FAILURE_PERSISTENCE


def test_transient_append_failure_is_retried_with_the_same_record() -> None:
    audit = _AuditRepo(fail_times=1)
    service, uow, _ = _service(audit=audit)

    result = service.record(_Principal(), _evaluation())

    assert result is not None and result.persisted is True
    assert len(audit.attempts) == 2
    assert audit.attempts[0] == audit.attempts[1]
    assert len(uow.decision_audit.appended) == 1


def test_retry_is_bounded_and_reports_persistence_failure() -> None:
    audit = _AuditRepo(fail_times=AUDIT_WRITE_ATTEMPTS)
    service, _, _ = _service(audit=audit)

    result = service.record(_Principal(), _evaluation())

    assert result is not None
    assert result.persisted is False
    assert result.failure == AUDIT_FAILURE_PERSISTENCE
    assert len(audit.attempts) == AUDIT_WRITE_ATTEMPTS


def test_invalid_record_is_reported_as_invalid_not_persistence() -> None:
    service, _, _ = _service(audit=_AuditRepo(fail_on="invalid"))

    result = service.record(_Principal(), _evaluation())

    assert result is not None
    assert result.persisted is False
    assert result.failure == AUDIT_FAILURE_INVALID_RECORD


def test_missing_squadron_membership_skips_write_without_append() -> None:
    service, uow, _ = _service(roster=None)

    result = service.record(_Principal("stranger"), _evaluation())

    assert result is not None
    assert result.persisted is False
    assert result.failure == AUDIT_FAILURE_NO_TENANT
    assert uow.decision_audit.appended == []


def test_duplicate_audit_id_returns_existing_record_idempotently() -> None:
    existing = DecisionAuditRecord.create(
        audit_id="audit-1",
        recorded_at=NOW,
        squadron_id="squadron-1",
        provenance=_evaluation().provenance(),
    )
    service, uow, _ = _service(audit=_AuditRepo(existing=existing))

    result = service.record(_Principal(), _evaluation())

    assert result is not None
    assert result.persisted is True
    assert result.audit_id == "audit-1"
    assert uow.committed is True


def test_list_recent_requires_audit_read() -> None:
    authorizer = _Authorizer(allowed=False, reason="not permitted", code="forbidden")
    service, _, _ = _service(authorizer=authorizer)

    with pytest.raises(AuthorizationError) as excinfo:
        service.list_recent(_Principal())

    assert excinfo.value.code == "forbidden"


def test_list_recent_requires_active_membership() -> None:
    service, _, _ = _service(roster=None)

    with pytest.raises(AuthorizationError) as excinfo:
        service.list_recent(_Principal())

    assert excinfo.value.code == "forbidden_membership"


def test_list_recent_is_tenant_scoped_and_bounded() -> None:
    service, uow, _ = _service()

    service.list_recent(_Principal(), limit=10_000, decision_type="intent_routing")

    squadron_id, limit, decision_type = uow.decision_audit.list_calls[0]
    assert squadron_id == "squadron-1"
    assert limit == MAX_AUDIT_READ_LIMIT
    assert decision_type == "intent_routing"


def test_audit_write_result_rejects_a_success_with_failure_code() -> None:
    with pytest.raises(ValidationError):
        AuditWriteResult(persisted=True, audit_id="audit-1", failure=AUDIT_FAILURE_PERSISTENCE)


def test_audit_write_result_requires_a_known_failure_code() -> None:
    with pytest.raises(ValidationError):
        AuditWriteResult(persisted=False, failure="made_up")


def test_purge_requires_squadron_manage() -> None:
    authorizer = _Authorizer(allowed=False, reason="not permitted", code="forbidden")
    service, _, _ = _service(authorizer=authorizer)

    with pytest.raises(AuthorizationError) as excinfo:
        service.purge_before(_Principal(), NOW)

    assert excinfo.value.code == "forbidden"


def test_purge_is_tenant_scoped_and_returns_the_removed_count() -> None:
    audit = _AuditRepo(removed=4)
    service, uow, authorizer = _service(audit=audit)

    removed = service.purge_before(_Principal(), NOW)

    assert removed == 4
    assert audit.retention_calls == [("squadron-1", NOW)]
    assert uow.committed is True
    assert authorizer.calls == [Permission.SQUADRON_MANAGE]


def test_purge_requires_active_membership() -> None:
    service, _, _ = _service(roster=None)

    with pytest.raises(AuthorizationError) as excinfo:
        service.purge_before(_Principal(), NOW)

    assert excinfo.value.code == "forbidden_membership"


def test_purge_rejects_an_aware_cutoff() -> None:
    service, uow, _ = _service()

    with pytest.raises(ValidationError):
        service.purge_before(_Principal(), datetime(2026, 3, 10, 13, 0, tzinfo=UTC))

    assert uow.decision_audit.retention_calls == []


def test_purge_rejects_a_future_cutoff() -> None:
    service, uow, _ = _service()

    with pytest.raises(ValidationError):
        service.purge_before(_Principal(), NOW + timedelta(days=1))

    assert uow.decision_audit.retention_calls == []


def test_purge_logs_the_removed_count_only(caplog) -> None:
    service, _, _ = _service(audit=_AuditRepo(removed=3))

    with caplog.at_level(logging.INFO, logger="ready_room.decision_audit"):
        service.purge_before(_Principal(), NOW)

    assert "removed=3" in caplog.text
    assert "squadron-1" in caplog.text
