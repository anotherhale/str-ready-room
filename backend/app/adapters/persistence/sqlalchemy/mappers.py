"""Mappers between domain entities and ORM rows.

Mapping lives here so the domain never sees a row and the repositories stay
thin.  Enum columns are stored as their string values and rebuilt on load.
"""
from __future__ import annotations

import json

from ....application.dto.decision_audit import DecisionAuditRecord
from ....application.dto.decisioning import DecisionProvenance
from ....calendar.entities import CalendarEventRecord
from ....domain.decisioning.context import WithheldField, WithholdingReason
from ....domain.settings.entities import Category, OperatorSettings
from ....domain.squadron.entities import Membership, Squadron
from ....domain.squadron.enums import MembershipStatus, SquadronRole
from ....domain.squadron.teams import (
    DutyPosition,
    DutyPositionAssignment,
    Team,
    TeamMembership,
)
from ....domain.tasks.entities import RecurrenceRule, Task
from ....domain.tasks.enums import AssigneeKind, EndType, Frequency, Priority, TaskScope, TaskStatus
from ....domain.tasks.value_objects import Assignee
from ....mailbox.entities import EmailSource
from .models import (
    CalendarEventRow,
    CategoryRow,
    DecisionAuditRow,
    DutyPositionAssignmentRow,
    DutyPositionRow,
    EmailSourceRow,
    MembershipRow,
    RecurrenceRuleRow,
    SettingsRow,
    SquadronRow,
    TaskRow,
    TeamMembershipRow,
    TeamRow,
)


# -- Task -----------------------------------------------------------------
def task_to_row(task: Task) -> TaskRow:
    return TaskRow(
        id=task.id,
        owner_id=task.owner_id,
        squadron_id=task.squadron_id,
        title=task.title,
        description=task.description,
        category=task.category,
        status=task.status.value,
        priority=task.priority.value,
        due_date=task.due_date,
        created_at=task.created_at,
        updated_at=task.updated_at,
        completed_at=task.completed_at,
        recurrence_rule_id=task.recurrence_rule_id,
        series_id=task.series_id,
        occurrence_number=task.occurrence_number,
        scope=task.scope.value,
        assignee_kind=task.assignee.kind.value if task.assignee else None,
        assignee_id=task.assignee.id if task.assignee else None,
        collaborator_ids=json.dumps(task.collaborator_ids),
        watcher_ids=json.dumps(task.watcher_ids),
        team_id=task.team_id,
        work_type=task.work_type,
        effort_hours=task.effort_hours,
    )


def apply_task_to_row(task: Task, row: TaskRow) -> None:
    # Copy every mapped field.  A hand-written subset silently drops newly
    # added columns on update (AGENTS.md: demo_arrival_seq regression).
    mapped = task_to_row(task)
    for column in TaskRow.__table__.columns:
        setattr(row, column.name, getattr(mapped, column.name))


def _ids_from_json(value: str | None) -> list[str]:
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    return [str(item) for item in parsed] if isinstance(parsed, list) else []


def row_to_task(row: TaskRow) -> Task:
    assignee = None
    if row.assignee_kind and row.assignee_id:
        assignee = Assignee(AssigneeKind(row.assignee_kind), row.assignee_id)
    return Task(
        id=row.id,
        owner_id=row.owner_id,
        squadron_id=row.squadron_id,
        title=row.title,
        description=row.description,
        category=row.category,
        status=TaskStatus(row.status),
        priority=Priority(row.priority),
        due_date=row.due_date,
        created_at=row.created_at,
        updated_at=row.updated_at,
        completed_at=row.completed_at,
        recurrence_rule_id=row.recurrence_rule_id,
        series_id=row.series_id,
        occurrence_number=row.occurrence_number,
        scope=TaskScope(row.scope or "personal"),
        assignee=assignee,
        collaborator_ids=_ids_from_json(row.collaborator_ids),
        watcher_ids=_ids_from_json(row.watcher_ids),
        team_id=row.team_id,
        work_type=row.work_type or "mission_support",
        effort_hours=row.effort_hours,
    )


# -- RecurrenceRule -------------------------------------------------------
def rule_to_row(rule: RecurrenceRule) -> RecurrenceRuleRow:
    return RecurrenceRuleRow(
        id=rule.id,
        owner_id=rule.owner_id,
        name=rule.name,
        frequency=rule.frequency.value,
        interval=rule.interval,
        day_of_week=rule.day_of_week,
        anchor_date=rule.anchor_date,
        next_occurrence=rule.next_occurrence,
        end_type=rule.end_type.value,
        end_count=rule.end_count,
        end_date=rule.end_date,
        occurrences_generated=rule.occurrences_generated,
        active=rule.active,
        created_at=rule.created_at,
    )


def apply_rule_to_row(rule: RecurrenceRule, row: RecurrenceRuleRow) -> None:
    row.name = rule.name
    row.frequency = rule.frequency.value
    row.interval = rule.interval
    row.day_of_week = rule.day_of_week
    row.anchor_date = rule.anchor_date
    row.next_occurrence = rule.next_occurrence
    row.end_type = rule.end_type.value
    row.end_count = rule.end_count
    row.end_date = rule.end_date
    row.occurrences_generated = rule.occurrences_generated
    row.active = rule.active


def row_to_rule(row: RecurrenceRuleRow) -> RecurrenceRule:
    return RecurrenceRule(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        frequency=Frequency(row.frequency),
        interval=row.interval,
        day_of_week=row.day_of_week,
        anchor_date=row.anchor_date,
        next_occurrence=row.next_occurrence,
        end_type=EndType(row.end_type),
        end_count=row.end_count,
        end_date=row.end_date,
        occurrences_generated=row.occurrences_generated,
        active=row.active,
        created_at=row.created_at,
    )


# -- Settings -------------------------------------------------------------
def row_to_settings(row: SettingsRow) -> OperatorSettings:
    return OperatorSettings(
        owner_id=row.owner_id,
        warning_window_days=row.warning_window_days,
        timezone=row.timezone,
        seed_version=row.seed_version,
        calendar_seed_version=row.calendar_seed_version,
        email_seed_version=row.email_seed_version,
        demo_arrival_seq=row.demo_arrival_seq,
        updated_at=row.updated_at,
    )


def settings_to_row(settings: OperatorSettings) -> SettingsRow:
    return SettingsRow(
        owner_id=settings.owner_id,
        warning_window_days=settings.warning_window_days,
        timezone=settings.timezone,
        seed_version=settings.seed_version,
        calendar_seed_version=settings.calendar_seed_version,
        email_seed_version=settings.email_seed_version,
        demo_arrival_seq=settings.demo_arrival_seq,
        updated_at=settings.updated_at,
    )


# -- Category -------------------------------------------------------------
def row_to_category(row: CategoryRow) -> Category:
    return Category(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        created_at=row.created_at,
        active=row.active,
        is_default=row.is_default,
    )


def category_to_row(category: Category) -> CategoryRow:
    return CategoryRow(
        id=category.id,
        owner_id=category.owner_id,
        name=category.name,
        created_at=category.created_at,
        active=category.active,
        is_default=category.is_default,
    )


# -- CalendarEvent --------------------------------------------------------
def row_to_calendar_event(row: CalendarEventRow) -> CalendarEventRecord:
    return CalendarEventRecord(
        id=row.id,
        owner_id=row.owner_id,
        uid=row.uid,
        calendar_id=row.calendar_id,
        summary=row.summary,
        start=row.start,
        end=row.end,
        all_day=row.all_day,
        location=row.location,
        description=row.description,
        href=row.href,
        task_id=row.task_id,
        sequence=row.sequence,
        timezone=row.timezone,
        synced_at=row.synced_at,
    )


def calendar_event_to_row(record: CalendarEventRecord) -> CalendarEventRow:
    return CalendarEventRow(
        id=record.id,
        owner_id=record.owner_id,
        uid=record.uid,
        calendar_id=record.calendar_id,
        summary=record.summary,
        start=record.start,
        end=record.end,
        all_day=record.all_day,
        location=record.location,
        description=record.description,
        href=record.href,
        task_id=record.task_id,
        sequence=record.sequence,
        timezone=record.timezone,
        synced_at=record.synced_at,
    )


def apply_calendar_event_to_row(record: CalendarEventRecord, row: CalendarEventRow) -> None:
    row.uid = record.uid
    row.calendar_id = record.calendar_id
    row.summary = record.summary
    row.start = record.start
    row.end = record.end
    row.all_day = record.all_day
    row.location = record.location
    row.description = record.description
    row.href = record.href
    row.task_id = record.task_id
    row.sequence = record.sequence
    row.timezone = record.timezone
    row.synced_at = record.synced_at


# -- EmailSource ----------------------------------------------------------
def row_to_email_source(row: EmailSourceRow) -> EmailSource:
    return EmailSource(
        id=row.id,
        owner_id=row.owner_id,
        message_id=row.message_id,
        task_id=row.task_id,
        sender=row.sender,
        subject=row.subject,
        received_at=row.received_at,
        captured_at=row.captured_at,
    )


def email_source_to_row(source: EmailSource) -> EmailSourceRow:
    return EmailSourceRow(
        id=source.id,
        owner_id=source.owner_id,
        message_id=source.message_id,
        task_id=source.task_id,
        sender=source.sender,
        subject=source.subject,
        received_at=source.received_at,
        captured_at=source.captured_at,
    )


def apply_email_source_to_row(source: EmailSource, row: EmailSourceRow) -> None:
    row.message_id = source.message_id
    row.task_id = source.task_id
    row.sender = source.sender
    row.subject = source.subject
    row.received_at = source.received_at
    row.captured_at = source.captured_at


# -- Squadron foundation -------------------------------------------------
def squadron_to_row(entity: Squadron) -> SquadronRow:
    return SquadronRow(id=entity.id, name=entity.name, created_at=entity.created_at, updated_at=entity.updated_at)


def row_to_squadron(row: SquadronRow) -> Squadron:
    return Squadron(id=row.id, name=row.name, created_at=row.created_at, updated_at=row.updated_at)


def apply_squadron_to_row(entity: Squadron, row: SquadronRow) -> None:
    row.name = entity.name
    row.updated_at = entity.updated_at


def membership_to_row(entity: Membership) -> MembershipRow:
    return MembershipRow(
        id=entity.id, squadron_id=entity.squadron_id, user_id=entity.user_id,
        role=entity.role.value, status=entity.status.value,
        created_at=entity.created_at, updated_at=entity.updated_at,
        invited_by=entity.invited_by, invited_at=entity.invited_at,
        activated_at=entity.activated_at, suspended_at=entity.suspended_at,
        removed_at=entity.removed_at,
    )


def row_to_membership(row: MembershipRow) -> Membership:
    return Membership(
        id=row.id, squadron_id=row.squadron_id, user_id=row.user_id,
        role=SquadronRole(row.role), status=MembershipStatus(row.status),
        created_at=row.created_at, updated_at=row.updated_at,
        invited_by=row.invited_by, invited_at=row.invited_at,
        activated_at=row.activated_at, suspended_at=row.suspended_at,
        removed_at=row.removed_at,
    )


def apply_membership_to_row(entity: Membership, row: MembershipRow) -> None:
    row.role = entity.role.value
    row.status = entity.status.value
    row.updated_at = entity.updated_at
    row.invited_by = entity.invited_by
    row.invited_at = entity.invited_at
    row.activated_at = entity.activated_at
    row.suspended_at = entity.suspended_at
    row.removed_at = entity.removed_at


def team_to_row(entity: Team) -> TeamRow:
    return TeamRow(
        id=entity.id, squadron_id=entity.squadron_id, name=entity.name,
        description=entity.description, created_at=entity.created_at,
        updated_at=entity.updated_at,
    )


def row_to_team(row: TeamRow) -> Team:
    return Team(
        id=row.id, squadron_id=row.squadron_id, name=row.name,
        description=row.description, created_at=row.created_at,
        updated_at=row.updated_at,
    )


def apply_team_to_row(entity: Team, row: TeamRow) -> None:
    row.name = entity.name
    row.description = entity.description
    row.updated_at = entity.updated_at


def team_membership_to_row(entity: TeamMembership, *, squadron_id: str) -> TeamMembershipRow:
    return TeamMembershipRow(
        squadron_id=squadron_id, id=entity.id, team_id=entity.team_id, user_id=entity.user_id,
        started_at=entity.started_at, ended_at=entity.ended_at,
    )


def row_to_team_membership(row: TeamMembershipRow) -> TeamMembership:
    return TeamMembership(
        id=row.id, team_id=row.team_id, user_id=row.user_id,
        started_at=row.started_at, ended_at=row.ended_at,
    )


def apply_team_membership_to_row(entity: TeamMembership, row: TeamMembershipRow) -> None:
    row.ended_at = entity.ended_at


def duty_position_to_row(entity: DutyPosition) -> DutyPositionRow:
    return DutyPositionRow(
        id=entity.id, squadron_id=entity.squadron_id, name=entity.name,
        team_id=entity.team_id, created_at=entity.created_at,
        updated_at=entity.updated_at,
    )


def row_to_duty_position(row: DutyPositionRow) -> DutyPosition:
    return DutyPosition(
        id=row.id, squadron_id=row.squadron_id, name=row.name,
        team_id=row.team_id, created_at=row.created_at,
        updated_at=row.updated_at, assignments=[],
    )


def apply_duty_position_to_row(entity: DutyPosition, row: DutyPositionRow) -> None:
    row.name = entity.name
    row.team_id = entity.team_id
    row.updated_at = entity.updated_at


def duty_position_assignment_to_row(
    entity: DutyPositionAssignment, *, squadron_id: str
) -> DutyPositionAssignmentRow:
    return DutyPositionAssignmentRow(
        squadron_id=squadron_id, id=entity.id, duty_position_id=entity.duty_position_id,
        user_id=entity.user_id, started_at=entity.started_at,
        ended_at=entity.ended_at,
    )


def row_to_duty_position_assignment(row: DutyPositionAssignmentRow) -> DutyPositionAssignment:
    return DutyPositionAssignment(
        id=row.id, duty_position_id=row.duty_position_id,
        user_id=row.user_id, started_at=row.started_at,
        ended_at=row.ended_at,
    )


def apply_duty_position_assignment_to_row(
    entity: DutyPositionAssignment, row: DutyPositionAssignmentRow
) -> None:
    row.ended_at = entity.ended_at


# -- Decision audit -------------------------------------------------------
def _dump_json_list(values: tuple[str, ...]) -> str | None:
    return json.dumps(list(values)) if values else None


def _load_json_list(value: str | None) -> list[str]:
    if not value:
        return []
    loaded = json.loads(value)
    return [str(item) for item in loaded]


def decision_audit_to_row(record: DecisionAuditRecord) -> DecisionAuditRow:
    provenance = record.provenance
    return DecisionAuditRow(
        audit_id=record.audit_id,
        squadron_id=record.squadron_id,
        recorded_at=record.recorded_at,
        decision_type=provenance.decision_type,
        context_hash=provenance.context_hash,
        context_schema_version=provenance.context_schema_version,
        classification_ceiling=provenance.classification_ceiling,
        provider=provenance.provider,
        provider_version=provenance.provider_version,
        contract_version=provenance.contract_version,
        confidence=provenance.confidence,
        threshold=provenance.threshold,
        policy_version=provenance.policy_version,
        timeout_seconds=provenance.timeout_seconds,
        outcome=provenance.outcome,
        abstention_reason=provenance.abstention_reason,
        chosen_value=provenance.chosen_value,
        score=provenance.score,
        latency_ms=provenance.latency_ms,
        correlation_id=provenance.correlation_id,
        excluded_fields=_dump_json_list(provenance.excluded_fields),
        over_cap_fields=_dump_json_list(provenance.over_cap_fields),
        withheld_fields=(
            json.dumps(
                [
                    {"name": withheld.name, "reason": withheld.reason.value}
                    for withheld in provenance.withheld_fields
                ]
            )
            if provenance.withheld_fields
            else None
        ),
        resource_refs=_dump_json_list(provenance.resource_refs),
    )


def row_to_decision_audit(row: DecisionAuditRow) -> DecisionAuditRecord:
    withheld = json.loads(row.withheld_fields) if row.withheld_fields else []
    return DecisionAuditRecord(
        audit_id=row.audit_id,
        recorded_at=row.recorded_at,
        squadron_id=row.squadron_id,
        provenance=DecisionProvenance(
            decision_type=row.decision_type,
            context_hash=row.context_hash,
            context_schema_version=row.context_schema_version,
            classification_ceiling=row.classification_ceiling,
            provider=row.provider,
            provider_version=row.provider_version,
            contract_version=row.contract_version,
            confidence=row.confidence,
            threshold=row.threshold,
            policy_version=row.policy_version,
            timeout_seconds=row.timeout_seconds,
            outcome=row.outcome,
            abstention_reason=row.abstention_reason,
            chosen_value=row.chosen_value,
            score=row.score,
            latency_ms=row.latency_ms,
            correlation_id=row.correlation_id,
            excluded_fields=tuple(_load_json_list(row.excluded_fields)),
            over_cap_fields=tuple(_load_json_list(row.over_cap_fields)),
            withheld_fields=tuple(
                WithheldField(name=item["name"], reason=WithholdingReason(item["reason"]))
                for item in withheld
            ),
            resource_refs=tuple(_load_json_list(row.resource_refs)),
        ),
    )
