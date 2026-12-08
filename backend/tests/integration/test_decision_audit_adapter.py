"""Adapter tests for the durable decision-audit store (Issue #166).

These exercise the real SQLAlchemy adapter and schema through the
application-owned port: idempotent append, SQL-level tenant isolation,
record-granularity retention, and the absence of any column that could hold raw
context, prompt text, secrets, or principal identity.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from sqlalchemy import inspect, text

from app.adapters.persistence.sqlalchemy.database import SqlAlchemyDatabaseFactory
from app.application.ports.decision_audit import DecisionAuditError, DecisionAuditPort
from app.domain.decisioning.audit import DecisionAuditRecord
from app.domain.decisioning.context import WithheldField, WithholdingReason

SQUADRON_A = "squadron-alpha"
SQUADRON_B = "squadron-bravo"
SECRET_SENTINEL = "do-not-persist-this-value"


def _record(**overrides: object) -> DecisionAuditRecord:
    defaults: dict[str, object] = {
        "decision_id": "decision-1",
        "squadron_id": SQUADRON_A,
        "recorded_at": datetime(2026, 1, 1, 12, 0, 0),
        "decision_type": "intent_routing",
        "context_hash": "a" * 64,
        "context_schema_version": "context.v1",
        "classification_ceiling": "internal",
        "provider": "fake",
        "provider_version": "1.0.0",
        "contract_version": "decision.v1",
        "confidence": 0.82,
        "threshold": 0.65,
        "policy_version": "policy.v1",
        "timeout_seconds": 20.0,
        "outcome": "decided",
        "latency_ms": 12.5,
        "excluded_fields": ("briefing_text",),
        "withheld_fields": (
            WithheldField(name="briefing_text", reason=WithholdingReason.ABOVE_CEILING),
        ),
        "resource_refs": ("task:123",),
    }
    defaults.update(overrides)
    return DecisionAuditRecord(**defaults)  # type: ignore[arg-type]


@pytest.fixture()
def factory() -> SqlAlchemyDatabaseFactory:
    db = SqlAlchemyDatabaseFactory("sqlite:///:memory:")
    db.init_schema()
    return db


def test_append_round_trips_every_field(factory: SqlAlchemyDatabaseFactory) -> None:
    record = _record()
    with factory.create() as uow:
        stored = uow.decision_audit.append(record)
        uow.commit()

    assert stored == record
    with factory.create() as uow:
        assert uow.decision_audit.list(SQUADRON_A) == [record]


def test_append_is_idempotent_by_decision_id(factory: SqlAlchemyDatabaseFactory) -> None:
    with factory.create() as uow:
        uow.decision_audit.append(_record())
        uow.commit()

    with factory.create() as uow:
        retried = uow.decision_audit.append(
            _record(confidence=0.11, outcome="abstained", abstention_reason="low_confidence")
        )
        uow.commit()

    assert retried.confidence == 0.82
    assert retried.outcome == "decided"
    with factory.create() as uow:
        assert uow.decision_audit.count(SQUADRON_A) == 1


def test_same_decision_id_in_another_squadron_is_refused(
    factory: SqlAlchemyDatabaseFactory,
) -> None:
    with factory.create() as uow:
        uow.decision_audit.append(_record())
        uow.commit()

    with factory.create() as uow:
        with pytest.raises(DecisionAuditError):
            uow.decision_audit.append(_record(squadron_id=SQUADRON_B))
        uow.rollback()


def test_reads_are_scoped_to_one_squadron(factory: SqlAlchemyDatabaseFactory) -> None:
    with factory.create() as uow:
        uow.decision_audit.append(_record(decision_id="a-1"))
        uow.decision_audit.append(_record(decision_id="b-1", squadron_id=SQUADRON_B))
        uow.commit()

    with factory.create() as uow:
        only_a = uow.decision_audit.list(SQUADRON_A)
        only_b = uow.decision_audit.list(SQUADRON_B)
        counts = (
            uow.decision_audit.count(SQUADRON_A),
            uow.decision_audit.count(SQUADRON_B),
        )

    assert [record.decision_id for record in only_a] == ["a-1"]
    assert [record.decision_id for record in only_b] == ["b-1"]
    assert counts == (1, 1)


def test_list_returns_newest_first_with_bounded_paging(
    factory: SqlAlchemyDatabaseFactory,
) -> None:
    base = datetime(2026, 1, 1, 12, 0, 0)
    with factory.create() as uow:
        for index in range(3):
            uow.decision_audit.append(
                _record(
                    decision_id=f"decision-{index}",
                    recorded_at=base + timedelta(hours=index),
                )
            )
        uow.commit()

    with factory.create() as uow:
        newest_two = uow.decision_audit.list(SQUADRON_A, limit=2)
        second_page = uow.decision_audit.list(SQUADRON_A, limit=2, offset=2)

    assert [record.decision_id for record in newest_two] == ["decision-2", "decision-1"]
    assert [record.decision_id for record in second_page] == ["decision-0"]


def test_retention_deletes_whole_records_for_one_squadron_only(
    factory: SqlAlchemyDatabaseFactory,
) -> None:
    old = datetime(2025, 1, 1, 0, 0, 0)
    recent = datetime(2026, 1, 1, 0, 0, 0)
    cutoff = datetime(2025, 6, 1, 0, 0, 0)

    with factory.create() as uow:
        uow.decision_audit.append(_record(decision_id="a-old", recorded_at=old))
        uow.decision_audit.append(_record(decision_id="a-new", recorded_at=recent))
        uow.decision_audit.append(
            _record(decision_id="b-old", squadron_id=SQUADRON_B, recorded_at=old)
        )
        uow.commit()

    with factory.create() as uow:
        removed = uow.decision_audit.delete_recorded_before(SQUADRON_A, cutoff)
        uow.commit()

    assert removed == 1
    with factory.create() as uow:
        assert [r.decision_id for r in uow.decision_audit.list(SQUADRON_A)] == ["a-new"]
        assert [r.decision_id for r in uow.decision_audit.list(SQUADRON_B)] == ["b-old"]


def test_timezone_aware_cutoff_is_rejected(factory: SqlAlchemyDatabaseFactory) -> None:
    offset_aware = datetime.fromisoformat("2025-06-01T00:00:00+00:00")
    with factory.create() as uow, pytest.raises(DecisionAuditError):
        uow.decision_audit.delete_recorded_before(SQUADRON_A, offset_aware)


def test_stored_row_has_no_raw_context_or_principal_columns(
    factory: SqlAlchemyDatabaseFactory,
) -> None:
    with factory.create() as uow:
        uow.decision_audit.append(_record())
        uow.commit()

    columns = {
        column["name"]
        for column in inspect(factory.engine).get_columns("decision_audit_records")
    }
    forbidden = {
        "owner_id",
        "user_id",
        "principal",
        "prompt",
        "question",
        "context",
        "context_json",
        "payload",
        "token",
        "secret",
    }
    assert columns.isdisjoint(forbidden)

    with factory.engine.connect() as connection:
        blob = str(connection.execute(text("SELECT * FROM decision_audit_records")).all())

    assert SECRET_SENTINEL not in blob
    assert "briefing_text" in blob


def test_schema_initialisation_is_idempotent_for_existing_records(
    factory: SqlAlchemyDatabaseFactory,
) -> None:
    with factory.create() as uow:
        uow.decision_audit.append(_record())
        uow.commit()

    factory.init_schema()

    with factory.create() as uow:
        assert uow.decision_audit.count(SQUADRON_A) == 1


def test_adapter_matches_the_application_port(factory: SqlAlchemyDatabaseFactory) -> None:
    with factory.create() as uow:
        assert isinstance(uow.decision_audit, DecisionAuditPort)
