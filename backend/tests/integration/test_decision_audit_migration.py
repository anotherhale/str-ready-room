"""Fixture tests for the forward-only decision-audit migration (version 3).

AGENTS.md requires every schema step to ship with a fixture test that asserts
row-for-row survival plus idempotency.  These tests run the real migration
runner against SQLite (or PostgreSQL through ``READY_ROOM_TEST_DATABASE_URL``).
"""
from __future__ import annotations

from datetime import datetime
from typing import cast

import pytest
from sqlalchemy import Table, create_engine, inspect, text
from sqlalchemy.schema import CreateTable

from app.adapters.persistence.sqlalchemy.migrations import (
    MigrationSchemaMismatchError,
    run_additive_migrations,
)
from app.adapters.persistence.sqlalchemy.models import DecisionAuditRow

AUDIT_TABLE = cast(Table, DecisionAuditRow.__table__)


def _ledger_versions(engine) -> list[int]:
    with engine.begin() as connection:
        rows = connection.execute(
            text("SELECT version FROM schema_migrations ORDER BY version")
        ).all()
    return [row[0] for row in rows]


def _audit_row(audit_id: str, squadron_id: str) -> dict[str, object]:
    return {
        "audit_id": audit_id,
        "squadron_id": squadron_id,
        "recorded_at": datetime(2026, 3, 10, 13, 0, 0),
        "decision_type": "intent_routing",
        "context_hash": "a" * 64,
        "context_schema_version": "1",
        "classification_ceiling": "INTERNAL",
        "provider": "fake",
        "provider_version": "1",
        "contract_version": "1",
        "confidence": 0.5,
        "threshold": 0.5,
        "policy_version": "1",
        "timeout_seconds": 20.0,
        "outcome": "DECIDED",
        "abstention_reason": None,
        "latency_ms": 1.0,
        "correlation_id": "corr-1",
        "excluded_fields": None,
        "over_cap_fields": None,
        "withheld_fields": None,
        "resource_refs": None,
    }


def test_version_three_creates_the_audit_table_and_is_idempotent(database_url) -> None:
    engine = create_engine(database_url)

    first = run_additive_migrations(engine)
    assert "table decision_audit_records" in first
    assert _ledger_versions(engine) == [1, 2, 3, 4]
    assert "decision_audit_records" in inspect(engine).get_table_names()

    second = run_additive_migrations(engine)
    assert second == []
    assert _ledger_versions(engine) == [1, 2, 3, 4]


def test_existing_rows_survive_the_migration(database_url) -> None:
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE tasks (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL)")
        )
        connection.execute(
            text("INSERT INTO tasks (id, owner_id) VALUES ('task-1', 'operator-1')")
        )

    run_additive_migrations(engine)

    with engine.begin() as connection:
        rows = connection.execute(text("SELECT id, owner_id FROM tasks")).all()
    assert rows == [("task-1", "operator-1")]


def test_preexisting_audit_table_is_adopted_without_losing_rows(database_url) -> None:
    engine = create_engine(database_url)
    AUDIT_TABLE.create(engine, checkfirst=True)
    with engine.begin() as connection:
        connection.execute(AUDIT_TABLE.insert().values(**_audit_row("audit-1", "sq-1")))

    changed = run_additive_migrations(engine)

    assert _ledger_versions(engine) == [1, 2, 3, 4]
    # The step was ledgered, but it did not create a table that already existed.
    assert "table decision_audit_records" not in changed
    with engine.begin() as connection:
        rows = connection.execute(
            text("SELECT audit_id, squadron_id FROM decision_audit_records")
        ).all()
    assert rows == [("audit-1", "sq-1")]


def test_adopting_a_preexisting_table_restores_its_missing_indexes(database_url) -> None:
    engine = create_engine(database_url)
    AUDIT_TABLE.create(engine, checkfirst=True)
    with engine.begin() as connection:
        for index in AUDIT_TABLE.indexes:
            connection.execute(text(f"DROP INDEX {index.name}"))
    assert inspect(engine).get_indexes("decision_audit_records") == []

    changed = run_additive_migrations(engine)

    assert "table decision_audit_records" not in changed
    names = {item["name"] for item in inspect(engine).get_indexes("decision_audit_records")}
    assert {
        "ix_decision_audit_squadron_recorded",
        "ix_decision_audit_squadron_type",
    } <= names


def test_migration_ledger_records_each_step_once(database_url) -> None:
    engine = create_engine(database_url)
    run_additive_migrations(engine)
    run_additive_migrations(engine)

    with engine.begin() as connection:
        rows = connection.execute(
            text("SELECT version, description FROM schema_migrations ORDER BY version")
        ).all()
    assert [row[0] for row in rows] == [1, 2, 3, 4]
    assert rows[2][1] == "Create the append-only decision audit record table"


def test_adoption_of_a_partial_table_fails_closed(database_url) -> None:
    engine = create_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE decision_audit_records ("
                "audit_id VARCHAR(64) PRIMARY KEY, squadron_id VARCHAR(36) NOT NULL)"
            )
        )

    with pytest.raises(MigrationSchemaMismatchError, match="missing column policy_version"):
        run_additive_migrations(engine)

    # The incompatible step must not be ledgered, so a fixed table can still migrate.
    assert 3 not in _ledger_versions(engine)


def test_adoption_of_a_narrow_table_fails_closed(database_url) -> None:
    engine = create_engine(database_url)
    ddl = str(CreateTable(AUDIT_TABLE).compile(engine))
    ddl = ddl.replace("policy_version VARCHAR(120)", "policy_version VARCHAR(32)")
    assert "policy_version VARCHAR(32)" in ddl
    with engine.begin() as connection:
        connection.execute(text(ddl))

    with pytest.raises(MigrationSchemaMismatchError, match="policy_version"):
        run_additive_migrations(engine)

    assert 3 not in _ledger_versions(engine)
