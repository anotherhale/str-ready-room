from __future__ import annotations

from datetime import datetime
from typing import cast

from sqlalchemy import Table, create_engine, inspect, text
from sqlalchemy.orm import Session

from app.adapters.persistence.sqlalchemy.mappers import (
    duty_position_assignment_to_row,
    duty_position_to_row,
    membership_to_row,
    row_to_duty_position,
    row_to_duty_position_assignment,
    row_to_membership,
    row_to_squadron,
    row_to_team,
    row_to_team_membership,
    squadron_to_row,
    team_membership_to_row,
    team_to_row,
)
from app.adapters.persistence.sqlalchemy.migrations import run_additive_migrations
from app.adapters.persistence.sqlalchemy.models import (
    Base,
    DutyPositionAssignmentRow,
    DutyPositionRow,
    MembershipRow,
    SquadronRow,
    TeamMembershipRow,
    TeamRow,
)
from app.domain.squadron.entities import Membership, Squadron
from app.domain.squadron.enums import MembershipStatus, SquadronRole
from app.domain.squadron.teams import (
    DutyPosition,
    DutyPositionAssignment,
    Team,
    TeamMembership,
)


def test_legacy_schema_expands_without_losing_owner_data() -> None:
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE tasks (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL)"))
        connection.execute(text("INSERT INTO tasks (id, owner_id) VALUES ('task-1', 'operator-1')"))
        connection.execute(text("CREATE INDEX ix_tasks_owner_id ON tasks (owner_id)"))
        connection.execute(text("CREATE INDEX ix_tasks_owner_status ON tasks (owner_id, id)"))
        connection.execute(text("CREATE TABLE operator_settings (owner_id VARCHAR(64) PRIMARY KEY, timezone VARCHAR(64) NOT NULL)"))
        connection.execute(text("INSERT INTO operator_settings (owner_id, timezone) VALUES ('operator-1', 'America/Denver')"))
        connection.execute(text("CREATE TABLE recurrence_rules (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL)"))
        connection.execute(text("CREATE TABLE categories (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL)"))
        connection.execute(text("CREATE TABLE calendar_events (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL)"))
        connection.execute(text("CREATE TABLE email_sources (id VARCHAR(36) PRIMARY KEY, owner_id VARCHAR(64) NOT NULL)"))

    # Expand the existing tables first, then create the new ORM tables/indexes.
    first = run_additive_migrations(engine)
    for model in (SquadronRow, MembershipRow, TeamRow, TeamMembershipRow, DutyPositionRow, DutyPositionAssignmentRow):
        cast(Table, model.__table__).create(engine, checkfirst=True)
    second = run_additive_migrations(engine)

    assert "tasks.squadron_id" in first
    assert "operator_settings.squadron_id" in first
    assert second == []
    assert "squadron_id" in {column["name"] for column in inspect(engine).get_columns("tasks")}
    task_indexes = {index["name"] for index in inspect(engine).get_indexes("tasks")}
    assert {"ix_tasks_owner_id", "ix_tasks_owner_status"} <= task_indexes
    with engine.connect() as connection:
        assert connection.execute(text("SELECT owner_id FROM tasks WHERE id='task-1'")).scalar_one() == "operator-1"
        assert connection.execute(text("SELECT timezone FROM operator_settings WHERE owner_id='operator-1'")).scalar_one() == "America/Denver"
        assert connection.execute(text("SELECT squadron_id FROM tasks WHERE id='task-1'")).scalar_one() is None
        assert connection.execute(text("SELECT COUNT(*) FROM schema_migrations")).scalar_one() == 3
        assert "decision_audit_records" in inspect(engine).get_table_names()


def test_squadron_foundation_entities_round_trip_through_mappers() -> None:
    now = datetime(2026, 12, 3, 12, 0)
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    squadron = Squadron.create(id="squadron-1", name="Ready Room", now=now)
    membership = Membership(
        id="membership-1", squadron_id=squadron.id, user_id="user-1",
        role=SquadronRole.SQUADRON_ADMIN, status=MembershipStatus.ACTIVE,
        created_at=now, updated_at=now, invited_by="user-1",
        invited_at=now, activated_at=now,
    )
    team = Team.create(id="team-1", squadron_id=squadron.id, name="Operations", now=now)
    team_membership = TeamMembership.join(id="tm-1", team_id=team.id, user_id="user-1", now=now)
    position = DutyPosition.create(id="position-1", squadron_id=squadron.id, name="Duty Officer", now=now, team_id=team.id)
    assignment = DutyPositionAssignment(id="assignment-1", duty_position_id=position.id, user_id="user-1", started_at=now)

    with Session(engine) as session:
        session.add_all([
            squadron_to_row(squadron), membership_to_row(membership),
            team_to_row(team), team_membership_to_row(team_membership, squadron_id=squadron.id),
            duty_position_to_row(position), duty_position_assignment_to_row(assignment, squadron_id=squadron.id),
        ])
        session.commit()
        squadron_row = session.get(SquadronRow, "squadron-1")
        membership_row = session.get(MembershipRow, "membership-1")
        team_row = session.get(TeamRow, "team-1")
        team_membership_row = session.get(TeamMembershipRow, "tm-1")
        position_row = session.get(DutyPositionRow, "position-1")
        assignment_row = session.get(DutyPositionAssignmentRow, "assignment-1")
        assert squadron_row is not None
        assert membership_row is not None
        assert team_row is not None
        assert team_membership_row is not None
        assert position_row is not None
        assert assignment_row is not None
        assert row_to_squadron(squadron_row) == squadron
        assert row_to_membership(membership_row) == membership
        assert row_to_team(team_row) == team
        assert row_to_team_membership(team_membership_row) == team_membership
        assert row_to_duty_position(position_row) == position
        assert row_to_duty_position_assignment(assignment_row) == assignment
