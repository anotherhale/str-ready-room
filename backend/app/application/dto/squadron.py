"""Application DTOs for the Squadron View read model.

These are projections assembled from the existing squadron roster and scoped
task queries.  They are transport-neutral; the API adapter maps them to Pydantic
response schemas.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from . import TaskDTO


@dataclass(frozen=True)
class SquadronMemberSummaryDTO:
    user_id: str
    display_name: str
    role: str
    membership_status: str
    team_ids: tuple[str, ...] = ()
    team_names: tuple[str, ...] = ()
    duty_position_ids: tuple[str, ...] = ()
    duty_position_names: tuple[str, ...] = ()
    open_task_count: int = 0
    overdue_task_count: int = 0
    owned_open_task_count: int = 0
    assigned_open_task_count: int = 0


@dataclass(frozen=True)
class SquadronTeamSummaryDTO:
    id: str
    name: str
    member_count: int
    open_task_count: int
    overdue_task_count: int


@dataclass(frozen=True)
class SquadronDutyPositionDTO:
    id: str
    name: str
    team_id: str | None
    team_name: str | None
    holder_id: str | None
    holder_display_name: str | None
    vacant: bool


@dataclass(frozen=True)
class SquadronOverviewDTO:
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
    members: list[SquadronMemberSummaryDTO] = field(default_factory=list)
    teams: list[SquadronTeamSummaryDTO] = field(default_factory=list)
    duty_positions: list[SquadronDutyPositionDTO] = field(default_factory=list)
    unassigned_tasks: list[TaskDTO] = field(default_factory=list)


@dataclass(frozen=True)
class SquadronMemberTasksDTO:
    member: SquadronMemberSummaryDTO
    tasks: list[TaskDTO] = field(default_factory=list)
    total: int = 0
