"""Repository-level integration tests for the squadron foundation (P1-06 / #21).

These exercise ``SqlAlchemySquadronRepository`` against a real temporary SQLite
database: entity round-trip through the repository, squadron-bounded reads,
transaction ownership, and the duplicate-membership constraint.  Duty-position
overlap remains a domain invariant (``DutyPosition.assign``); the repository
persists only what the aggregate produced.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.adapters.persistence.sqlalchemy.models import (
    Base,
    MembershipRow,
    SquadronRow,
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
    repository.save_membership(
        _membership("m-admin", squadron.id, "admin-1", SquadronRole.SQUADRON_ADMIN)
    )
    repository.save_membership(_membership("m-member", squadron.id, "user-1"))
    team = Team.create(
        id="team-1", squadron_id=squadron.id, name="Operations", now=NOW
    )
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


def test_roster_is_bounded_to_the_callers_squadron(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        for squadron_id, name, user_id, team_id in (
            ("squadron-a", "Alpha", "user-a", "team-a"),
            ("squadron-b", "Bravo", "user-b", "team-b"),
        ):
            repository.save_squadron(_squadron(squadron_id, name))
            repository.save_membership(_membership(f"m-{user_id}", squadron_id, user_id))
            repository.save_team(
                Team.create(id=team_id, squadron_id=squadron_id, name=f"{name} Ops", now=NOW)
            )
            repository.save_team_membership(
                TeamMembership.join(
                    id=f"tm-{user_id}", team_id=team_id, user_id=user_id, now=NOW
                ),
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


def test_repository_methods_never_commit(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        repository.save_squadron(_squadron())
        repository.save_membership(_membership("m-1", "squadron-1", "user-1"))

        # The rows are flushed for the unit of work to read, but not committed.
        assert session.get(SquadronRow, "squadron-1") is not None
        assert session.get(MembershipRow, "m-1") is not None
        session.rollback()

    with Session(engine) as observer:
        assert observer.get(SquadronRow, "squadron-1") is None
        assert observer.get(MembershipRow, "m-1") is None

    with Session(engine) as session:
        SqlAlchemySquadronRepository(session).save_squadron(_squadron())
        session.commit()

    with Session(engine) as observer:
        assert observer.get(SquadronRow, "squadron-1") is not None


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


def test_overlapping_duty_assignment_is_detected_by_the_aggregate(
    engine: Engine,
) -> None:
    with Session(engine) as session:
        repository = SqlAlchemySquadronRepository(session)
        repository.save_squadron(_squadron())
        repository.save_membership(_membership("m-1", "squadron-1", "user-1"))
        position = DutyPosition.create(
            id="position-1", squadron_id="squadron-1", name="Duty Officer", now=NOW
        )
        first = position.assign(id="assignment-1", user_id="user-1", now=NOW)
        repository.save_duty_position(position)
        repository.save_assignment(first, squadron_id="squadron-1")
        session.commit()

        with pytest.raises(ConflictError):
            position.assign(id="assignment-2", user_id="user-2", now=NOW)

        roster = repository.get_roster("user-1")

    assert roster is not None
    roster_position = roster.position("position-1")
    assert roster_position is not None
    assert roster_position.holder_id == "user-1"
