"""HTTP integration tests for the Squadron View endpoints."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.application.services.demo_squadron_seed import (
    POS_DUTY_OFFICER,
    SQUADRON_ID,
    TEAM_MX,
    TEAM_OPS,
)
from app.config import Settings
from app.domain.tasks.entities import Task
from app.domain.tasks.enums import TaskScope
from app.domain.tasks.value_objects import Assignee
from tests.doubles import TestAuthProvider as _TestAuthProvider
from tests.doubles import TestMember as _TestMember


@pytest.fixture
def client(tmp_path, monkeypatch):
    settings = Settings(
        database_url=f"sqlite:///{tmp_path}/squadron_view.db",
        operator_id="maverick",
        operator_display_name="Maverick",
        default_timezone="America/New_York",
        seed_on_startup=True,
        fixed_now_utc="2026-03-10T13:00:00",
    )
    import app.config as config_module
    import app.main as main_module

    monkeypatch.setattr(config_module, "get_settings", lambda: settings)
    monkeypatch.setattr(main_module, "get_settings", lambda: settings)

    app = main_module.create_app()
    with TestClient(app) as test_client:
        container = app.state.container
        container.auth_provider = _TestAuthProvider(
            {
                "maverick": _TestMember(
                    user_id="maverick", display_name="Maverick Mitchell",
                    role="squadron_admin", team_id="team-ops",
                ),
                "goose": _TestMember(
                    user_id="goose", display_name="Goose Bradshaw",
                    role="officer", team_id="team-ops",
                ),
                "iceman": _TestMember(
                    user_id="iceman", display_name="Iceman Kazansky",
                    role="team_lead", team_id="team-mx",
                ),
                "viper": _TestMember(
                    user_id="viper", display_name="Viper Metcalf",
                    role="member", team_id="team-ops",
                ),
                "ghost": _TestMember(
                    user_id="ghost", display_name="Ghost", role="member",
                    team_id="team-ops",
                ),
            }
        )
        yield test_client


def _headers(user_id: str) -> dict[str, str]:
    return {_TestAuthProvider.HEADER: user_id}


def test_overview_returns_roster_teams_positions_and_unassigned_work(client) -> None:
    response = client.get("/api/squadron", headers=_headers("maverick"))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["squadron_id"] == SQUADRON_ID
    assert body["active_member_count"] == 14
    assert body["team_count"] == 5
    assert len(body["members"]) == 14
    assert len(body["teams"]) == 5
    assert len(body["duty_positions"]) == 6
    assert body["open_task_count"] > 0
    assert body["unassigned_task_count"] >= 3
    assert len(body["unassigned_tasks"]) == body["unassigned_task_count"]
    safety = next(position for position in body["duty_positions"] if position["name"] == "Safety Officer")
    assert safety["vacant"] is True


def test_member_tasks_are_owner_assignee_or_position_scoped(client) -> None:
    response = client.get(
        "/api/squadron/members/goose/tasks",
        params={"status": "open"},
        headers=_headers("maverick"),
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["member"]["user_id"] == "goose"
    assert body["total"] == len(body["tasks"])
    assert body["total"] >= 1
    position_ids = set(body["member"]["duty_position_ids"])
    for task in body["tasks"]:
        assert task["status"] == "open"
        assignee = task["assignee"]
        assert task["owner_id"] == "goose" or (
            assignee is not None
            and (
                (assignee["kind"] == "user" and assignee["id"] == "goose")
                or (
                    assignee["kind"] == "duty_position"
                    and assignee["id"] in position_ids
                )
            )
        )


def test_member_tasks_include_duty_position_assignment(client) -> None:
    container = client.app.state.container
    task = Task.create(
        id="duty-officer-api-task",
        owner_id="maverick",
        title="Duty officer API task",
        category="Operations",
        now=container.clock.now_utc(),
        scope=TaskScope.SQUADRON,
        squadron_id=SQUADRON_ID,
        team_id=TEAM_OPS,
        assignee=Assignee.duty_position(POS_DUTY_OFFICER),
    )
    with container.database.create() as uow:
        uow.tasks.save(task)
        uow.commit()

    response = client.get(
        "/api/squadron/members/goose/tasks",
        params={"status": "open"},
        headers=_headers("maverick"),
    )

    assert response.status_code == 200, response.text
    assert "duty-officer-api-task" in {task["id"] for task in response.json()["tasks"]}


def test_member_tasks_support_status_and_overdue_filters(client) -> None:
    completed = client.get(
        "/api/squadron/members/goose/tasks",
        params={"status": "completed"},
        headers=_headers("maverick"),
    )
    overdue = client.get(
        "/api/squadron/members/goose/tasks",
        params={"overdue": "true"},
        headers=_headers("maverick"),
    )

    assert completed.status_code == 200
    assert all(task["status"] == "completed" for task in completed.json()["tasks"])
    assert overdue.status_code == 200
    assert all(task["urgency"] == "overdue" for task in overdue.json()["tasks"])


def test_unknown_member_is_404_and_inactive_membership_is_403(client) -> None:
    unknown = client.get(
        "/api/squadron/members/nobody/tasks", headers=_headers("maverick")
    )
    inactive = client.get("/api/squadron", headers=_headers("ghost"))

    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "not_found"
    assert inactive.status_code == 403
    assert inactive.json()["error"]["code"] == "forbidden_membership"


def test_team_scoped_task_is_not_visible_to_another_team(client) -> None:
    container = client.app.state.container
    task = Task.create(
        id="team-mx-secret",
        owner_id="iceman",
        title="Maintenance control task",
        category="Maintenance",
        now=container.clock.now_utc(),
        scope=TaskScope.TEAM,
        squadron_id=SQUADRON_ID,
        team_id=TEAM_MX,
        assignee=Assignee.user("iceman"),
    )
    with container.database.create() as uow:
        uow.tasks.save(task)
        uow.commit()

    as_maverick = client.get(
        "/api/squadron/members/iceman/tasks",
        params={"status": "all"},
        headers=_headers("maverick"),
    )
    as_iceman = client.get(
        "/api/squadron/members/iceman/tasks",
        params={"status": "all"},
        headers=_headers("iceman"),
    )

    assert "team-mx-secret" not in {task["id"] for task in as_maverick.json()["tasks"]}
    assert "team-mx-secret" in {task["id"] for task in as_iceman.json()["tasks"]}


def test_cross_squadron_task_is_not_returned(client) -> None:
    container = client.app.state.container
    task = Task.create(
        id="other-squadron-task",
        owner_id="goose",
        title="Other squadron task",
        category="General",
        now=container.clock.now_utc(),
        scope=TaskScope.SQUADRON,
        squadron_id="other-squadron",
    )
    with container.database.create() as uow:
        uow.tasks.save(task)
        uow.commit()

    response = client.get(
        "/api/squadron/members/goose/tasks",
        params={"status": "all"},
        headers=_headers("goose"),
    )

    assert response.status_code == 200
    assert "other-squadron-task" not in {task["id"] for task in response.json()["tasks"]}


def test_unknown_status_filter_is_400(client) -> None:
    response = client.get(
        "/api/squadron/members/goose/tasks",
        params={"status": "bogus"},
        headers=_headers("maverick"),
    )

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "validation_error"
