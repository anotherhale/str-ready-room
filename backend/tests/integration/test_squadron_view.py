"""Application-service tests for the Squadron View read model."""
from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.adapters.authorization.registry import build_authorizer
from app.adapters.ids import SequentialIdGenerator
from app.application.commands import CreateTaskCommand
from app.application.services.demo_squadron_seed import (
    POS_DUTY_OFFICER,
    POS_SAFETY_OFFICER,
    SQUADRON_ID,
    TEAM_ADMIN,
    TEAM_MX,
    TEAM_OPS,
    seed_roster,
)
from app.application.services.squadron_view import SquadronViewService
from app.application.services.task_service import TaskService
from app.domain.identity.principal import Principal
from app.domain.shared.errors import AuthorizationError, NotFoundError
from app.domain.tasks.entities import Task
from app.domain.tasks.enums import TaskScope
from app.domain.tasks.value_objects import Assignee


@pytest.fixture
def squadron_view(database, clock, principal):
    with database.create() as uow:
        seed_roster(uow, principal, clock.now_utc())
        uow.commit()
    authorizer = build_authorizer(type("S", (), {"authorization_engine": "policy"})())
    return SquadronViewService(database, authorizer, clock), database, clock, principal


def _add_task(
    database,
    clock,
    *,
    task_id: str,
    owner_id: str,
    title: str,
    scope: TaskScope = TaskScope.SQUADRON,
    team_id: str | None = None,
    assignee: Assignee | None = None,
    due_date: date | None = None,
    completed: bool = False,
) -> None:
    now = clock.now_utc()
    task = Task.create(
        id=task_id,
        owner_id=owner_id,
        title=title,
        category="General",
        now=now,
        scope=scope,
        squadron_id=SQUADRON_ID,
        team_id=team_id,
        assignee=assignee,
        due_date=due_date,
    )
    if completed:
        task.complete(now)
    with database.create() as uow:
        uow.tasks.save(task)
        uow.commit()


def _seed_tasks(database, clock) -> None:
    today = date(2026, 3, 10)
    _add_task(
        database, clock, task_id="ops-overdue", owner_id="maverick",
        title="Overdue ops task", team_id=TEAM_OPS,
        assignee=Assignee.user("goose"), due_date=today - timedelta(days=2),
    )
    _add_task(
        database, clock, task_id="ops-open", owner_id="maverick",
        title="Open ops task", team_id=TEAM_OPS,
        assignee=Assignee.user("rooster"), due_date=today + timedelta(days=1),
    )
    _add_task(
        database, clock, task_id="unassigned", owner_id="maverick",
        title="Unassigned admin task", team_id=TEAM_ADMIN,
        due_date=today + timedelta(days=2),
    )
    _add_task(
        database, clock, task_id="vacant", owner_id="maverick",
        title="Vacant safety position task", team_id=TEAM_OPS,
        assignee=Assignee.duty_position(POS_SAFETY_OFFICER),
        due_date=today + timedelta(days=3),
    )
    _add_task(
        database, clock, task_id="mx-team", owner_id="iceman",
        title="Maintenance team task", scope=TaskScope.TEAM, team_id=TEAM_MX,
        assignee=Assignee.user("iceman"), due_date=today + timedelta(days=4),
    )
    _add_task(
        database, clock, task_id="goose-personal", owner_id="goose",
        title="Goose personal task", scope=TaskScope.PERSONAL,
        due_date=today + timedelta(days=5),
    )
    _add_task(
        database, clock, task_id="completed", owner_id="maverick",
        title="Completed ops task", team_id=TEAM_OPS,
        assignee=Assignee.user("goose"), due_date=today - timedelta(days=1),
        completed=True,
    )


def test_overview_reconciles_visible_counts_and_unassigned_work(squadron_view) -> None:
    service, database, clock, maverick = squadron_view
    _seed_tasks(database, clock)

    overview = service.build_overview(maverick)

    assert overview.squadron_id == SQUADRON_ID
    assert overview.active_member_count == 14
    assert overview.team_count == 5
    assert overview.open_task_count == 4
    assert overview.overdue_task_count == 1
    assert overview.unassigned_task_count == 2
    assert {task.id for task in overview.unassigned_tasks} == {"unassigned", "vacant"}
    assert "4 open task(s)" in overview.summary

    goose = next(member for member in overview.members if member.user_id == "goose")
    assert goose.open_task_count == 1
    assert goose.overdue_task_count == 1
    assert goose.assigned_open_task_count == 1

    maverick_summary = next(member for member in overview.members if member.user_id == "maverick")
    assert maverick_summary.owned_open_task_count == 4

    ops = next(team for team in overview.teams if team.id == TEAM_OPS)
    assert ops.open_task_count == 3
    assert ops.overdue_task_count == 1

    safety = next(position for position in overview.duty_positions if position.id == POS_SAFETY_OFFICER)
    assert safety.vacant is True
    assert safety.holder_id is None


def test_team_scoped_work_is_not_widened_to_the_squadron(squadron_view) -> None:
    service, database, clock, maverick = squadron_view
    _seed_tasks(database, clock)
    goose = Principal(
        id="goose", display_name="Goose", timezone="America/New_York",
        roles=frozenset({"officer"}),
    )
    iceman = Principal(
        id="iceman", display_name="Iceman", timezone="America/New_York",
        roles=frozenset({"team_lead"}),
    )

    maverick_overview = service.build_overview(maverick)
    goose_overview = service.build_overview(goose)
    iceman_overview = service.build_overview(iceman)

    assert "mx-team" not in {task.id for task in maverick_overview.unassigned_tasks}
    assert maverick_overview.open_task_count == 4
    assert goose_overview.open_task_count == 5  # own personal task included
    assert iceman_overview.open_task_count == 5  # team-mx task included

    assert service.member_tasks(maverick, "iceman").total == 0
    assert {task.id for task in service.member_tasks(iceman, "iceman").tasks} == {"mx-team"}


def test_member_tasks_include_duty_position_assignments(squadron_view) -> None:
    service, database, clock, maverick = squadron_view
    _add_task(
        database,
        clock,
        task_id="duty-officer-task",
        owner_id="maverick",
        title="Duty officer task",
        team_id=TEAM_OPS,
        assignee=Assignee.duty_position(POS_DUTY_OFFICER),
    )

    result = service.member_tasks(maverick, "goose", status="open")
    overview = service.build_overview(maverick)
    goose = next(member for member in overview.members if member.user_id == "goose")

    assert {task.id for task in result.tasks} == {"duty-officer-task"}
    assert goose.open_task_count == 1


def test_member_tasks_filter_by_status_and_overdue(squadron_view) -> None:
    service, database, clock, maverick = squadron_view
    _seed_tasks(database, clock)

    open_tasks = service.member_tasks(maverick, "goose", status="open")
    completed_tasks = service.member_tasks(maverick, "goose", status="completed")
    overdue_tasks = service.member_tasks(maverick, "goose", overdue=True)

    assert {task.id for task in open_tasks.tasks} == {"ops-overdue"}
    assert {task.id for task in completed_tasks.tasks} == {"completed"}
    assert {task.id for task in overdue_tasks.tasks} == {"ops-overdue"}
    assert open_tasks.member.user_id == "goose"


def test_unknown_member_is_not_found_and_inactive_membership_is_forbidden(squadron_view) -> None:
    service, _database, _clock, maverick = squadron_view
    ghost = Principal(
        id="ghost", display_name="Ghost", timezone="America/New_York",
        roles=frozenset({"member"}),
    )

    with pytest.raises(NotFoundError):
        service.member_tasks(maverick, "nobody")
    with pytest.raises(AuthorizationError) as excinfo:
        service.build_overview(ghost)
    assert excinfo.value.code == "forbidden_membership"


def test_new_task_is_tagged_with_the_squadron_and_appears_for_its_owner(
    squadron_view,
) -> None:
    service, database, clock, maverick = squadron_view
    authorizer = build_authorizer(type("S", (), {"authorization_engine": "policy"})())
    tasks = TaskService(database, authorizer, clock, SequentialIdGenerator())

    created = tasks.create_task(
        maverick, CreateTaskCommand(title="Newly captured task", category="General")
    )

    assert created.squadron_id == SQUADRON_ID
    member_tasks = service.member_tasks(maverick, "maverick", status="open")
    assert created.id in {task.id for task in member_tasks.tasks}
