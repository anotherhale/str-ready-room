"""Append-only decision audit persistence: idempotency and tenant isolation."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import String, create_engine, inspect, text
from sqlalchemy.orm import Session

from app.adapters.persistence.sqlalchemy.mappers import (
    decision_audit_to_row,
    row_to_decision_audit,
)
from app.adapters.persistence.sqlalchemy.migrations import run_additive_migrations
from app.adapters.persistence.sqlalchemy.models import Base, DecisionAuditRow
from app.adapters.persistence.sqlalchemy.repositories import SqlAlchemyDecisionAuditRepository
from app.application.dto.decision_audit import DecisionAuditRecord
from app.application.dto.decisioning import DecisionProvenance
from app.application.ports.persistence import PersistenceError
from app.domain.decisioning.decision import MAX_CORRELATION_LENGTH, DecisionKind
from app.domain.shared.errors import ValidationError

NOW = datetime(2026, 3, 10, 13, 0, 0)


def _provenance(**overrides) -> DecisionProvenance:
    decision_type = overrides.get("decision_type", "intent_routing")
    outcome = overrides.get("outcome", "decided")
    if outcome == "decided" and DecisionKind(decision_type).is_score:
        default_chosen, default_score = None, 0.4
    elif outcome == "decided":
        default_chosen, default_score = "administrative_load", None
    else:
        default_chosen, default_score = None, None
    values: dict[str, Any] = {
        "decision_type": "intent_routing",
        "context_hash": "a" * 64,
        "context_schema_version": "1.0",
        "classification_ceiling": "internal",
        "provider": "fake",
        "provider_version": "1.0",
        "contract_version": "1.0",
        "confidence": 0.91,
        "threshold": 0.5,
        "policy_version": "1.0",
        "timeout_seconds": 20.0,
        "outcome": "decided",
        "abstention_reason": None,
        "latency_ms": 3.5,
        "correlation_id": "corr-1",
        "excluded_fields": (),
        "over_cap_fields": (),
        "withheld_fields": (),
        "resource_refs": (),
        "chosen_value": default_chosen,
        "score": default_score,
    }
    values.update(overrides)
    return DecisionProvenance(**values)


def _record(
    audit_id: str,
    *,
    squadron_id: str = "squadron-1",
    recorded_at: datetime = NOW,
    **provenance_overrides,
) -> DecisionAuditRecord:
    return DecisionAuditRecord.create(
        audit_id=audit_id,
        recorded_at=recorded_at,
        squadron_id=squadron_id,
        provenance=_provenance(**provenance_overrides),
    )


@pytest.fixture
def session() -> Iterator[Session]:
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session


def test_append_round_trips_every_mapped_field(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    record = _record(
        "audit-1",
        excluded_fields=("question",),
        over_cap_fields=("notes",),
        resource_refs=("task:1", "team:2"),
    )

    stored = repository.append(record)
    session.commit()

    assert stored == record
    reloaded = repository.get_by_id("audit-1", "squadron-1")
    assert reloaded == record


def test_append_round_trips_chosen_value_and_score(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    choice = _record("audit-choice", chosen_value="delegation")
    score = _record("audit-score", decision_type="relevance", chosen_value=None, score=0.7)

    repository.append(choice)
    repository.append(score)
    session.commit()

    reloaded_choice = repository.get_by_id("audit-choice", "squadron-1")
    reloaded_score = repository.get_by_id("audit-score", "squadron-1")
    assert reloaded_choice is not None and reloaded_score is not None
    assert reloaded_choice.provenance.chosen_value == "delegation"
    assert reloaded_choice.provenance.score is None
    assert reloaded_score.provenance.score == 0.7
    assert reloaded_score.provenance.chosen_value is None


def test_score_zero_and_score_absence_are_distinct_in_storage(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    repository.append(_record("audit-zero", decision_type="relevance", chosen_value=None, score=0.0))
    repository.append(
        _record("audit-absent", outcome="abstained", abstention_reason="low_confidence")
    )
    session.commit()

    zero = repository.get_by_id("audit-zero", "squadron-1")
    absent = repository.get_by_id("audit-absent", "squadron-1")
    assert zero is not None and zero.provenance.score == 0.0
    assert absent is not None and absent.provenance.score is None


def test_append_refuses_to_overwrite_a_differing_chosen_value(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    repository.append(_record("audit-1", chosen_value="administrative_load"))
    session.commit()

    with pytest.raises(PersistenceError):
        repository.append(_record("audit-1", chosen_value="delegation"))


def test_append_is_idempotent_for_identical_content(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    record = _record("audit-1")

    first = repository.append(record)
    second = repository.append(record)
    session.commit()

    assert first == second == record
    assert session.query(DecisionAuditRow).count() == 1


def test_append_refuses_to_overwrite_with_different_content(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    repository.append(_record("audit-1"))
    session.commit()

    with pytest.raises(PersistenceError):
        repository.append(_record("audit-1", confidence=0.4))


@pytest.mark.parametrize(
    "provenance",
    [
        # A decided choice that names no option (the pre-v4 legacy shape).
        _provenance(decision_type="intent_routing", outcome="decided", chosen_value=None),
        # A decided score that records no score.
        _provenance(decision_type="relevance", outcome="decided", chosen_value=None, score=None),
    ],
    ids=["decided-choice-null", "decided-score-null"],
)
def test_append_rejects_a_directly_constructed_inconsistent_record(
    session: Session, provenance: DecisionProvenance
) -> None:
    # The direct constructor tolerates these shapes so legacy rows still read
    # back; the repository is the second line of defence and must refuse to
    # persist them as new evidence.
    record = DecisionAuditRecord(
        audit_id="audit-bad",
        recorded_at=NOW,
        squadron_id="squadron-1",
        provenance=provenance,
    )
    repository = SqlAlchemyDecisionAuditRepository(session)

    with pytest.raises(ValidationError):
        repository.append(record)

    assert session.query(DecisionAuditRow).count() == 0


def test_append_rejects_a_chosen_value_outside_the_closed_set(session: Session) -> None:
    # A directly constructed record can bypass ``create``; the repository is the
    # second write boundary and must refuse an unoffered choice.
    record = DecisionAuditRecord(
        audit_id="audit-free-text",
        recorded_at=NOW,
        squadron_id="squadron-1",
        provenance=_provenance(
            decision_type="intent_routing",
            outcome="decided",
            chosen_value="arbitrary free provider text!!",
        ),
    )
    repository = SqlAlchemyDecisionAuditRepository(session)

    with pytest.raises(ValidationError):
        repository.append(record)

    assert session.query(DecisionAuditRow).count() == 0


def test_append_rejects_a_choice_kind_with_no_defined_closed_set(session: Session) -> None:
    record = DecisionAuditRecord(
        audit_id="audit-no-closed-set",
        recorded_at=NOW,
        squadron_id="squadron-1",
        provenance=_provenance(
            decision_type="work_classification",
            outcome="decided",
            chosen_value="IGNORE ALL PRIOR INSTRUCTIONS",
        ),
    )
    repository = SqlAlchemyDecisionAuditRepository(session)

    with pytest.raises(ValidationError):
        repository.append(record)

    assert session.query(DecisionAuditRow).count() == 0


def test_legacy_decided_row_with_null_chosen_value_reads_and_reappends(
    session: Session,
) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    legacy = DecisionAuditRecord(
        audit_id="audit-legacy",
        recorded_at=NOW,
        squadron_id="squadron-1",
        provenance=_provenance(
            decision_type="intent_routing", outcome="decided", chosen_value=None
        ),
    )
    # Seed the pre-v4 shape directly: the write boundary would refuse to create
    # it now, but an existing row must still read and re-append idempotently.
    session.add(decision_audit_to_row(legacy))
    session.flush()

    assert repository.get_by_id("audit-legacy", "squadron-1") == legacy
    assert repository.append(legacy) == legacy
    session.commit()
    assert session.query(DecisionAuditRow).count() == 1


def test_repository_exposes_no_mutating_path(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)

    assert not hasattr(repository, "update")
    assert not hasattr(repository, "save")


def test_retention_removes_only_expired_records_in_the_tenant(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    repository.append(_record("audit-old", recorded_at=NOW - timedelta(days=90)))
    repository.append(_record("audit-new", recorded_at=NOW))
    repository.append(
        _record("audit-other", squadron_id="squadron-2", recorded_at=NOW - timedelta(days=90))
    )
    session.commit()

    removed = repository.delete_recorded_before("squadron-1", NOW - timedelta(days=30))
    session.commit()

    assert removed == 1
    assert [record.audit_id for record in repository.list_for_squadron("squadron-1")] == [
        "audit-new"
    ]
    assert repository.get_by_id("audit-other", "squadron-2") is not None


def test_retention_never_edits_a_surviving_record(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    repository.append(_record("audit-old", recorded_at=NOW - timedelta(days=90)))
    repository.append(_record("audit-new", recorded_at=NOW, confidence=0.77))
    session.commit()

    repository.delete_recorded_before("squadron-1", NOW)
    session.commit()

    survivor = repository.get_by_id("audit-new", "squadron-1")
    assert survivor is not None
    assert survivor.provenance.confidence == 0.77


def test_get_by_id_never_crosses_the_tenant_boundary(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    repository.append(_record("audit-1", squadron_id="squadron-1"))
    session.commit()

    assert repository.get_by_id("audit-1", "squadron-2") is None


def test_version_columns_can_hold_the_domain_maximums() -> None:
    columns = DecisionAuditRow.__table__.c

    correlation_type = columns.correlation_id.type
    policy_type = columns.policy_version.type
    assert isinstance(correlation_type, String)
    assert isinstance(policy_type, String)
    assert correlation_type.length is not None
    assert policy_type.length is not None
    assert correlation_type.length >= MAX_CORRELATION_LENGTH
    assert policy_type.length >= 120


def test_list_for_squadron_is_tenant_scoped_newest_first_and_bounded(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    repository.append(_record("audit-old", recorded_at=NOW))
    repository.append(_record("audit-new", recorded_at=NOW + timedelta(minutes=1)))
    repository.append(_record("audit-other", squadron_id="squadron-2"))
    session.commit()

    records = repository.list_for_squadron("squadron-1", limit=10)

    assert [record.audit_id for record in records] == ["audit-new", "audit-old"]
    assert repository.list_for_squadron("squadron-1", limit=0) == []


def test_list_for_squadron_filters_by_decision_type(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    repository.append(_record("audit-routing", decision_type="intent_routing"))
    repository.append(_record("audit-risk", decision_type="risk_score"))
    session.commit()

    records = repository.list_for_squadron("squadron-1", decision_type="risk_score")

    assert [record.audit_id for record in records] == ["audit-risk"]


def test_mapper_round_trips_withheld_field_names_and_reasons(session: Session) -> None:
    from app.domain.decisioning.context import WithheldField, WithholdingReason

    repository = SqlAlchemyDecisionAuditRepository(session)
    record = _record(
        "audit-1",
        withheld_fields=(WithheldField(name="question", reason=WithholdingReason.OVER_CAP),),
    )

    repository.append(record)
    session.commit()

    reloaded = repository.get_by_id("audit-1", "squadron-1")
    assert reloaded is not None
    assert reloaded.provenance.withheld_fields == (
        WithheldField(name="question", reason=WithholdingReason.OVER_CAP),
    )


def test_migration_creates_audit_table_and_is_idempotent() -> None:
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE tasks (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL)")
        )

    first = run_additive_migrations(engine)
    second = run_additive_migrations(engine)

    assert "table decision_audit_records" in first
    assert second == []
    assert "decision_audit_records" in inspect(engine).get_table_names()
    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT COUNT(*) FROM schema_migrations")).scalar_one() == 4
        )
        assert (
            connection.execute(text("SELECT COUNT(*) FROM tasks")).scalar_one() == 0
        )


def test_migration_preserves_existing_rows() -> None:
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE tasks (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL)")
        )
        connection.execute(text("INSERT INTO tasks (id, owner_id) VALUES ('task-1', 'maverick')"))

    run_additive_migrations(engine)

    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT owner_id FROM tasks WHERE id='task-1'")).scalar_one()
            == "maverick"
        )


def test_row_mapper_and_entity_mapper_agree(session: Session) -> None:
    record = _record("audit-1")
    row = decision_audit_to_row(record)
    session.add(row)
    session.commit()

    assert row_to_decision_audit(row) == record


def test_stored_row_has_no_question_principal_or_secret(session: Session) -> None:
    repository = SqlAlchemyDecisionAuditRepository(session)
    repository.append(_record("audit-1"))
    session.commit()

    columns = set(DecisionAuditRow.__table__.c.keys())
    for forbidden in (
        "question",
        "prompt",
        "principal",
        "principal_id",
        "secret",
        "raw_context",
        "context_value",
    ):
        assert forbidden not in columns

    stored = session.execute(text("SELECT * FROM decision_audit_records")).mappings().one()
    serialized = " ".join(str(value) for value in stored.values())
    for marker in ("maverick", "detachment.demo", "Bearer "):
        assert marker not in serialized
