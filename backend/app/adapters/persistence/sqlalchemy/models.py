"""SQLAlchemy ORM models.

This module and its siblings are the only place SQLAlchemy is imported.  Column
types are portable (``String``/``Text``/``Date``/``DateTime``/``Boolean``/
``Integer``) so the same schema runs on SQLite and PostgreSQL.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TaskRow(Base):
    __tablename__ = "tasks"

    squadron_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="open")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="normal")
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    recurrence_rule_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("recurrence_rules.id"), nullable=True
    )
    series_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    occurrence_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    scope: Mapped[str] = mapped_column(String(16), nullable=False, default="personal")
    assignee_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    assignee_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    collaborator_ids: Mapped[str | None] = mapped_column(Text, nullable=True)
    watcher_ids: Mapped[str | None] = mapped_column(Text, nullable=True)
    team_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)
    work_type: Mapped[str] = mapped_column(String(24), nullable=False, default="mission_support")
    effort_hours: Mapped[float | None] = mapped_column(Float, nullable=True)

    __table_args__ = (
        Index("ix_tasks_squadron_owner_status", "squadron_id", "owner_id", "status"),
        Index("ix_tasks_squadron_status", "squadron_id", "status"),
        Index("ix_tasks_squadron_due", "squadron_id", "due_date"),
    )


class RecurrenceRuleRow(Base):
    __tablename__ = "recurrence_rules"

    squadron_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    frequency: Mapped[str] = mapped_column(String(16), nullable=False)
    interval: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    day_of_week: Mapped[int | None] = mapped_column(Integer, nullable=True)
    anchor_date: Mapped[date] = mapped_column(Date, nullable=False)
    next_occurrence: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_type: Mapped[str] = mapped_column(String(16), nullable=False, default="never")
    end_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    occurrences_generated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (Index("ix_recurrence_squadron_owner", "squadron_id", "owner_id"),)


class SettingsRow(Base):
    __tablename__ = "operator_settings"

    squadron_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)

    owner_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    warning_window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False)
    seed_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    calendar_seed_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    email_seed_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    demo_arrival_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class CategoryRow(Base):
    __tablename__ = "categories"

    squadron_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    __table_args__ = (Index("ix_categories_squadron_owner_name", "squadron_id", "owner_id", "name"),)


class CalendarEventRow(Base):
    """Cache of provider calendar events.

    ``task_id`` links a cached event to the responsibility it was captured into.
    It was added after the first schema (see DECISIONS D-030/D-031), so the
    additive migration in ``migrations.py`` also creates it on existing volumes.
    """

    __tablename__ = "calendar_events"

    squadron_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    uid: Mapped[str] = mapped_column(String(255), nullable=False)
    calendar_id: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    location: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    href: Mapped[str | None] = mapped_column(Text, nullable=True)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_calendar_squadron_owner_uid", "squadron_id", "owner_id", "uid", "calendar_id", unique=True),
        Index("ix_calendar_squadron_owner_start", "squadron_id", "owner_id", "start"),
    )


class EmailSourceRow(Base):
    """Provenance record for a message captured into a task.

    ``message_id`` is unique per owner so recapture updates one row rather than
    inserting a second (see DECISIONS D-026).
    """

    __tablename__ = "email_sources"

    squadron_id: Mapped[str | None] = mapped_column(String(36), nullable=True, index=True)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    message_id: Mapped[str] = mapped_column(String(998), nullable=False)
    task_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    sender: Mapped[str | None] = mapped_column(Text, nullable=True)
    subject: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_email_source_squadron_owner_message", "squadron_id", "owner_id", "message_id", unique=True),
    )


class SquadronRow(Base):
    __tablename__ = "squadrons"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class MembershipRow(Base):
    __tablename__ = "squadron_memberships"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    squadron_id: Mapped[str] = mapped_column(ForeignKey("squadrons.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    invited_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    invited_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    removed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_membership_squadron_user", "squadron_id", "user_id", unique=True),
        Index("ix_membership_squadron_status", "squadron_id", "status"),
    )


class TeamRow(Base):
    __tablename__ = "teams"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    squadron_id: Mapped[str] = mapped_column(ForeignKey("squadrons.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (Index("ix_teams_squadron_name", "squadron_id", "name", unique=True),)


class TeamMembershipRow(Base):
    __tablename__ = "team_memberships"

    squadron_id: Mapped[str] = mapped_column(ForeignKey("squadrons.id"), nullable=False, index=True)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    team_id: Mapped[str] = mapped_column(ForeignKey("teams.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (Index("ix_team_membership_team_user_start", "team_id", "user_id", "started_at"),)


class DutyPositionRow(Base):
    __tablename__ = "duty_positions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    squadron_id: Mapped[str] = mapped_column(ForeignKey("squadrons.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    team_id: Mapped[str | None] = mapped_column(ForeignKey("teams.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)

    __table_args__ = (Index("ix_duty_positions_squadron_name", "squadron_id", "name", unique=True),)


#: The database-level single-open-holder guarantee.  A partial unique index is
#: the concurrency backstop a repository pre-check cannot provide; the pre-check
#: covers interval overlap and dialects without partial-index support.
DUTY_ASSIGNMENT_OPEN_HOLDER_INDEX = Index(
    "ux_duty_assignment_open_holder",
    "duty_position_id",
    unique=True,
    sqlite_where=text("ended_at IS NULL"),
    postgresql_where=text("ended_at IS NULL"),
)


class DutyPositionAssignmentRow(Base):
    __tablename__ = "duty_position_assignments"

    squadron_id: Mapped[str] = mapped_column(ForeignKey("squadrons.id"), nullable=False, index=True)
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    duty_position_id: Mapped[str] = mapped_column(ForeignKey("duty_positions.id"), nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_duty_assignment_position_start", "duty_position_id", "started_at"),
        DUTY_ASSIGNMENT_OPEN_HOLDER_INDEX,
    )


class DecisionAuditRow(Base):
    """Append-only decision provenance.  No update path; the only delete is whole-record retention."""

    __tablename__ = "decision_audit_records"

    audit_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    #: Tenant key only. No foreign key: append-only evidence must survive a
    #: demo reset that clears and reseeds the squadron roster.
    squadron_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    decision_type: Mapped[str] = mapped_column(String(64), nullable=False)
    context_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    context_schema_version: Mapped[str] = mapped_column(String(120), nullable=False)
    classification_ceiling: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_version: Mapped[str] = mapped_column(String(64), nullable=False)
    contract_version: Mapped[str] = mapped_column(String(120), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    policy_version: Mapped[str] = mapped_column(String(120), nullable=False)
    timeout_seconds: Mapped[float] = mapped_column(Float, nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    abstention_reason: Mapped[str | None] = mapped_column(String(40), nullable=True)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False)
    correlation_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    excluded_fields: Mapped[str | None] = mapped_column(Text, nullable=True)
    over_cap_fields: Mapped[str | None] = mapped_column(Text, nullable=True)
    withheld_fields: Mapped[str | None] = mapped_column(Text, nullable=True)
    resource_refs: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        Index("ix_decision_audit_squadron_recorded", "squadron_id", "recorded_at"),
        Index("ix_decision_audit_squadron_type", "squadron_id", "decision_type"),
    )


class SchemaMigrationRow(Base):
    __tablename__ = "schema_migrations"

    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    applied_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
