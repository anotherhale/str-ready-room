"""Versioned, forward-only schema evolution for the persistence adapter.

Migrations add structure only in this phase. Existing owner-scoped records are
left untouched; assigning their squadron tenant is a separate, audited
backfill ticket (#32). The runner is ordered, recorded, and idempotent.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

from .models import SchemaMigrationRow


# (table, column, portable DDL). Nullable tenant columns are intentional during
# the expand phase; #32 backfills them and installs the startup completeness
# guard before a later contract migration makes them NOT NULL.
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
    "ix_calendar_events_owner_id", "ix_calendar_owner_uid", "ix_calendar_owner_start",
    "ix_email_sources_owner_id", "ix_email_source_owner_message",
)

MIGRATIONS: tuple[tuple[int, str, tuple[tuple[str, str, str], ...]], ...] = (
    (1, "Add squadron foundation tables and nullable tenant expansion columns", VERSION_1_COLUMNS),
)


def _ensure_ledger(engine: Engine) -> None:
    SchemaMigrationRow.__table__.create(engine, checkfirst=True)


def _applied_versions(engine: Engine) -> set[int]:
    with engine.connect() as connection:
        return set(connection.execute(text("SELECT version FROM schema_migrations")).scalars())


def _apply_columns(engine: Engine, columns: tuple[tuple[str, str, str], ...]) -> list[str]:
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    applied: list[str] = []
    for table, column, ddl in columns:
        if table not in existing_tables:
            # New installations receive the complete model from create_all;
            # a legacy/partial fixture may not yet have this optional table.
            continue
        present = {item["name"] for item in inspect(engine).get_columns(table)}
        if column in present:
            continue
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
        applied.append(f"{table}.{column}")
    return applied


def run_additive_migrations(engine: Engine) -> list[str]:
    """Apply each pending version once and return the columns actually added.

    The caller runs this before ORM create_all so legacy tables receive new
    columns before metadata attempts to create indexes that reference them.
    The ledger is created defensively for direct fixture execution.
    """
    _ensure_ledger(engine)
    changed: list[str] = []
    applied_versions = _applied_versions(engine)
    for version, description, columns in MIGRATIONS:
        if version in applied_versions:
            continue
        changed.extend(_apply_columns(engine, columns))
        if version == 1:
            # Retire owner-leading lookup indexes. Metadata creates the
            # squadron-leading replacements immediately after this migration.
            with engine.begin() as connection:
                for index_name in LEGACY_OWNER_INDEXES:
                    connection.execute(text(f"DROP INDEX IF EXISTS {index_name}"))
        with engine.begin() as connection:
            connection.execute(
                SchemaMigrationRow.__table__.insert().values(
                    version=version,
                    applied_at=datetime.now(timezone.utc).replace(tzinfo=None),
                    description=description,
                )
            )
    return changed
