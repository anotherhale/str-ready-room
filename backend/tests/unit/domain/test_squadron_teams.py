"""Teams and duty-position tests (pure domain, no database)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

from app.domain.shared.errors import ConflictError, ValidationError
from app.domain.squadron import (
    INVALID_ASSIGNMENT,
    NO_ACTIVE_ASSIGNMENT,
    OVERLAPPING_ASSIGNMENT,
    DutyPosition,
    Team,
    TeamMembership,
)

NOW = datetime(2026, 3, 10, 9, 0, 0)
LATER = NOW + timedelta(hours=8)
EARLIER = NOW - timedelta(days=1)


def make_team(**overrides: Any) -> Team:
    base: dict[str, Any] = {
        "id": "team-1",
        "squadron_id": "sq-1",
        "name": "Operations",
        "now": NOW,
    }
    base.update(overrides)
    return Team.create(**base)


def make_position(**overrides: Any) -> DutyPosition:
    base: dict[str, Any] = {
        "id": "duty-1",
        "squadron_id": "sq-1",
        "name": "Duty Officer",
        "now": NOW,
    }
    base.update(overrides)
    return DutyPosition.create(**base)


# -- Team -----------------------------------------------------------------


def test_team_create_normalizes_name_and_sets_timestamps():
    team = make_team(name="  Operations   Flight ")
    assert team.name == "Operations Flight"
    assert team.created_at == NOW
    assert team.updated_at == NOW


def test_team_requires_id_squadron_and_name():
    with pytest.raises(ValidationError):
        make_team(id="")
    with pytest.raises(ValidationError):
        make_team(squadron_id="")
    with pytest.raises(ValidationError):
        make_team(name="   ")


def test_team_rename_updates_timestamp_and_ignores_unchanged_name():
    team = make_team(name="Operations")
    team.rename("Operations", LATER)
    assert team.updated_at == NOW
    team.rename("Logistics", LATER)
    assert team.name == "Logistics"
    assert team.updated_at == LATER


# -- TeamMembership -------------------------------------------------------


def test_team_membership_join_is_active_and_covers_from_start():
    membership = TeamMembership.join(
        id="tm-1", team_id="team-1", user_id="u1", now=NOW
    )
    assert membership.is_active
    assert membership.covers(NOW)
    assert membership.covers(LATER)


def test_team_membership_end_closes_the_interval():
    membership = TeamMembership.join(
        id="tm-1", team_id="team-1", user_id="u1", now=NOW
    )
    membership.end(LATER)
    assert not membership.is_active
    assert membership.ended_at == LATER
    assert membership.covers(NOW)
    assert not membership.covers(LATER)


def test_team_membership_cannot_end_twice_or_before_start():
    membership = TeamMembership.join(
        id="tm-1", team_id="team-1", user_id="u1", now=NOW
    )
    membership.end(LATER)
    with pytest.raises(ConflictError) as exc:
        membership.end(LATER)
    assert exc.value.code == INVALID_ASSIGNMENT

    fresh = TeamMembership.join(id="tm-2", team_id="team-1", user_id="u2", now=NOW)
    with pytest.raises(ValidationError) as validation_exc:
        fresh.end(EARLIER)
    assert validation_exc.value.code == INVALID_ASSIGNMENT


def test_team_membership_requires_ids():
    with pytest.raises(ValidationError):
        TeamMembership.join(id="", team_id="team-1", user_id="u1", now=NOW)
    with pytest.raises(ValidationError):
        TeamMembership.join(id="tm-1", team_id="", user_id="u1", now=NOW)
    with pytest.raises(ValidationError):
        TeamMembership.join(id="tm-1", team_id="team-1", user_id="", now=NOW)


# -- DutyPosition ---------------------------------------------------------


def test_duty_position_create_requires_fields_and_normalizes_name():
    position = make_position(name="  Duty   Officer ")
    assert position.name == "Duty Officer"
    with pytest.raises(ValidationError):
        make_position(id="")
    with pytest.raises(ValidationError):
        make_position(squadron_id="")
    with pytest.raises(ValidationError):
        make_position(name=" ")


def test_assign_makes_the_holder_current():
    position = make_position()
    position.assign(id="a1", user_id="u1", now=NOW)
    assert position.current_holder(NOW) == "u1"
    assert not position.is_vacant(NOW)


def test_vacant_position_has_no_holder():
    position = make_position()
    assert position.current_holder(NOW) is None
    assert position.is_vacant(NOW)


def test_seamless_handover_keeps_one_holder_per_instant():
    position = make_position()
    position.assign(id="a1", user_id="u1", now=NOW)
    position.end_assignment(now=LATER)
    position.assign(id="a2", user_id="u2", now=LATER, started_at=LATER)

    assert position.current_holder(NOW) == "u1"
    assert position.current_holder(LATER) == "u2"
    assert position.current_holder(LATER + timedelta(minutes=1)) == "u2"


def test_past_instant_lookup_returns_the_historical_holder():
    position = make_position()
    position.assign(
        id="a1", user_id="u1", now=NOW, started_at=NOW, ended_at=LATER
    )
    position.assign(id="a2", user_id="u2", now=LATER, started_at=LATER)

    past = NOW + timedelta(hours=1)
    assert position.current_holder(past) == "u1"
    assert position.current_holder(NOW - timedelta(minutes=1)) is None


def test_holder_history_is_ordered_and_includes_ended_assignments():
    position = make_position()
    position.assign(
        id="a2", user_id="u2", now=LATER, started_at=LATER
    )
    position.assign(
        id="a1", user_id="u1", now=NOW, started_at=NOW, ended_at=LATER
    )
    history = position.holder_history()
    assert [assignment.user_id for assignment in history] == ["u1", "u2"]


def test_overlapping_assignment_is_rejected():
    position = make_position()
    position.assign(
        id="a1", user_id="u1", now=NOW, started_at=NOW, ended_at=LATER
    )
    with pytest.raises(ConflictError) as exc:
        position.assign(
            id="a2",
            user_id="u2",
            now=NOW,
            started_at=NOW + timedelta(hours=1),
            ended_at=LATER + timedelta(hours=1),
        )
    assert exc.value.code == OVERLAPPING_ASSIGNMENT
    assert len(position.assignments) == 1


def test_open_ended_assignment_blocks_any_later_assignment():
    position = make_position()
    position.assign(id="a1", user_id="u1", now=NOW)
    with pytest.raises(ConflictError) as exc:
        position.assign(
            id="a2", user_id="u2", now=NOW, started_at=LATER
        )
    assert exc.value.code == OVERLAPPING_ASSIGNMENT


def test_assignment_must_end_after_it_starts():
    position = make_position()
    with pytest.raises(ValidationError) as exc:
        position.assign(
            id="a1", user_id="u1", now=NOW, started_at=LATER, ended_at=NOW
        )
    assert exc.value.code == INVALID_ASSIGNMENT


def test_end_assignment_requires_an_open_assignment():
    position = make_position()
    with pytest.raises(ConflictError) as exc:
        position.end_assignment(now=NOW)
    assert exc.value.code == NO_ACTIVE_ASSIGNMENT


def test_end_assignment_can_target_a_specific_holder():
    position = make_position()
    position.assign(
        id="a1", user_id="u1", now=NOW, started_at=NOW, ended_at=LATER
    )
    position.assign(id="a2", user_id="u2", now=LATER, started_at=LATER)
    ended = position.end_assignment(now=LATER + timedelta(hours=1), user_id="u2")
    assert ended.user_id == "u2"
    assert not ended.is_open
    assert position.current_holder(LATER + timedelta(hours=2)) is None


def test_rename_updates_timestamp_and_ignores_unchanged_name():
    position = make_position(name="Duty Officer")
    position.rename("Duty Officer", LATER)
    assert position.updated_at == NOW
    position.rename("Duty NCO", LATER)
    assert position.name == "Duty NCO"
    assert position.updated_at == LATER
