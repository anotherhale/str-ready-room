"""Versioned, forward-only schema evolution for the persistence adapter.

This release performs the expand phase only. Existing owner-scoped data is
preserved and squadron assignment is deferred to the audited backfill (#32).
"""
from __future__ import annotations

from datetime import UTC, datetime
from typing import cast

from sqlalchemy import Table, inspect, text
from sqlalchemy.engine import Connection, Engine

from .models import DecisionAuditRecordRow, SchemaMigrationRow

VERSION_1_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("calendar_events", "task_id", "VARCHAR(36)"),
    ("operator_settings", "calendar_seed_version", "INTEGER NOT NULL DEFAULT 0"),
    ("operator_settings", "email_seed_version", "INTEGER NOT NULL DEFAULT 0"),
    ("operator_settings", "demo_arrival_seq", "INTEGER NOT NULL DEFAULT 0"),
    ("tasks", "squadron_id", "VARCHAR(36)"),
    ("recurrence_rules", "squadron_id", "VARCHAR(36)"),
    ("operator_settings", "squadron_id", "VARCHAR(36)"),
    ("categories", "squadron_id", "VARCHAR(36)"),
    ("calendar_events", "squadron_id", "VARCHAR(36)"),
    ("email_sources", "squadron_id", "VARCHAR(36)"),
)


VERSION_2_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("tasks", "scope", "VARCHAR(16) NOT NULL DEFAULT 'personal'"),
    ("tasks", "assignee_kind", "VARCHAR(16)"),
    ("tasks", "assignee_id", "VARCHAR(64)"),
    ("tasks", "collaborator_ids", "TEXT"),
    ("tasks", "watcher_ids", "TEXT"),
    ("tasks", "team_id", "VARCHAR(36)"),
    ("tasks", "work_type", "VARCHAR(24) NOT NULL DEFAULT 'mission_support'"),
    ("tasks", "effort_hours", "FLOAT"),
)


MIGRATIONS: tuple[tuple[int, str, tuple[tuple[str, str, str], ...]], ...] = (
    (1, "Add squadron foundation tables and nullable tenant expansion columns", VERSION_1_COLUMNS),
    (2, "Add task scope, assignee, participation, team, and effort columns", VERSION_2_COLUMNS),
    (3, "Create append-only decision audit records table", ()),
)


# New tables introduced by a migration, keyed by version.  Creation is
# checkfirst-based so an existing deployment that already has the table (for
# example via ``Base.metadata.create_all``) is marked migrated without rewriting
# or dropping a single row.
TABLE_MIGRATIONS: dict[int, tuple[Table, ...]] = {
    3: (cast(Table, DecisionAuditRecordRow.__table__),),
}


def _ensure_ledger(engine: Engine) -> None:
    cast(Table, SchemaMigrationRow.__table__).create(engine, checkfirst=True)


def _apply_columns(connection: Connection, columns: tuple[tuple[str, str, str], ...]) -> list[str]:
    inspector = inspect(connection)
    existing_tables = set(inspector.get_table_names())
    applied: list[str] = []
    for table, column, ddl in columns:
        if table not in existing_tables:
            continue
        present = {item["name"] for item in inspect(connection).get_columns(table)}
        if column in present:
            continue
        connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
        applied.append(f"{table}.{column}")
    return applied


def _apply_tables(connection: Connection, tables: tuple[Table, ...]) -> list[str]:
    existing_tables = set(inspect(connection).get_table_names())
    applied: list[str] = []
    for table in tables:
        if table.name in existing_tables:
            continue
        table.create(connection, checkfirst=True)
        applied.append(f"create {table.name}")
    return applied


def run_additive_migrations(engine: Engine) -> list[str]:
    """Apply each pending version in one transaction; return applied changes.

    Run before Base.metadata.create_all so existing tables are expanded before
    SQLAlchemy attempts to create tenant-leading indexes, and so a new table is
    recorded in the ledger even on a deployment whose schema predates it.
    """
    _ensure_ledger(engine)
    changed: list[str] = []
    for version, description, columns in MIGRATIONS:
        with engine.begin() as connection:
            already_applied = connection.execute(
                text("SELECT 1 FROM schema_migrations WHERE version = :version"),
                {"version": version},
            ).first()
            if already_applied:
                continue
            changed.extend(_apply_columns(connection, columns))
            changed.extend(_apply_tables(connection, TABLE_MIGRATIONS.get(version, ())))
            connection.execute(
                cast(Table, SchemaMigrationRow.__table__).insert().values(
                    version=version,
                    applied_at=datetime.now(UTC).replace(tzinfo=None),
                    description=description,
                )
            )
    return changed
