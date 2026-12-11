"""Pydantic v2 response schemas (transport layer).

Includes computed fields (``urgency``, ``days_until_due``, embedded recurrence)
which are derived, never stored.
"""
from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict

from ...domain.tasks.enums import (
    AssigneeKind,
    EndType,
    Frequency,
    Priority,
    TaskScope,
    TaskStatus,
    Urgency,
)


class AssigneeResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    kind: AssigneeKind
    id: str


class RecurrenceSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rule_id: str
    name: str
    frequency: Frequency
    interval: int
    day_of_week: int | None
    end_type: EndType
    active: bool
    occurrences_generated: int
    next_occurrence: date | None


class TaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    owner_id: str
    title: str
    description: str | None
    category: str
    status: TaskStatus
    priority: Priority
    due_date: date | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None
    series_id: str | None
    occurrence_number: int
    scope: TaskScope
    squadron_id: str | None
    team_id: str | None
    work_type: str | None
    effort_hours: float | None
    assignee: AssigneeResponse | None
    collaborator_ids: list[str]
    watcher_ids: list[str]
    recurrence: RecurrenceSummaryResponse | None
    urgency: Urgency
    days_until_due: int | None


class TaskListResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    items: list[TaskResponse]
    total: int


class SquadronMemberResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: str
    display_name: str
    role: str
    membership_status: str
    team_ids: list[str]
    team_names: list[str]
    duty_position_ids: list[str]
    duty_position_names: list[str]
    open_task_count: int
    overdue_task_count: int
    owned_open_task_count: int
    assigned_open_task_count: int


class SquadronTeamResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    member_count: int
    open_task_count: int
    overdue_task_count: int


class SquadronDutyPositionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    team_id: str | None
    team_name: str | None
    holder_id: str | None
    holder_display_name: str | None
    vacant: bool


class SquadronOverviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    squadron_id: str
    squadron_name: str
    today: date
    timezone: str
    warning_window_days: int
    active_member_count: int
    team_count: int
    open_task_count: int
    overdue_task_count: int
    unassigned_task_count: int
    summary: str
    members: list[SquadronMemberResponse]
    teams: list[SquadronTeamResponse]
    duty_positions: list[SquadronDutyPositionResponse]
    unassigned_tasks: list[TaskResponse]


class SquadronMemberTasksResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    member: SquadronMemberResponse
    tasks: list[TaskResponse]
    total: int


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    active: bool
    is_default: bool


class SettingsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    warning_window_days: int
    timezone: str
    categories: list[CategoryResponse]


class TimezonesResponse(BaseModel):
    """Curated IANA shortlist for the Settings selector.

    ``default_timezone`` is the operator's configured zone so the UI can
    guarantee it is selectable even if it is not in the shortlist.
    """

    timezones: list[str]
    default_timezone: str


class CountsResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    overdue: int
    due: int
    watch: int
    horizon: int
    completed_this_week: int


class DashboardResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    today: date
    timezone: str
    greeting_name: str
    warning_window_days: int
    watch_label: str
    readiness_summary: str
    counts: CountsResponse
    today_tasks: list[TaskResponse]
    watch_tasks: list[TaskResponse]
    horizon_tasks: list[TaskResponse]


class BriefingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date: date
    timezone: str
    today: list[TaskResponse]
    upcoming: list[TaskResponse]
    overdue: list[TaskResponse]
    recurring_obligations: list[TaskResponse]
    look_ahead: str


class RecurrencePreviewResponse(BaseModel):
    dates: list[date]


class RecurrenceOverviewItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    rule_id: str
    name: str
    frequency: Frequency
    interval: int
    day_of_week: int | None
    end_type: EndType
    active: bool
    occurrences_generated: int
    next_occurrence: date | None


class RecurrenceOverviewResponse(BaseModel):
    rules: list[RecurrenceOverviewItem]
    upcoming: list[UpcomingOccurrenceResponse]


class UpcomingOccurrenceResponse(BaseModel):
    name: str
    date: date


class ResetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tasks_deleted: int
    rules_deleted: int
    categories_restored: int
    mailbox_cleared: int = 0
    calendar_cleared: int = 0


class DemoArrivalResponse(BaseModel):
    """Result of a live demo arrival injection (one email, one calendar event)."""

    model_config = ConfigDict(from_attributes=True)

    email_delivered: bool
    email_detail: str
    calendar_delivered: bool
    calendar_detail: str


class HealthResponse(BaseModel):
    status: str
    environment: str
    database_adapter: str
    auth_provider: str


class PrincipalResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    display_name: str
    timezone: str
    roles: list[str]


# -- calendar -------------------------------------------------------------
class CalendarEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    uid: str
    calendar_id: str
    summary: str
    start: datetime
    end: datetime | None
    all_day: bool
    location: str | None
    description: str | None
    task_id: str | None
    captured: bool


class CalendarAgendaResponse(BaseModel):
    date: date
    timezone: str
    window_days: int
    available: bool
    events: list[CalendarEventResponse]
    detail: str | None = None


class CalendarStatusResponse(BaseModel):
    available: bool
    provider: str | None
    calendar_id: str | None
    cached_events: int
    last_synced_at: datetime | None
    detail: str | None = None


class CalendarSyncResponse(BaseModel):
    fetched: int
    created: int
    updated: int
    pruned: int
    synced_at: datetime


# -- email ----------------------------------------------------------------
class EmailSummaryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    message_id: str
    sender: str
    subject: str
    received_at: datetime | None
    snippet: str
    captured: bool
    task_id: str | None


class EmailMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    message_id: str
    sender: str
    subject: str
    received_at: datetime | None
    body: str
    captured: bool
    task_id: str | None


class MailboxStatusResponse(BaseModel):
    available: bool
    provider: str | None
    mailbox: str | None
    message_count: int
    captured_count: int


# -- ASK GOOSE / Jev ------------------------------------------------------
class JevCitationResponse(BaseModel):
    citation_id: str
    kind: str
    id: str
    title: str
    detail: str
    task_id: str | None = None
    owner_id: str | None = None


class JevWithheldFieldResponse(BaseModel):
    name: str
    reason: str


class JevDecisionProvenanceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    decision_type: str
    context_hash: str
    context_schema_version: str
    classification_ceiling: str
    provider: str
    provider_version: str
    contract_version: str
    confidence: float
    threshold: float
    policy_version: str
    timeout_seconds: float
    outcome: str
    abstention_reason: str | None
    latency_ms: float
    correlation_id: str | None
    excluded_fields: list[str]
    over_cap_fields: list[str]
    withheld_fields: list[JevWithheldFieldResponse]
    resource_refs: list[str]


class JevDecisionAuditResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    persisted: bool
    audit_id: str | None = None
    failure: str | None = None


class JevIntentRoutingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    intent: str
    source: str
    confidence: float | None
    abstention_reason: str | None
    provenance: JevDecisionProvenanceResponse | None
    audit: JevDecisionAuditResponse | None = None


class JevDecisionAuditRecordResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    audit_id: str
    recorded_at: datetime
    squadron_id: str
    provenance: JevDecisionProvenanceResponse


class JevDecisionAuditListResponse(BaseModel):
    records: list[JevDecisionAuditRecordResponse]
    count: int


class JevDecisionStatusResponse(BaseModel):
    available: bool
    enabled: bool
    provider: str | None
    provider_version: str | None
    provider_kind: str
    detail: str | None = None


class JevAnswerResponse(BaseModel):
    available: bool
    answer: str
    citations: list[JevCitationResponse]
    provider: str
    provider_kind: str
    grounded: bool
    warnings: list[str]
    context_summary: dict
    detail: str | None = None
    routing: JevIntentRoutingResponse | None = None


class JevStatusResponse(BaseModel):
    available: bool
    provider: str | None
    provider_kind: str
    detail: str | None = None


class JevProposalResponse(BaseModel):
    proposal_id: str
    kind: str
    summary: str
    change: dict
    rationale: str
    citations: list[JevCitationResponse]
    persisted: bool
    requires_approval: bool


RecurrenceOverviewResponse.model_rebuild()
