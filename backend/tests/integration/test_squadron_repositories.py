"""Repository-level integration tests for the squadron foundation (P1-06 / #21).

These exercise ``SqlAlchemySquadronRepository`` and the ``DatabasePort`` unit of
work against a real temporary SQLite database: entity round-trip through the
repository, squadron-bounded reads, transaction ownership, the duplicate
membership constraint, and the single-holder rule at both layers.  The
aggregate rejects an overlapping assignment, the repository rejects any
interval overlap before writing, and the partial unique index on open holders
stops a second open row that bypasses the repository.  The persistence-layer gap
described in #204 is closed by this suite.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.adapters.persistence.sqlalchemy.database import SqlAlchemyDatabaseFactory
from app.adapters.persistence.sqlalchemy.mappers import (
    row_to_duty_position,
    row_to_duty_position_assignment,
    row_to_membership,
    row_to_squadron,
    row_to_team,
    row_to_team_membership,
)
from app.adapters.persistence.sqlalchemy.models import (
    Base,
    DutyPositionAssignmentRow,
    DutyPositionRow,
    MembershipRow,
    SquadronRow,
    TeamMembershipRow,
    TeamRow,
)
from app.adapters.persistence.sqlalchemy.repositories import (
    SqlAlchemySquadronRepository,
)
from app.application.ports.persistence import PersistenceError
from app.domain.shared.errors import ConflictError
from app.domain.squadron.entities import Membership, Squadron
from app.domain.squadron.enums import MembershipStatus, SquadronRole
from app.domain.squadron.teams import (
    DutyPosition,
    DutyPositionAssignment,
    Team,
    TeamMembership,
)

NOW = datetime(2026, 12, 9, 12, 0)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = create_engine(f"sqlite:///{tmp_path / 'squadron.db'}")
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def _squadron(squadron_id: str = "squadron-1", name: str = "Ready Room") -> Squadron:
    return Squadron.create(id=squadron_id, name=name, now=NOW)


def _membership(
    membership_id: str,
    squadron_id: str,
    user_id: str,
    role: SquadronRole = SquadronRole.MEMBER,
    status: MembershipStatus = MembershipStatus.ACTIVE,
) -> Membership:
    return Membership(
        id=membership_id,
        squadron_id=squadron_id,
        user_id=user_id,
        role=role,
        status=status,
        created_at=NOW,
        updated_at=NOW,
        invited_by="admin-1",
        invited_at=NOW,
        activated_at=NOW if status is MembershipStatus.ACTIVE else None,
    )


def _seed_roster(repository: SqlAlchemySquadronRepository) -> None:
    squadron = _squadron()
    repository.save_squadron(squadron)
    repository.save_membership(_membership("m-admin", squadron.id, "admin-1", SquadronRole.SQUADRON_ADMIN))
    repository.save_membership(_membership("m-member", squadron.id, "user-1"))
    team = Team.create(id="team-1", squadron_id=squadron.id, name="Operations", now=NOW)
    repository.save_team(team)
    repository.save_team_membership(
        TeamMembership.join(id="tm-1", team_id=team.id, user_id="user-1", now=NOW),
        squadron_id=squadron.id,
    )
    position = DutyPosition.create(
        id="position-1",
        squadron_id=squadron.id,
        name="Duty Officer",
        now=NOW,
        team_id=team.id,
    )
    repository.save_duty_position(position)
    repository.save_assignment(
        DutyPositionAssignment(
            id="assignment-1",
            duty_position_id=position.id,
            user_id="user-1",
            started_at=NOW,
        ),
        squadron_id=squadron.id,
    )


def test_every_foundation_entity_round_trips_through_the_repository(
    engine: Engine,
) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        _seed_roster(repository)
        session.commit()

        roster = repository.get_roster("user-1")

    assert roster is not None
    assert roster.squadron_id == "squadron-1"
    assert roster.squadron_name == "Ready Room"

    member = roster.member("user-1")
    assert member is not None
    assert member.role == SquadronRole.MEMBER.value
    assert member.team_ids == ("team-1",)
    assert member.duty_position_ids == ("position-1",)
    assert member.display_name == "User 1"

    team = roster.team("team-1")
    assert team is not None
    assert team.name == "Operations"
    assert team.member_ids == ("user-1",)

    position = roster.position("position-1")
    assert position is not None
    assert position.name == "Duty Officer"
    assert position.team_id == "team-1"
    assert position.holder_id == "user-1"


def test_saved_rows_map_back_to_the_original_entities(engine: Engine) -> None:
    squadron = _squadron()
    membership = _membership("m-1", squadron.id, "user-1")
    team = Team.create(
        id="team-1",
        squadron_id=squadron.id,
        name="Operations",
        now=NOW,
        description="Ops desk",
    )
    team_membership = TeamMembership.join(id="tm-1", team_id=team.id, user_id="user-1", now=NOW)
    position = DutyPosition.create(
        id="position-1",
        squadron_id=squadron.id,
        name="Duty Officer",
        now=NOW,
        team_id=team.id,
    )
    assignment = DutyPositionAssignment(
        id="assignment-1",
        duty_position_id=position.id,
        user_id="user-1",
        started_at=NOW,
    )

    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        repository.save_squadron(squadron)
        repository.save_membership(membership)
        repository.save_team(team)
        repository.save_team_membership(team_membership, squadron_id=squadron.id)
        repository.save_duty_position(position)
        repository.save_assignment(assignment, squadron_id=squadron.id)
        session.commit()

    with Session(engine) as session:
        assert row_to_squadron(session.get_one(SquadronRow, squadron.id)) == squadron
        assert row_to_membership(session.get_one(MembershipRow, membership.id)) == membership
        assert row_to_team(session.get_one(TeamRow, team.id)) == team
        assert row_to_team_membership(session.get_one(TeamMembershipRow, team_membership.id)) == team_membership
        assert row_to_duty_position(session.get_one(DutyPositionRow, position.id)) == position
        assert row_to_duty_position_assignment(session.get_one(DutyPositionAssignmentRow, assignment.id)) == assignment


def test_roster_is_bounded_to_the_callers_squadron(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        for squadron_id, name, user_id, team_id in (
            ("squadron-a", "Alpha", "user-a", "team-a"),
            ("squadron-b", "Bravo", "user-b", "team-b"),
        ):
            repository.save_squadron(_squadron(squadron_id, name))
            repository.save_membership(_membership(f"m-{user_id}", squadron_id, user_id))
            repository.save_team(Team.create(id=team_id, squadron_id=squadron_id, name=f"{name} Ops", now=NOW))
            repository.save_team_membership(
                TeamMembership.join(id=f"tm-{user_id}", team_id=team_id, user_id=user_id, now=NOW),
                squadron_id=squadron_id,
            )
        repository.save_membership(
            _membership(
                "m-suspended",
                "squadron-a",
                "user-suspended",
                status=MembershipStatus.SUSPENDED,
            )
        )
        session.commit()

        roster_a = repository.get_roster("user-a")
        roster_b = repository.get_roster("user-b")
        suspended = repository.get_roster("user-suspended")
        unknown = repository.get_roster("user-unknown")

    assert roster_a is not None
    assert roster_a.squadron_id == "squadron-a"
    assert {member.user_id for member in roster_a.members} == {"user-a"}
    assert {team.id for team in roster_a.teams} == {"team-a"}

    assert roster_b is not None
    assert roster_b.squadron_id == "squadron-b"
    assert {member.user_id for member in roster_b.members} == {"user-b"}
    assert {team.id for team in roster_b.teams} == {"team-b"}

    assert suspended is None
    assert unknown is None


def test_roster_does_not_leak_cross_squadron_duty_positions(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        for squadron_id, user_id, position_id, assignment_id in (
            ("squadron-a", "user-a", "position-a", "assignment-a"),
            ("squadron-b", "user-b", "position-b", "assignment-b"),
        ):
            repository.save_squadron(_squadron(squadron_id, squadron_id.title()))
            repository.save_membership(_membership(f"m-{user_id}", squadron_id, user_id))
            repository.save_duty_position(
                DutyPosition.create(id=position_id, squadron_id=squadron_id, name="Duty Officer", now=NOW)
            )
            repository.save_assignment(
                DutyPositionAssignment(
                    id=assignment_id,
                    duty_position_id=position_id,
                    user_id=user_id,
                    started_at=NOW,
                ),
                squadron_id=squadron_id,
            )
        session.commit()

        roster_a = repository.get_roster("user-a")
        roster_b = repository.get_roster("user-b")

    assert roster_a is not None
    assert [position.id for position in roster_a.duty_positions] == ["position-a"]
    position_a = roster_a.position("position-a")
    assert position_a is not None
    assert position_a.holder_id == "user-a"
    member_a = roster_a.member("user-a")
    assert member_a is not None
    assert member_a.duty_position_ids == ("position-a",)

    assert roster_b is not None
    assert [position.id for position in roster_b.duty_positions] == ["position-b"]
    position_b = roster_b.position("position-b")
    assert position_b is not None
    assert position_b.holder_id == "user-b"
    member_b = roster_b.member("user-b")
    assert member_b is not None
    assert member_b.duty_position_ids == ("position-b",)


def test_roster_scoping_drops_foreign_squadron_assignments_and_team_memberships(
    engine: Engine,
) -> None:
    """A cross-squadron row for a user must not leak into their roster.

    The assignment and team-membership reads in ``get_roster`` are scoped by
    ``squadron_id``.  Seed two squadrons, then plant foreign rows that record
    ``user-a`` (a member of squadron-a only) into squadron-b's team and duty
    position.  Because ``user-a`` is only a member of squadron-a, their roster
    resolves unambiguously to squadron-a; an unscoped assignment or
    team-membership query would surface the squadron-b rows here.
    """
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        for squadron_id, name, user_id, team_id, position_id in (
            ("squadron-a", "Alpha", "user-a", "team-a", "position-a"),
            ("squadron-b", "Bravo", "user-b", "team-b", "position-b"),
        ):
            repository.save_squadron(_squadron(squadron_id, name))
            repository.save_membership(_membership(f"m-{user_id}", squadron_id, user_id))
            repository.save_team(Team.create(id=team_id, squadron_id=squadron_id, name=f"{name} Ops", now=NOW))
            repository.save_duty_position(
                DutyPosition.create(id=position_id, squadron_id=squadron_id, name="Duty Officer", now=NOW)
            )
            repository.save_team_membership(
                TeamMembership.join(id=f"tm-{user_id}", team_id=team_id, user_id=user_id, now=NOW),
                squadron_id=squadron_id,
            )
            repository.save_assignment(
                DutyPositionAssignment(
                    id=f"assignment-{user_id}",
                    duty_position_id=position_id,
                    user_id=user_id,
                    started_at=NOW,
                ),
                squadron_id=squadron_id,
            )
        # Foreign rows: user-a is a member of squadron-a only, but is recorded
        # into squadron-b's team and position.  The single-holder invariant
        # forbids a second open holder on position-b, so hand the position over
        # first; the foreign row is still open and must not leak into user-a.
        repository.save_team_membership(
            TeamMembership.join(id="tm-foreign", team_id="team-b", user_id="user-a", now=NOW),
            squadron_id="squadron-b",
        )
        handover = NOW + timedelta(hours=1)
        repository.save_assignment(
            DutyPositionAssignment(
                id="assignment-user-b",
                duty_position_id="position-b",
                user_id="user-b",
                started_at=NOW,
                ended_at=handover,
            ),
            squadron_id="squadron-b",
        )
        repository.save_assignment(
            DutyPositionAssignment(
                id="assignment-foreign",
                duty_position_id="position-b",
                user_id="user-a",
                started_at=handover,
            ),
            squadron_id="squadron-b",
        )
        session.commit()

        roster_a = repository.get_roster("user-a")

    assert roster_a is not None
    assert roster_a.squadron_id == "squadron-a"
    member_a = roster_a.member("user-a")
    assert member_a is not None
    # The squadron-b rows must not leak into user-a's squadron-a projection.
    assert member_a.team_ids == ("team-a",)
    assert member_a.duty_position_ids == ("position-a",)
    assert {team.id for team in roster_a.teams} == {"team-a"}
    assert [position.id for position in roster_a.duty_positions] == ["position-a"]


def test_repository_methods_never_commit(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        squadron = _squadron()
        membership = _membership("m-1", squadron.id, "user-1")
        team = Team.create(id="team-1", squadron_id=squadron.id, name="Operations", now=NOW)
        team_membership = TeamMembership.join(id="tm-1", team_id=team.id, user_id="user-1", now=NOW)
        position = DutyPosition.create(id="position-1", squadron_id=squadron.id, name="Duty Officer", now=NOW)
        assignment = DutyPositionAssignment(
            id="assignment-1",
            duty_position_id=position.id,
            user_id="user-1",
            started_at=NOW,
        )

        repository.save_squadron(squadron)
        repository.save_membership(membership)
        repository.save_team(team)
        repository.save_team_membership(team_membership, squadron_id=squadron.id)
        repository.save_duty_position(position)
        repository.save_assignment(assignment, squadron_id=squadron.id)

        # Flushed for the unit of work to read, but never committed.
        for model, identifier in (
            (SquadronRow, squadron.id),
            (MembershipRow, membership.id),
            (TeamRow, team.id),
            (TeamMembershipRow, team_membership.id),
            (DutyPositionRow, position.id),
            (DutyPositionAssignmentRow, assignment.id),
        ):
            assert session.get(model, identifier) is not None
        session.rollback()

    with Session(engine) as observer:
        for model, identifier in (
            (SquadronRow, "squadron-1"),
            (MembershipRow, "m-1"),
            (TeamRow, "team-1"),
            (TeamMembershipRow, "tm-1"),
            (DutyPositionRow, "position-1"),
            (DutyPositionAssignmentRow, "assignment-1"),
        ):
            assert observer.get(model, identifier) is None

    with Session(engine) as session:
        SqlAlchemySquadronRepository(session).save_squadron(_squadron())
        session.commit()

    with Session(engine) as observer:
        assert observer.get(SquadronRow, "squadron-1") is not None


def test_unit_of_work_exposes_the_squadron_repository_and_owns_the_transaction(
    tmp_path: Path,
) -> None:
    factory = SqlAlchemyDatabaseFactory(f"sqlite:///{tmp_path / 'unit-of-work.db'}")
    factory.init_schema()
    try:
        with factory.create() as unit_of_work:
            assert isinstance(unit_of_work.squadron, SqlAlchemySquadronRepository)
            unit_of_work.squadron.save_squadron(_squadron())
            unit_of_work.squadron.save_membership(_membership("m-1", "squadron-1", "user-1"))
            unit_of_work.commit()

        with factory.create() as unit_of_work:
            roster = unit_of_work.squadron.get_roster("user-1")
            assert roster is not None
            assert roster.squadron_name == "Ready Room"

        # A unit of work that exits without committing leaves no rows behind.
        with factory.create() as unit_of_work:
            unit_of_work.squadron.save_squadron(_squadron("squadron-2", "Second"))
        with Session(factory.engine) as observer:
            assert observer.get(SquadronRow, "squadron-2") is None

        # Repositories are bound to an open unit of work, not to the factory.
        unopened = factory.create()
        with pytest.raises(PersistenceError):
            _ = unopened.squadron
    finally:
        factory.engine.dispose()


def test_duplicate_membership_is_rejected_by_the_unique_constraint(
    engine: Engine,
) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        repository.save_squadron(_squadron())
        repository.save_membership(_membership("m-1", "squadron-1", "user-1"))
        session.commit()

        with pytest.raises(PersistenceError):
            repository.save_membership(_membership("m-2", "squadron-1", "user-1"))
        session.rollback()

        memberships = session.query(MembershipRow).filter_by(user_id="user-1").all()
        assert [row.id for row in memberships] == ["m-1"]


def test_repository_rejects_overlapping_open_assignment(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        repository.save_squadron(_squadron())
        position = DutyPosition.create(id="position-1", squadron_id="squadron-1", name="Duty Officer", now=NOW)
        first = position.assign(id="assignment-1", user_id="user-1", now=NOW)
        repository.save_duty_position(position)
        repository.save_assignment(first, squadron_id="squadron-1")
        session.commit()

        # The aggregate keeps rejecting the overlap...
        with pytest.raises(ConflictError):
            position.assign(id="assignment-2", user_id="user-2", now=NOW)

        # ...and the repository now rejects it even when called directly.
        with pytest.raises(ConflictError) as excinfo:
            repository.save_assignment(
                DutyPositionAssignment(
                    id="assignment-2",
                    duty_position_id="position-1",
                    user_id="user-2",
                    started_at=NOW,
                ),
                squadron_id="squadron-1",
            )
        assert excinfo.value.code == "overlapping_duty_assignment"
        session.rollback()

        stored = session.query(DutyPositionAssignmentRow).filter_by(duty_position_id="position-1").all()

    assert [(row.id, row.user_id) for row in stored] == [("assignment-1", "user-1")]


def test_repository_rejects_a_closed_assignment_overlapping_an_open_holder(
    engine: Engine,
) -> None:
    ended_at = datetime(2026, 12, 9, 13, 0)
    new_start = datetime(2026, 12, 9, 12, 30)
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        repository.save_squadron(_squadron())
        position = DutyPosition.create(id="position-1", squadron_id="squadron-1", name="Duty Officer", now=NOW)
        repository.save_duty_position(position)
        repository.save_assignment(
            DutyPositionAssignment(
                id="assignment-1",
                duty_position_id="position-1",
                user_id="user-1",
                started_at=NOW,
                ended_at=ended_at,
            ),
            squadron_id="squadron-1",
        )
        session.commit()

        # The partial unique index only sees open rows, so this interval overlap
        # must be caught by the repository pre-check.
        with pytest.raises(ConflictError) as excinfo:
            repository.save_assignment(
                DutyPositionAssignment(
                    id="assignment-2",
                    duty_position_id="position-1",
                    user_id="user-2",
                    started_at=new_start,
                ),
                squadron_id="squadron-1",
            )
        assert excinfo.value.code == "overlapping_duty_assignment"
        session.rollback()

        stored = session.query(DutyPositionAssignmentRow).filter_by(duty_position_id="position-1").all()

    assert [row.id for row in stored] == ["assignment-1"]


def test_database_rejects_a_second_open_holder_without_the_repository_check(
    engine: Engine,
) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        repository.save_squadron(_squadron())
        position = DutyPosition.create(id="position-1", squadron_id="squadron-1", name="Duty Officer", now=NOW)
        repository.save_duty_position(position)
        session.commit()

        session.add(
            DutyPositionAssignmentRow(
                squadron_id="squadron-1",
                id="assignment-1",
                duty_position_id="position-1",
                user_id="user-1",
                started_at=NOW,
                ended_at=None,
            )
        )
        session.commit()

        session.add(
            DutyPositionAssignmentRow(
                squadron_id="squadron-1",
                id="assignment-2",
                duty_position_id="position-1",
                user_id="user-2",
                started_at=NOW,
                ended_at=None,
            )
        )
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()

        stored = session.query(DutyPositionAssignmentRow).filter_by(duty_position_id="position-1").all()

    assert [row.id for row in stored] == ["assignment-1"]


def test_sequential_reassignment_after_ending_succeeds(engine: Engine) -> None:
    handover = datetime(2026, 12, 9, 14, 0)
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        repository.save_squadron(_squadron())
        repository.save_membership(_membership("m-1", "squadron-1", "user-1"))
        repository.save_membership(_membership("m-2", "squadron-1", "user-2"))
        position = DutyPosition.create(id="position-1", squadron_id="squadron-1", name="Duty Officer", now=NOW)
        first = position.assign(id="assignment-1", user_id="user-1", now=NOW)
        repository.save_duty_position(position)
        repository.save_assignment(first, squadron_id="squadron-1")
        session.commit()

        position.end_assignment(now=handover)
        repository.save_assignment(first, squadron_id="squadron-1")
        second = position.assign(id="assignment-2", user_id="user-2", now=handover)
        repository.save_assignment(second, squadron_id="squadron-1")
        session.commit()

        stored = session.query(DutyPositionAssignmentRow).filter_by(duty_position_id="position-1").all()
        roster = repository.get_roster("user-1")

    assert [row.id for row in stored] == ["assignment-1", "assignment-2"]
    assert roster is not None
    roster_position = roster.position("position-1")
    assert roster_position is not None
    assert roster_position.holder_id == "user-2"
