"""Versioned, forward-only schema evolution for the persistence adapter.

This release performs the expand phase only. Existing owner-scoped data is
preserved and squadron assignment is deferred to the audited backfill (#32).

The runner applies each pending version in its own transaction.  A version may
add columns, create tables, declare indexes, and run read-only preconditions;
preconditions run first so a deployment fails closed before any DDL when the
existing data cannot satisfy the version.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import cast

from sqlalchemy import Index, Table, inspect, text
from sqlalchemy.engine import Connection, Engine

from .models import DUTY_ASSIGNMENT_OPEN_HOLDER_INDEX, DecisionAuditRow, SchemaMigrationRow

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


class MigrationSchemaMismatchError(RuntimeError):
    """An adopted pre-existing table does not match the expected schema.

    Raised before the version is ledgered so a deployment fails closed rather
    than recording a schema step it did not actually complete.
    """


class MigrationDataConflictError(RuntimeError):
    """Existing rows cannot satisfy the invariant a migration is about to enforce.

    Raised by a precondition before any DDL in that version, so a deployment
    fails closed with an actionable message instead of failing midway through
    or leaving the schema half-migrated.  The check is read-only; it never
    rewrites data.
    """


def _ensure_single_open_holder(connection: Connection) -> None:
    """Fail closed if any duty position already has more than one open holder.

    Read-only guard for the partial unique index added in version 4.  It names
    the offending positions so an operator can end the extra holders and retry;
    it never modifies a row.
    """
    if not inspect(connection).has_table("duty_position_assignments"):
        return
    duplicates = connection.execute(
        text(
            "SELECT duty_position_id, COUNT(*) FROM duty_position_assignments "
            "WHERE ended_at IS NULL GROUP BY duty_position_id HAVING COUNT(*) > 1"
        )
    ).all()
    if duplicates:
        offenders = ", ".join(f"{row[0]!r} ({row[1]} open holders)" for row in duplicates)
        raise MigrationDataConflictError(
            "cannot enforce a single open holder per duty position: "
            f"positions with more than one open assignment: {offenders}. "
            "End the extra holders before retrying this migration."
        )


@dataclass(frozen=True)
class Migration:
    """One ordered, forward-only schema step.

    ``columns`` expands an existing table; ``tables`` creates a new one.  Both
    are idempotent on their own (presence check / ``checkfirst``) and the
    version ledger records completion so a step never runs twice.  ``indexes``
    declares indexes to create only when their table already exists, and
    ``preconditions`` are read-only guards that run before any DDL in this
    version so a deployment fails closed with an actionable message.
    """

    version: int
    description: str
    columns: tuple[tuple[str, str, str], ...] = field(default_factory=tuple)
    tables: tuple[Table, ...] = field(default_factory=tuple)
    indexes: tuple[Index, ...] = field(default_factory=tuple)
    preconditions: tuple[Callable[[Connection], None], ...] = field(default_factory=tuple)


MIGRATIONS: tuple[Migration, ...] = (
    Migration(
        1,
        "Add squadron foundation tables and nullable tenant expansion columns",
        VERSION_1_COLUMNS,
    ),
    Migration(
        2,
        "Add task scope, assignee, participation, team, and effort columns",
        VERSION_2_COLUMNS,
    ),
    Migration(
        3,
        "Create the append-only decision audit record table",
        tables=(cast(Table, DecisionAuditRow.__table__),),
    ),
    Migration(
        4,
        "Enforce a single open holder per duty position",
        indexes=(DUTY_ASSIGNMENT_OPEN_HOLDER_INDEX,),
        preconditions=(_ensure_single_open_holder,),
    ),
)


def _ensure_ledger(engine: Engine) -> None:
    cast(Table, SchemaMigrationRow.__table__).create(engine, checkfirst=True)


def _verify_adopted_table(connection: Connection, table: Table) -> None:
    """Require an adopted table to carry every column at a usable width.

    ``Table.create(checkfirst=True)`` silently accepts an existing table, so an
    older or partial schema would otherwise be ledgered as migrated while
    missing columns or truncating values. Read-only check; raises instead of
    altering data.
    """
    actual = {column["name"]: column for column in inspect(connection).get_columns(table.name)}
    problems: list[str] = []
    for column in table.columns:
        found = actual.get(column.name)
        if found is None:
            problems.append(f"missing column {column.name}")
            continue
        expected_length = getattr(column.type, "length", None)
        actual_length = getattr(found["type"], "length", None)
        if (
            expected_length is not None
            and actual_length is not None
            and actual_length < expected_length
        ):
            problems.append(
                f"column {column.name} accepts {actual_length} characters but needs {expected_length}"
            )
    if problems:
        raise MigrationSchemaMismatchError(
            f"cannot adopt existing table {table.name!r}: "
            + "; ".join(problems)
            + ". Reconcile the table (or add a forward migration) before this version can be recorded."
        )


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
    """Apply each pending version in one transaction; return applied steps.

    Run before Base.metadata.create_all so existing tables are expanded before
    SQLAlchemy attempts to create tenant-leading indexes.  A step that creates a
    table also runs before ``create_all``; ``create_all`` then finds it present.
    Declared indexes are created only when their table already exists, so a
    fresh database gets them from the model and an existing one from its
    forward version.
    """
    _ensure_ledger(engine)
    changed: list[str] = []
    for migration in MIGRATIONS:
        with engine.begin() as connection:
            already_applied = connection.execute(
                text("SELECT 1 FROM schema_migrations WHERE version = :version"),
                {"version": migration.version},
            ).first()
            if already_applied:
                continue
            for precondition in migration.preconditions:
                precondition(connection)
            changed.extend(_apply_columns(connection, migration.columns))
            for table in migration.tables:
                existed = inspect(connection).has_table(table.name)
                if existed:
                    _verify_adopted_table(connection, table)
                table.create(connection, checkfirst=True)
                if not existed:
                    changed.append(f"table {table.name}")
                # `checkfirst` skips the whole create when the table exists, so an
                # adopted table would otherwise keep missing its indexes forever.
                for index in sorted(table.indexes, key=lambda item: item.name or ""):
                    index.create(connection, checkfirst=True)
            for index in migration.indexes:
                index_table = index.table
                if index_table is None:
                    continue
                table_name = index_table.name
                if not inspect(connection).has_table(table_name):
                    continue
                present = {item["name"] for item in inspect(connection).get_indexes(table_name)}
                if index.name in present:
                    continue
                index.create(connection, checkfirst=True)
                changed.append(f"index {index.name}")
            connection.execute(
                cast(Table, SchemaMigrationRow.__table__).insert().values(
                    version=migration.version,
                    applied_at=datetime.now(UTC).replace(tzinfo=None),
                    description=migration.description,
                )
            )
    return changed
