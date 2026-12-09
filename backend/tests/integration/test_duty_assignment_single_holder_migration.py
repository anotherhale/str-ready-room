"""Fixture tests for the single-open-holder duty migration (version 4).

AGENTS.md requires every schema step to ship with a fixture test that asserts
row-for-row survival plus idempotency.  These tests run the real migration
runner against SQLite (or PostgreSQL through ``READY_ROOM_TEST_DATABASE_URL``).
"""
from __future__ import annotations

import pytest
from sqlalchemy import create_engine, inspect, text

from app.adapters.persistence.sqlalchemy.migrations import (
    MigrationDataConflictError,
    run_additive_migrations,
)

INDEX_NAME = "ux_duty_assignment_open_holder"

_CREATE_ASSIGNMENTS = (
    "CREATE TABLE duty_position_assignments ("
    "squadron_id VARCHAR(36) NOT NULL, "
    "id VARCHAR(36) PRIMARY KEY, "
    "duty_position_id VARCHAR(36) NOT NULL, "
    "user_id VARCHAR(64) NOT NULL, "
    "started_at TIMESTAMP NOT NULL, "
    "ended_at TIMESTAMP)"
)


def _ledger_versions(engine) -> list[int]:
    with engine.begin() as connection:
        rows = connection.execute(
            text("SELECT version FROM schema_migrations ORDER BY version")
        ).all()
    return [row[0] for row in rows]


def _create_assignments_table(engine) -> None:
    with engine.begin() as connection:
        connection.execute(text(_CREATE_ASSIGNMENTS))


def _insert_assignments(engine, values: str) -> None:
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO duty_position_assignments "
                "(squadron_id, id, duty_position_id, user_id, started_at, ended_at) "
                f"VALUES {values}"
            )
        )


def test_version_four_creates_the_open_holder_index_and_is_idempotent(database_url) -> None:
    engine = create_engine(database_url)
    _create_assignments_table(engine)
    _insert_assignments(
        engine,
        "('sq-1', 'assignment-1', 'position-1', 'user-1', '2026-01-01 00:00:00', NULL),"
        "('sq-1', 'assignment-2', 'position-1', 'user-2', '2025-01-01 00:00:00', '2025-06-01 00:00:00')",
    )

    changed = run_additive_migrations(engine)

    assert f"index {INDEX_NAME}" in changed
    assert _ledger_versions(engine) == [1, 2, 3, 4]
    names = {item["name"] for item in inspect(engine).get_indexes("duty_position_assignments")}
    assert INDEX_NAME in names

    with engine.begin() as connection:
        rows = connection.execute(
            text(
                "SELECT id, user_id, ended_at FROM duty_position_assignments ORDER BY id"
            )
        ).all()
    assert [(row[0], row[1]) for row in rows] == [
        ("assignment-1", "user-1"),
        ("assignment-2", "user-2"),
    ]
    assert rows[0][2] is None
    assert rows[1][2] is not None

    second = run_additive_migrations(engine)
    assert second == []
    assert _ledger_versions(engine) == [1, 2, 3, 4]


def test_version_four_fails_closed_when_existing_data_violates_the_invariant(database_url) -> None:
    engine = create_engine(database_url)
    _create_assignments_table(engine)
    run_additive_migrations(engine)
    assert _ledger_versions(engine) == [1, 2, 3, 4]

    # Rewind to a pre-version-4 database that already has two open holders.
    with engine.begin() as connection:
        connection.execute(text(f"DROP INDEX {INDEX_NAME}"))
        connection.execute(text("DELETE FROM schema_migrations WHERE version = 4"))
    _insert_assignments(
        engine,
        "('sq-1', 'assignment-1', 'position-1', 'user-1', '2026-01-01 00:00:00', NULL),"
        "('sq-1', 'assignment-2', 'position-1', 'user-2', '2026-02-01 00:00:00', NULL)",
    )

    with pytest.raises(MigrationDataConflictError, match="position-1"):
        run_additive_migrations(engine)

    # The failed version is not ledgered and no row is rewritten.
    assert _ledger_versions(engine) == [1, 2, 3]
    with engine.begin() as connection:
        rows = connection.execute(
            text(
                "SELECT id, user_id, ended_at FROM duty_position_assignments ORDER BY id"
            )
        ).all()
    assert [(row[0], row[1]) for row in rows] == [
        ("assignment-1", "user-1"),
        ("assignment-2", "user-2"),
    ]
    assert all(row[2] is None for row in rows)


def test_the_open_holder_index_is_partial_on_sqlite(database_url) -> None:
    engine = create_engine(database_url)
    if engine.dialect.name != "sqlite":
        pytest.skip("partial-index DDL is dialect specific")
    _create_assignments_table(engine)
    run_additive_migrations(engine)

    with engine.begin() as connection:
        sql = connection.execute(
            text("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = :name"),
            {"name": INDEX_NAME},
        ).scalar_one()

    assert sql is not None
    assert "WHERE ended_at IS NULL" in sql
