"""Versioned, forward-only schema evolution for the persistence adapter.

This release performs the expand phase only. Existing owner-scoped data is
preserved and squadron assignment is deferred to the audited backfill (#32).
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine

from .models import SchemaMigrationRow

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

LEGACY_OWNER_INDEXES: tuple[str, ...] = (
    "ix_tasks_owner_id", "ix_tasks_owner_status", "ix_tasks_owner_due",
    "ix_recurrence_rules_owner_id", "ix_categories_owner_id", "ix_categories_owner_name",
    "ix_calendar_events_owner_id", "ix_calendar_owner_start",
    "ix_email_sources_owner_id",
)

MIGRATIONS: tuple[tuple[int, str, tuple[tuple[str, str, str], ...]], ...] = (
    (1, "Add squadron foundation tables and nullable tenant expansion columns", VERSION_1_COLUMNS),
)


def _ensure_ledger(engine: Engine) -> None:
    SchemaMigrationRow.__table__.create(engine, checkfirst=True)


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


def run_additive_migrations(engine: Engine) -> list[str]:
    """Apply each pending version in one transaction; return added columns.

    Run before Base.metadata.create_all so existing tables are expanded before
    SQLAlchemy attempts to create tenant-leading indexes.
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
            if version == 1:
                for index_name in LEGACY_OWNER_INDEXES:
                    connection.execute(text(f"DROP INDEX IF EXISTS {index_name}"))
            connection.execute(
                SchemaMigrationRow.__table__.insert().values(
                    version=version,
                    applied_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    description=description,
                )
            )
    return changed
