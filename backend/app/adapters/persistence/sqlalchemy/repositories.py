"""SQLAlchemy repository implementations.

Repositories map rows to domain entities and back, scope every query by
``owner_id``, and never commit — the unit of work owns the transaction.  Driver
errors are translated into the application-owned ``PersistenceError``.
"""
from __future__ import annotations

import builtins
from datetime import date, datetime, time
from typing import cast

from sqlalchemy import CursorResult, and_, delete, func, or_, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from ....application.dto.decision_audit import DecisionAuditRecord
from ....application.ports.persistence import PersistenceError, TaskQuery, TaskVisibilityCriteria
from ....calendar.entities import CalendarEventRecord
from ....domain.settings.entities import Category, OperatorSettings
from ....domain.shared.errors import ConflictError
from ....domain.squadron.entities import Membership, Squadron
from ....domain.squadron.enums import MembershipStatus
from ....domain.squadron.roster import RosterDutyPosition, RosterMember, RosterTeam, SquadronRoster
from ....domain.squadron.teams import (
    OVERLAPPING_ASSIGNMENT,
    DutyPosition,
    DutyPositionAssignment,
    Team,
    TeamMembership,
)
from ....domain.tasks.entities import RecurrenceRule, Task
from ....domain.tasks.enums import AssigneeKind, TaskScope, TaskStatus
from ....domain.tasks.value_objects import category_key
from ....mailbox.entities import EmailSource
from .mappers import (
    apply_calendar_event_to_row,
    apply_email_source_to_row,
    apply_rule_to_row,
    apply_task_to_row,
    calendar_event_to_row,
    category_to_row,
    decision_audit_to_row,
    duty_position_assignment_to_row,
    duty_position_to_row,
    email_source_to_row,
    membership_to_row,
    row_to_calendar_event,
    row_to_category,
    row_to_decision_audit,
    row_to_email_source,
    row_to_rule,
    row_to_settings,
    row_to_task,
    rule_to_row,
    settings_to_row,
    squadron_to_row,
    task_to_row,
    team_membership_to_row,
    team_to_row,
)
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


class SqlAlchemyTaskRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, task_id: str, owner_id: str) -> Task | None:
        row = self._session.get(TaskRow, task_id)
        if row is None or row.owner_id != owner_id:
            return None
        return row_to_task(row)

    def list(self, criteria: TaskQuery, owner_id: str) -> list[Task]:
        stmt = select(TaskRow).where(TaskRow.owner_id == owner_id)
        if not criteria.include_all_statuses and criteria.status is not None:
            stmt = stmt.where(TaskRow.status == criteria.status.value)
        if criteria.category is not None:
            stmt = stmt.where(func.lower(TaskRow.category) == criteria.category.casefold())
        if criteria.search:
            like = f"%{criteria.search.casefold()}%"
            stmt = stmt.where(
                or_(
                    func.lower(TaskRow.title).like(like),
                    func.lower(func.coalesce(TaskRow.description, "")).like(like),
                )
            )
        if criteria.recurrence_rule_id is not None:
            stmt = stmt.where(TaskRow.recurrence_rule_id == criteria.recurrence_rule_id)

        stmt = stmt.order_by(
            TaskRow.status.desc(),        # 'open' sorts before 'completed' descending
            TaskRow.due_date.is_(None),   # dated tasks first
            TaskRow.due_date.asc(),
            TaskRow.created_at.asc(),
        )
        rows = self._session.execute(stmt).scalars().all()
        return [row_to_task(row) for row in rows]

    def _share_clause(self, actor_id: str, dialect_name: str | None = None):  # noqa: ANN201
        quoted_actor = f'"{actor_id}"'
        dialect = dialect_name or self._session.get_bind().dialect.name
        # Exact substring match avoids LIKE's wildcard and case-folding
        # semantics (SQLite folds ASCII case, PostgreSQL does not).
        if dialect == "sqlite":
            return or_(
                func.instr(TaskRow.collaborator_ids, quoted_actor) > 0,
                func.instr(TaskRow.watcher_ids, quoted_actor) > 0,
            )
        return or_(
            func.strpos(TaskRow.collaborator_ids, quoted_actor) > 0,
            func.strpos(TaskRow.watcher_ids, quoted_actor) > 0,
        )

    def list_visible_in_squadron(
        self,
        visibility: TaskVisibilityCriteria,
        *,
        status: TaskStatus | None = None,
        include_all_statuses: bool = False,
        associated_user_id: str | None = None,
        associated_position_ids: tuple[str, ...] | None = None,
        unassigned: bool = False,
        due_before: date | None = None,
    ) -> builtins.list[Task]:
        """List squadron tasks the actor may see, filtered in SQL.

        Visibility follows ADR-006: owner, named shares, active team members for
        team-scoped work, and every active squadron member for squadron-scoped
        work.  A team-scoped task is never widened to the whole squadron.
        """
        share_clause = self._share_clause(visibility.actor_id)
        clauses = [
            TaskRow.owner_id == visibility.actor_id,
            TaskRow.scope == TaskScope.SQUADRON.value,
            share_clause,
            and_(
                TaskRow.assignee_kind == AssigneeKind.USER.value,
                TaskRow.assignee_id == visibility.actor_id,
            ),
        ]
        if visibility.actor_team_ids:
            teams = tuple(sorted(visibility.actor_team_ids))
            clauses.extend(
                (
                    and_(
                        TaskRow.scope == TaskScope.TEAM.value,
                        TaskRow.team_id.in_(teams),
                    ),
                    and_(
                        TaskRow.assignee_kind == AssigneeKind.TEAM.value,
                        TaskRow.assignee_id.in_(teams),
                    ),
                )
            )
        if visibility.actor_duty_position_ids:
            clauses.append(
                and_(
                    TaskRow.assignee_kind == AssigneeKind.DUTY_POSITION.value,
                    TaskRow.assignee_id.in_(
                        tuple(sorted(visibility.actor_duty_position_ids))
                    ),
                )
            )

        stmt = select(TaskRow).where(
            or_(
                TaskRow.squadron_id == visibility.squadron_id,
                # Compatibility for rows created before the squadron backfill
                # (#32): an actor's own unassigned-tenant rows stay visible
                # rather than disappearing from the scope-aware read path.
                and_(
                    TaskRow.squadron_id.is_(None),
                    TaskRow.owner_id == visibility.actor_id,
                ),
            ),
            or_(*clauses),
        )
        if not include_all_statuses and status is not None:
            stmt = stmt.where(TaskRow.status == status.value)
        if associated_user_id is not None:
            associated = [
                TaskRow.owner_id == associated_user_id,
                and_(
                    TaskRow.assignee_kind == AssigneeKind.USER.value,
                    TaskRow.assignee_id == associated_user_id,
                ),
            ]
            if associated_position_ids:
                associated.append(
                    and_(
                        TaskRow.assignee_kind == AssigneeKind.DUTY_POSITION.value,
                        TaskRow.assignee_id.in_(tuple(sorted(associated_position_ids))),
                    )
                )
            stmt = stmt.where(or_(*associated))
        if unassigned:
            stmt = stmt.where(TaskRow.assignee_kind.is_(None))
        if due_before is not None:
            stmt = stmt.where(
                TaskRow.due_date.is_not(None),
                TaskRow.due_date < due_before,
            )

        stmt = stmt.order_by(
            TaskRow.status.desc(),
            TaskRow.due_date.is_(None),
            TaskRow.due_date.asc(),
            TaskRow.created_at.asc(),
        )
        rows = self._session.execute(stmt).scalars().all()
        return [row_to_task(row) for row in rows]

    def save(self, task: Task) -> Task:
        try:
            row = self._session.get(TaskRow, task.id)
            if row is None:
                self._session.add(task_to_row(task))
            else:
                if row.owner_id != task.owner_id:
                    raise PersistenceError("cannot reassign task owner")
                apply_task_to_row(task, row)
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save task: {exc}") from exc
        return task

    def delete(self, task_id: str, owner_id: str) -> bool:
        row = self._session.get(TaskRow, task_id)
        if row is None or row.owner_id != owner_id:
            return False
        try:
            self._session.delete(row)
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to delete task: {exc}") from exc
        return True

    def find_open_by_recurrence_rule(self, rule_id: str, owner_id: str) -> Task | None:
        stmt = (
            select(TaskRow)
            .where(
                TaskRow.owner_id == owner_id,
                TaskRow.recurrence_rule_id == rule_id,
                TaskRow.status == TaskStatus.OPEN.value,
            )
            .order_by(TaskRow.occurrence_number.asc())
            .limit(1)
        )
        row = self._session.execute(stmt).scalars().first()
        return row_to_task(row) if row is not None else None

    def count_by_series(self, series_id: str, owner_id: str) -> int:
        stmt = select(func.count()).select_from(TaskRow).where(
            TaskRow.owner_id == owner_id, TaskRow.series_id == series_id
        )
        return int(self._session.execute(stmt).scalar_one())

    def exists_any(self, owner_id: str) -> bool:
        stmt = select(func.count()).select_from(TaskRow).where(TaskRow.owner_id == owner_id)
        return int(self._session.execute(stmt).scalar_one()) > 0


class SqlAlchemyRecurrenceRuleRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, rule_id: str, owner_id: str) -> RecurrenceRule | None:
        row = self._session.get(RecurrenceRuleRow, rule_id)
        if row is None or row.owner_id != owner_id:
            return None
        return row_to_rule(row)

    def save(self, rule: RecurrenceRule) -> RecurrenceRule:
        try:
            row = self._session.get(RecurrenceRuleRow, rule.id)
            if row is None:
                self._session.add(rule_to_row(rule))
            else:
                if row.owner_id != rule.owner_id:
                    raise PersistenceError("cannot reassign rule owner")
                apply_rule_to_row(rule, row)
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save recurrence rule: {exc}") from exc
        return rule

    def list_active(self, owner_id: str) -> list[RecurrenceRule]:
        stmt = (
            select(RecurrenceRuleRow)
            .where(RecurrenceRuleRow.owner_id == owner_id, RecurrenceRuleRow.active.is_(True))
            .order_by(RecurrenceRuleRow.created_at.asc())
        )
        return [row_to_rule(r) for r in self._session.execute(stmt).scalars().all()]

    def list_all(self, owner_id: str) -> list[RecurrenceRule]:
        stmt = (
            select(RecurrenceRuleRow)
            .where(RecurrenceRuleRow.owner_id == owner_id)
            .order_by(RecurrenceRuleRow.created_at.asc())
        )
        return [row_to_rule(r) for r in self._session.execute(stmt).scalars().all()]

    def count_tasks_referencing(self, rule_id: str, owner_id: str) -> int:
        stmt = select(func.count()).select_from(TaskRow).where(
            TaskRow.owner_id == owner_id, TaskRow.recurrence_rule_id == rule_id
        )
        return int(self._session.execute(stmt).scalar_one())

    def delete(self, rule_id: str, owner_id: str) -> bool:
        row = self._session.get(RecurrenceRuleRow, rule_id)
        if row is None or row.owner_id != owner_id:
            return False
        try:
            self._session.delete(row)
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to delete recurrence rule: {exc}") from exc
        return True


class SqlAlchemySettingsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, owner_id: str) -> OperatorSettings | None:
        row = self._session.get(SettingsRow, owner_id)
        return row_to_settings(row) if row is not None else None

    def save(self, settings: OperatorSettings) -> OperatorSettings:
        try:
            row = self._session.get(SettingsRow, settings.owner_id)
            if row is None:
                self._session.add(settings_to_row(settings))
            else:
                # Copy every mapped column from the single mapper rather than
                # assigning fields by hand: a hand-written list silently drops
                # any newly added settings field from the update path (this is
                # exactly how ``demo_arrival_seq`` failed to persist).
                mapped = settings_to_row(settings)
                for column in SettingsRow.__table__.columns:
                    setattr(row, column.name, getattr(mapped, column.name))
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save settings: {exc}") from exc
        return settings


class SqlAlchemyCategoryRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def list(self, owner_id: str, *, include_inactive: bool = False) -> list[Category]:
        stmt = select(CategoryRow).where(CategoryRow.owner_id == owner_id)
        if not include_inactive:
            stmt = stmt.where(CategoryRow.active.is_(True))
        stmt = stmt.order_by(CategoryRow.created_at.asc(), CategoryRow.name.asc())
        return [row_to_category(r) for r in self._session.execute(stmt).scalars().all()]

    def get_by_id(self, category_id: str, owner_id: str) -> Category | None:
        row = self._session.get(CategoryRow, category_id)
        if row is None or row.owner_id != owner_id:
            return None
        return row_to_category(row)

    def find_by_name(self, name: str, owner_id: str) -> Category | None:
        target = category_key(name)
        for row in self._session.execute(
            select(CategoryRow).where(CategoryRow.owner_id == owner_id)
        ).scalars():
            if category_key(row.name) == target:
                return row_to_category(row)
        return None

    def save(self, category: Category) -> Category:
        try:
            row = self._session.get(CategoryRow, category.id)
            if row is None:
                self._session.add(category_to_row(category))
            else:
                row.name = category.name
                row.active = category.active
                row.is_default = category.is_default
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save category: {exc}") from exc
        return category

    def delete(self, category_id: str, owner_id: str) -> bool:
        row = self._session.get(CategoryRow, category_id)
        if row is None or row.owner_id != owner_id:
            return False
        try:
            self._session.delete(row)
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to delete category: {exc}") from exc
        return True

    def count(self, owner_id: str) -> int:
        stmt = select(func.count()).select_from(CategoryRow).where(CategoryRow.owner_id == owner_id)
        return int(self._session.execute(stmt).scalar_one())


class SqlAlchemyCalendarEventRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, event_id: str, owner_id: str) -> CalendarEventRecord | None:
        row = self._session.get(CalendarEventRow, event_id)
        if row is None or row.owner_id != owner_id:
            return None
        return row_to_calendar_event(row)

    def get_by_uid(self, uid: str, calendar_id: str, owner_id: str) -> CalendarEventRecord | None:
        stmt = select(CalendarEventRow).where(
            CalendarEventRow.owner_id == owner_id,
            CalendarEventRow.uid == uid,
            CalendarEventRow.calendar_id == calendar_id,
        )
        row = self._session.execute(stmt).scalars().first()
        return row_to_calendar_event(row) if row is not None else None

    def list(
        self, owner_id: str, *, start: date | None = None, end: date | None = None
    ) -> list[CalendarEventRecord]:
        stmt = select(CalendarEventRow).where(CalendarEventRow.owner_id == owner_id)
        if start is not None:
            stmt = stmt.where(CalendarEventRow.start >= datetime.combine(start, time.min))
        if end is not None:
            stmt = stmt.where(CalendarEventRow.start <= datetime.combine(end, time.max))
        stmt = stmt.order_by(CalendarEventRow.start.asc(), CalendarEventRow.summary.asc())
        return [row_to_calendar_event(r) for r in self._session.execute(stmt).scalars().all()]

    def save(self, record: CalendarEventRecord) -> CalendarEventRecord:
        try:
            row = self._session.get(CalendarEventRow, record.id)
            if row is None:
                self._session.add(calendar_event_to_row(record))
            else:
                if row.owner_id != record.owner_id:
                    raise PersistenceError("cannot reassign calendar event owner")
                apply_calendar_event_to_row(record, row)
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save calendar event: {exc}") from exc
        return record

    def delete(self, event_id: str, owner_id: str) -> bool:
        row = self._session.get(CalendarEventRow, event_id)
        if row is None or row.owner_id != owner_id:
            return False
        try:
            self._session.delete(row)
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to delete calendar event: {exc}") from exc
        return True

    def delete_missing(self, calendar_id: str, keep_uids: set[str], owner_id: str) -> int:
        """Delete cached events in a calendar whose uid is no longer present."""
        stmt = select(CalendarEventRow).where(
            CalendarEventRow.owner_id == owner_id,
            CalendarEventRow.calendar_id == calendar_id,
        )
        removed = 0
        try:
            for row in self._session.execute(stmt).scalars().all():
                if row.uid not in keep_uids:
                    self._session.delete(row)
                    removed += 1
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to prune calendar events: {exc}") from exc
        return removed

    def count(self, owner_id: str) -> int:
        stmt = (
            select(func.count()).select_from(CalendarEventRow).where(CalendarEventRow.owner_id == owner_id)
        )
        return int(self._session.execute(stmt).scalar_one())


class SqlAlchemyEmailSourceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_message_id(self, message_id: str, owner_id: str) -> EmailSource | None:
        stmt = select(EmailSourceRow).where(
            EmailSourceRow.owner_id == owner_id, EmailSourceRow.message_id == message_id
        )
        row = self._session.execute(stmt).scalars().first()
        return row_to_email_source(row) if row is not None else None

    def list(self, owner_id: str) -> list[EmailSource]:
        stmt = (
            select(EmailSourceRow)
            .where(EmailSourceRow.owner_id == owner_id)
            .order_by(EmailSourceRow.captured_at.desc())
        )
        return [row_to_email_source(r) for r in self._session.execute(stmt).scalars().all()]

    def save(self, source: EmailSource) -> EmailSource:
        try:
            row = self._session.get(EmailSourceRow, source.id)
            if row is None:
                self._session.add(email_source_to_row(source))
            else:
                if row.owner_id != source.owner_id:
                    raise PersistenceError("cannot reassign email source owner")
                apply_email_source_to_row(source, row)
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save email source: {exc}") from exc
        return source

    def delete(self, source_id: str, owner_id: str) -> bool:
        row = self._session.get(EmailSourceRow, source_id)
        if row is None or row.owner_id != owner_id:
            return False
        try:
            self._session.delete(row)
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to delete email source: {exc}") from exc
        return True

    def count(self, owner_id: str) -> int:
        stmt = select(func.count()).select_from(EmailSourceRow).where(EmailSourceRow.owner_id == owner_id)
        return int(self._session.execute(stmt).scalar_one())


def _display_name(user_id: str) -> str:
    return user_id.replace("_", " ").replace("-", " ").title()


class SqlAlchemySquadronRepository:
    """Roster projection and seed writes for the single squadron."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_roster(self, user_id: str) -> SquadronRoster | None:
        membership = self._session.execute(
            select(MembershipRow).where(
                MembershipRow.user_id == user_id,
                MembershipRow.status == MembershipStatus.ACTIVE.value,
            )
        ).scalars().first()
        if membership is None:
            return None
        squadron_id = membership.squadron_id
        squadron = self._session.get(SquadronRow, squadron_id)
        if squadron is None:
            return None

        memberships = self._session.execute(
            select(MembershipRow).where(
                MembershipRow.squadron_id == squadron_id,
                MembershipRow.status == MembershipStatus.ACTIVE.value,
            )
        ).scalars().all()
        teams = self._session.execute(
            select(TeamRow).where(TeamRow.squadron_id == squadron_id).order_by(TeamRow.name.asc())
        ).scalars().all()
        team_memberships = self._session.execute(
            select(TeamMembershipRow).where(
                TeamMembershipRow.squadron_id == squadron_id,
                TeamMembershipRow.ended_at.is_(None),
            )
        ).scalars().all()
        positions = self._session.execute(
            select(DutyPositionRow)
            .where(DutyPositionRow.squadron_id == squadron_id)
            .order_by(DutyPositionRow.name.asc())
        ).scalars().all()
        assignments = self._session.execute(
            select(DutyPositionAssignmentRow).where(
                DutyPositionAssignmentRow.squadron_id == squadron_id,
                DutyPositionAssignmentRow.ended_at.is_(None),
            )
        ).scalars().all()

        teams_by_user: dict[str, list[str]] = {}
        members_by_team: dict[str, list[str]] = {}
        for team_membership in team_memberships:
            teams_by_user.setdefault(team_membership.user_id, []).append(team_membership.team_id)
            members_by_team.setdefault(team_membership.team_id, []).append(team_membership.user_id)
        positions_by_user: dict[str, list[str]] = {}
        holder_by_position: dict[str, str] = {}
        for assignment in assignments:
            positions_by_user.setdefault(assignment.user_id, []).append(assignment.duty_position_id)
            holder_by_position[assignment.duty_position_id] = assignment.user_id

        roster_members = tuple(
            RosterMember(
                user_id=row.user_id,
                display_name=_display_name(row.user_id),
                role=row.role,
                team_ids=tuple(sorted(teams_by_user.get(row.user_id, []))),
                duty_position_ids=tuple(sorted(positions_by_user.get(row.user_id, []))),
            )
            for row in sorted(memberships, key=lambda r: r.user_id)
        )
        roster_teams = tuple(
            RosterTeam(
                id=row.id,
                name=row.name,
                member_ids=tuple(sorted(members_by_team.get(row.id, []))),
            )
            for row in teams
        )
        roster_positions = tuple(
            RosterDutyPosition(
                id=row.id,
                name=row.name,
                team_id=row.team_id,
                holder_id=holder_by_position.get(row.id),
            )
            for row in positions
        )
        return SquadronRoster(
            squadron_id=squadron.id,
            squadron_name=squadron.name,
            members=roster_members,
            teams=roster_teams,
            duty_positions=roster_positions,
        )

    def save_squadron(self, squadron: Squadron) -> Squadron:
        try:
            self._session.merge(squadron_to_row(squadron))
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save squadron: {exc}") from exc
        return squadron

    def save_membership(self, membership: Membership) -> Membership:
        try:
            self._session.merge(membership_to_row(membership))
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save membership: {exc}") from exc
        return membership

    def save_team(self, team: Team) -> Team:
        try:
            self._session.merge(team_to_row(team))
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save team: {exc}") from exc
        return team

    def save_team_membership(self, membership: TeamMembership, *, squadron_id: str) -> TeamMembership:
        try:
            self._session.merge(team_membership_to_row(membership, squadron_id=squadron_id))
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save team membership: {exc}") from exc
        return membership

    def save_duty_position(self, position: DutyPosition) -> DutyPosition:
        try:
            self._session.merge(duty_position_to_row(position))
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save duty position: {exc}") from exc
        return position

    def save_assignment(self, assignment: DutyPositionAssignment, *, squadron_id: str) -> DutyPositionAssignment:
        # Half-open overlap check across every row of the position, not only open
        # ones, so a closed interval overlapping an open holder is still rejected.
        overlap = select(DutyPositionAssignmentRow.id).where(
            DutyPositionAssignmentRow.squadron_id == squadron_id,
            DutyPositionAssignmentRow.duty_position_id == assignment.duty_position_id,
            DutyPositionAssignmentRow.id != assignment.id,
            or_(
                DutyPositionAssignmentRow.ended_at.is_(None),
                DutyPositionAssignmentRow.ended_at > assignment.started_at,
            ),
        )
        if assignment.ended_at is not None:
            overlap = overlap.where(DutyPositionAssignmentRow.started_at < assignment.ended_at)
        if self._session.execute(overlap).first() is not None:
            raise ConflictError(
                "Duty position already has a holder covering this interval",
                code=OVERLAPPING_ASSIGNMENT,
            )
        try:
            self._session.merge(duty_position_assignment_to_row(assignment, squadron_id=squadron_id))
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to save duty assignment: {exc}") from exc
        return assignment

    def exists_any(self) -> bool:
        return self._session.execute(select(func.count()).select_from(SquadronRow)).scalar_one() > 0

    def clear(self) -> int:
        removed = 0
        try:
            for model in (
                DutyPositionAssignmentRow,
                DutyPositionRow,
                TeamMembershipRow,
                TeamRow,
                MembershipRow,
                SquadronRow,
            ):
                for row in self._session.execute(select(model)).scalars().all():
                    self._session.delete(row)
                    removed += 1
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to clear squadron roster: {exc}") from exc
        return removed


class SqlAlchemyDecisionAuditRepository:
    """Append-only, tenant-scoped decision audit storage.

    There is no update method.  ``append`` is idempotent on ``audit_id`` and
    refuses to overwrite an existing record with different content.
    ``delete_recorded_before`` is the retention control: it removes whole
    expired rows and can never edit one.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def append(self, record: DecisionAuditRecord) -> DecisionAuditRecord:
        existing = self._session.get(DecisionAuditRow, record.audit_id)
        if existing is not None:
            stored = row_to_decision_audit(existing)
            if stored != record:
                raise PersistenceError(
                    "decision audit record id already exists with different content"
                )
            return stored
        try:
            self._session.add(decision_audit_to_row(record))
            self._session.flush()
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to append decision audit record: {exc}") from exc
        return record

    def get_by_id(self, audit_id: str, squadron_id: str) -> DecisionAuditRecord | None:
        stmt = select(DecisionAuditRow).where(
            DecisionAuditRow.audit_id == audit_id,
            DecisionAuditRow.squadron_id == squadron_id,
        )
        row = self._session.execute(stmt).scalar_one_or_none()
        return row_to_decision_audit(row) if row is not None else None

    def list_for_squadron(
        self,
        squadron_id: str,
        *,
        limit: int = 50,
        decision_type: str | None = None,
    ) -> list[DecisionAuditRecord]:
        if limit < 1:
            return []
        stmt = select(DecisionAuditRow).where(DecisionAuditRow.squadron_id == squadron_id)
        if decision_type is not None:
            stmt = stmt.where(DecisionAuditRow.decision_type == decision_type)
        stmt = stmt.order_by(
            DecisionAuditRow.recorded_at.desc(), DecisionAuditRow.audit_id.desc()
        ).limit(limit)
        return [row_to_decision_audit(row) for row in self._session.execute(stmt).scalars().all()]

    def delete_recorded_before(self, squadron_id: str, cutoff: datetime) -> int:
        try:
            result = self._session.execute(
                delete(DecisionAuditRow).where(
                    DecisionAuditRow.squadron_id == squadron_id,
                    DecisionAuditRow.recorded_at < cutoff,
                )
            )
        except SQLAlchemyError as exc:
            raise PersistenceError(f"failed to apply decision audit retention: {exc}") from exc
        return int(cast("CursorResult[tuple[()]]", result).rowcount or 0)
