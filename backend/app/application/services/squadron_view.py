"""Squadron View application service.

Builds a read-only, authorised view of the squadron roster and the tasks each
member is responsible for.  The deterministic urgency rules and the ADR-006
visibility rules stay in the application/domain layers; the router only maps
DTOs to transport schemas.
"""
from __future__ import annotations

from datetime import date

from ...domain.authorization.permissions import Permission
from ...domain.shared.clock import Clock
from ...domain.shared.errors import AuthorizationError, NotFoundError, ValidationError
from ...domain.squadron.enums import MembershipStatus
from ...domain.squadron.roster import RosterMember, SquadronRoster
from ...domain.tasks.entities import Task
from ...domain.tasks.enums import AssigneeKind, TaskStatus, Urgency
from ..dto import TaskDTO
from ..dto.squadron import (
    SquadronDutyPositionDTO,
    SquadronMemberSummaryDTO,
    SquadronMemberTasksDTO,
    SquadronOverviewDTO,
    SquadronTeamSummaryDTO,
)
from ..ports.identity import AuthorizationPort
from ..ports.persistence import DatabaseFactoryPort, TaskVisibilityCriteria
from ._task_view import to_task_dto
from ._task_visibility import visibility_for

_URGENCY_ORDER = {
    Urgency.OVERDUE: 0,
    Urgency.DUE: 1,
    Urgency.WATCH: 2,
    Urgency.UP_NEXT: 3,
    Urgency.NORMAL: 4,
    Urgency.COMPLETED: 5,
}


class SquadronViewService:
    def __init__(
        self,
        database: DatabaseFactoryPort,
        authorizer: AuthorizationPort,
        clock: Clock,
    ) -> None:
        self._database = database
        self._authorizer = authorizer
        self._clock = clock

    # -- authorisation -------------------------------------------------
    def _authorize(self, principal, permissions: tuple[Permission, ...]) -> None:  # noqa: ANN001
        for permission in permissions:
            decision = self._authorizer.authorize(principal, permission)
            if not decision.allowed:
                raise AuthorizationError(decision.reason, code=decision.code)

    @staticmethod
    def _roster(uow, principal) -> SquadronRoster:  # noqa: ANN001
        roster = uow.squadron.get_roster(principal.id)
        if roster is None:
            raise AuthorizationError(
                "No ACTIVE squadron membership was found for this user",
                code="forbidden_membership",
            )
        return roster

    @staticmethod
    def _visibility(roster: SquadronRoster, principal) -> TaskVisibilityCriteria:  # noqa: ANN001
        return visibility_for(roster, principal)

    # -- overview ------------------------------------------------------
    def build_overview(self, principal) -> SquadronOverviewDTO:  # noqa: ANN001
        self._authorize(
            principal,
            (
                Permission.SQUADRON_READ,
                Permission.MEMBERS_READ,
                Permission.TEAMS_READ,
                Permission.DUTY_POSITIONS_READ,
                Permission.TASKS_READ,
            ),
        )
        with self._database.create() as uow:
            roster = self._roster(uow, principal)
            settings = uow.settings.get(principal.id)
            timezone = settings.timezone if settings else principal.timezone
            warning_window = settings.warning_window_days if settings else 3
            today = self._clock.today(timezone)
            tasks = uow.tasks.list_visible_in_squadron(
                self._visibility(roster, principal),
                include_all_statuses=True,
            )
            open_tasks = [task for task in tasks if task.status is TaskStatus.OPEN]
            overdue_tasks = [task for task in open_tasks if self._is_overdue(task, today)]
            unassigned_tasks = [
                task for task in open_tasks if self._is_unassigned(task, roster)
            ]

            members = self._member_summaries(roster, tasks, today)
            teams = self._team_summaries(roster, tasks, today)
            positions = self._position_summaries(roster)
            unassigned_dtos = self._sorted_dtos(
                [self._to_dto(task, uow, today, warning_window) for task in unassigned_tasks]
            )

            return SquadronOverviewDTO(
                squadron_id=roster.squadron_id,
                squadron_name=roster.squadron_name,
                today=today,
                timezone=timezone,
                warning_window_days=warning_window,
                active_member_count=len(roster.members),
                team_count=len(roster.teams),
                open_task_count=len(open_tasks),
                overdue_task_count=len(overdue_tasks),
                unassigned_task_count=len(unassigned_tasks),
                summary=self._summary(
                    open_count=len(open_tasks),
                    overdue_count=len(overdue_tasks),
                    unassigned_count=len(unassigned_tasks),
                    member_count=len(roster.members),
                    team_count=len(roster.teams),
                ),
                members=members,
                teams=teams,
                duty_positions=positions,
                unassigned_tasks=unassigned_dtos,
            )

    # -- member tasks --------------------------------------------------
    def member_tasks(
        self,
        principal,  # noqa: ANN001
        user_id: str,
        *,
        status: str = "open",
        overdue: bool = False,
    ) -> SquadronMemberTasksDTO:
        self._authorize(
            principal,
            (
                Permission.SQUADRON_READ,
                Permission.MEMBERS_READ,
                Permission.TASKS_READ,
            ),
        )
        with self._database.create() as uow:
            roster = self._roster(uow, principal)
            member = roster.member(user_id)
            if member is None:
                raise NotFoundError("Squadron member not found")

            settings = uow.settings.get(principal.id)
            timezone = settings.timezone if settings else principal.timezone
            warning_window = settings.warning_window_days if settings else 3
            today = self._clock.today(timezone)
            visibility = self._visibility(roster, principal)
            status_filter, include_all = self._status_filter(status, overdue=overdue)
            tasks = uow.tasks.list_visible_in_squadron(
                visibility,
                status=status_filter,
                include_all_statuses=include_all,
                associated_user_id=user_id,
                associated_position_ids=member.duty_position_ids,
                due_before=today if overdue else None,
            )
            all_visible = uow.tasks.list_visible_in_squadron(
                visibility, include_all_statuses=True
            )
            dtos = self._sorted_dtos(
                [self._to_dto(task, uow, today, warning_window) for task in tasks]
            )
            return SquadronMemberTasksDTO(
                member=self._member_summary(roster, member, all_visible, today),
                tasks=dtos,
                total=len(dtos),
            )

    # -- summaries -----------------------------------------------------
    def _member_summaries(
        self, roster: SquadronRoster, tasks: list[Task], today: date
    ) -> list[SquadronMemberSummaryDTO]:
        return [
            self._member_summary(roster, member, tasks, today)
            for member in roster.members
        ]

    def _member_summary(
        self,
        roster: SquadronRoster,
        member: RosterMember,
        tasks: list[Task],
        today: date,
    ) -> SquadronMemberSummaryDTO:
        associated = [
            task for task in tasks if self._is_member_task(task, member)
        ]
        open_tasks = [task for task in associated if task.status is TaskStatus.OPEN]
        overdue = [task for task in open_tasks if self._is_overdue(task, today)]
        owned_open = [task for task in open_tasks if task.owner_id == member.user_id]
        assigned_open = [
            task
            for task in open_tasks
            if task.assignee is not None
            and task.assignee.kind is AssigneeKind.USER
            and task.assignee.id == member.user_id
        ]
        team_names: list[str] = []
        for team_id in member.team_ids:
            team = roster.team(team_id)
            if team is not None:
                team_names.append(team.name)
        position_names: list[str] = []
        for position_id in member.duty_position_ids:
            position = roster.position(position_id)
            if position is not None:
                position_names.append(position.name)
        return SquadronMemberSummaryDTO(
            user_id=member.user_id,
            display_name=member.display_name,
            role=member.role,
            membership_status=MembershipStatus.ACTIVE.value,
            team_ids=member.team_ids,
            team_names=tuple(team_names),
            duty_position_ids=member.duty_position_ids,
            duty_position_names=tuple(position_names),
            open_task_count=len(open_tasks),
            overdue_task_count=len(overdue),
            owned_open_task_count=len(owned_open),
            assigned_open_task_count=len(assigned_open),
        )

    def _team_summaries(
        self, roster: SquadronRoster, tasks: list[Task], today: date
    ) -> list[SquadronTeamSummaryDTO]:
        summaries: list[SquadronTeamSummaryDTO] = []
        for team in roster.teams:
            team_tasks = [task for task in tasks if self._is_team_task(task, team.id)]
            open_tasks = [task for task in team_tasks if task.status is TaskStatus.OPEN]
            overdue = [task for task in open_tasks if self._is_overdue(task, today)]
            summaries.append(
                SquadronTeamSummaryDTO(
                    id=team.id,
                    name=team.name,
                    member_count=len(team.member_ids),
                    open_task_count=len(open_tasks),
                    overdue_task_count=len(overdue),
                )
            )
        return summaries

    @staticmethod
    def _position_summaries(roster: SquadronRoster) -> list[SquadronDutyPositionDTO]:
        active_member_ids = {member.user_id for member in roster.members}
        summaries: list[SquadronDutyPositionDTO] = []
        for position in roster.duty_positions:
            holder_id = (
                position.holder_id
                if position.holder_id in active_member_ids
                else None
            )
            holder = roster.member(holder_id) if holder_id else None
            team = roster.team(position.team_id) if position.team_id else None
            summaries.append(
                SquadronDutyPositionDTO(
                    id=position.id,
                    name=position.name,
                    team_id=position.team_id,
                    team_name=team.name if team else None,
                    holder_id=holder_id,
                    holder_display_name=holder.display_name if holder else None,
                    vacant=holder_id is None,
                )
            )
        return summaries

    # -- helpers -------------------------------------------------------
    @staticmethod
    def _is_overdue(task: Task, today: date) -> bool:
        return (
            task.status is TaskStatus.OPEN
            and task.due_date is not None
            and task.due_date < today
        )

    @staticmethod
    def _is_member_task(task: Task, member: RosterMember) -> bool:
        if task.owner_id == member.user_id:
            return True
        if task.assignee is None:
            return False
        if task.assignee.kind is AssigneeKind.USER:
            return task.assignee.id == member.user_id
        if task.assignee.kind is AssigneeKind.DUTY_POSITION:
            return task.assignee.id in member.duty_position_ids
        return False

    @staticmethod
    def _is_team_task(task: Task, team_id: str) -> bool:
        return task.team_id == team_id or (
            task.assignee is not None
            and task.assignee.kind is AssigneeKind.TEAM
            and task.assignee.id == team_id
        )

    @staticmethod
    def _is_unassigned(task: Task, roster: SquadronRoster) -> bool:
        if task.assignee is None:
            return True
        if task.assignee.kind is not AssigneeKind.DUTY_POSITION:
            return False
        position = roster.position(task.assignee.id)
        if position is None:
            return True
        return position.holder_id is None or roster.member(position.holder_id) is None

    @staticmethod
    def _status_filter(status: str, *, overdue: bool) -> tuple[TaskStatus | None, bool]:
        if overdue:
            return TaskStatus.OPEN, False
        normalized = (status or "open").strip().lower()
        if normalized == "open":
            return TaskStatus.OPEN, False
        if normalized == "completed":
            return TaskStatus.COMPLETED, False
        if normalized == "all":
            return None, True
        raise ValidationError(f"Unknown status filter: {status!r}")

    @staticmethod
    def _to_dto(
        task: Task,
        uow,  # noqa: ANN001
        today: date,
        warning_window: int,
    ) -> TaskDTO:
        return to_task_dto(
            uow,
            task,
            owner_id=task.owner_id,
            today=today,
            warning_window=warning_window,
            load_recurrence=False,
        )

    @staticmethod
    def _sorted_dtos(dtos: list[TaskDTO]) -> list[TaskDTO]:
        return sorted(
            dtos,
            key=lambda dto: (
                _URGENCY_ORDER.get(dto.urgency, 9),
                dto.due_date is None,
                dto.due_date or date.max,
                dto.title.casefold(),
            ),
        )

    @staticmethod
    def _summary(
        *,
        open_count: int,
        overdue_count: int,
        unassigned_count: int,
        member_count: int,
        team_count: int,
    ) -> str:
        return (
            f"{open_count} open task(s), {overdue_count} overdue, "
            f"{unassigned_count} unassigned across {member_count} active member(s) "
            f"in {team_count} team(s)."
        )
