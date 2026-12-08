"""Forward-only migration entry for the decision audit store (Issue #166).

The decision audit table is created by ``Base.metadata.create_all`` on a fresh
database, but an existing deployment needs a recorded, ordered migration step.
These tests prove that step is additive and idempotent: it never drops, rewrites,
or loses a row that is already present.
"""
from __future__ import annotations

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import Engine

from app.adapters.persistence.sqlalchemy.migrations import MIGRATIONS, run_additive_migrations

AUDIT_TABLE = "decision_audit_records"
AUDIT_INDEX = "ix_decision_audit_squadron_recorded"


def _legacy_tasks_database() -> Engine:
    """A pre-audit schema with owner-scoped data that must survive."""
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(
            text("CREATE TABLE tasks (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL)")
        )
        connection.execute(text("INSERT INTO tasks (id, owner_id) VALUES ('task-1', 'operator-1')"))
    return engine


def _audit_columns(engine: Engine) -> set[str]:
    return {column["name"] for column in inspect(engine).get_columns(AUDIT_TABLE)}


def test_migration_creates_the_audit_table_and_keeps_existing_rows() -> None:
    engine = _legacy_tasks_database()

    applied = run_additive_migrations(engine)

    assert f"create {AUDIT_TABLE}" in applied
    assert AUDIT_TABLE in inspect(engine).get_table_names()
    assert {
        "decision_id",
        "squadron_id",
        "recorded_at",
        "outcome",
        "context_hash",
        "withheld_fields",
    } <= _audit_columns(engine)
    assert AUDIT_INDEX in {index["name"] for index in inspect(engine).get_indexes(AUDIT_TABLE)}
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT owner_id FROM tasks WHERE id = 'task-1'")
        ).scalar_one() == "operator-1"


def test_migration_is_idempotent_across_repeated_runs() -> None:
    engine = _legacy_tasks_database()

    first = run_additive_migrations(engine)
    second = run_additive_migrations(engine)

    assert f"create {AUDIT_TABLE}" in first
    assert second == []
    with engine.connect() as connection:
        versions = connection.execute(
            text("SELECT version FROM schema_migrations ORDER BY version")
        ).scalars().all()
        assert versions == [version for version, _, _ in MIGRATIONS]


def test_existing_audit_table_is_marked_migrated_without_rewriting_rows() -> None:
    engine = _legacy_tasks_database()
    with engine.begin() as connection:
        connection.execute(
            text(
                "CREATE TABLE decision_audit_records ("
                "decision_id VARCHAR(64) PRIMARY KEY, squadron_id VARCHAR(64) NOT NULL)"
            )
        )
        connection.execute(
            text(
                "INSERT INTO decision_audit_records (decision_id, squadron_id) "
                "VALUES ('decision-existing', 'squadron-alpha')"
            )
        )

    applied = run_additive_migrations(engine)

    assert f"create {AUDIT_TABLE}" not in applied
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT squadron_id FROM decision_audit_records WHERE decision_id = 'decision-existing'")
        ).scalar_one() == "squadron-alpha"
        assert connection.execute(
            text("SELECT COUNT(*) FROM schema_migrations WHERE version = 3")
        ).scalar_one() == 1
