"""Task scope, ownership, and participation invariants (ADR-006 §1-§2, #35).

Pure domain tests: no database, no framework.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pytest

from app.domain.shared.errors import ConflictError, ValidationError
from app.domain.tasks.entities import (
    DUPLICATE_PARTICIPANT,
    INVALID_ASSIGNEE,
    PARTICIPANT_CONFLICT,
    SHARED_REQUIRES_COLLABORATOR,
    UNKNOWN_PARTICIPANT,
    Task,
)
from app.domain.tasks.enums import AssigneeKind, TaskScope
from app.domain.tasks.value_objects import Assignee

NOW = datetime(2026, 3, 10, 9, 0, 0)
LATER = datetime(2026, 3, 10, 17, 0, 0)


def make_task(**overrides) -> Task:
    base: dict[str, Any] = {
        "id": "t1",
        "owner_id": "owner-1",
        "title": "Inspect readiness equipment",
        "category": "Readiness",
        "now": NOW,
        "due_date": date(2026, 3, 10),
    }
    base.update(overrides)
    return Task.create(**base)


# -- scopes ---------------------------------------------------------------
def test_default_scope_is_personal():
    assert make_task().scope is TaskScope.PERSONAL


def test_all_four_scopes_exist():
    assert {scope.value for scope in TaskScope} == {
        "personal",
        "shared",
        "team",
        "squadron",
    }


def test_shared_task_requires_a_collaborator_at_creation():
    with pytest.raises(ValidationError) as exc:
        make_task(scope=TaskScope.SHARED)
    assert exc.value.code == SHARED_REQUIRES_COLLABORATOR


def test_shared_task_with_a_collaborator_is_valid():
    task = make_task(scope=TaskScope.SHARED, collaborator_ids=["user-2"])
    assert task.scope is TaskScope.SHARED
    assert task.collaborator_ids == ["user-2"]


# -- accountable owner ----------------------------------------------------
def test_accountable_owner_is_required():
    with pytest.raises(ValidationError):
        make_task(owner_id="   ")


def test_accountable_owner_alias_tracks_owner_id():
    task = make_task()
    assert task.accountable_owner_id == task.owner_id == "owner-1"


def test_accountable_owner_setter_rejects_empty():
    task = make_task()
    with pytest.raises(ValidationError):
        task.accountable_owner_id = "  "


def test_change_accountable_owner_is_explicit_and_strips_shares():
    task = make_task(collaborator_ids=["user-2"], watcher_ids=["user-3"])
    task.change_accountable_owner("user-2", LATER)
    assert task.owner_id == "user-2"
    assert task.accountable_owner_id == "user-2"
    # the incoming owner is an implicit participant, not a stored share
    assert "user-2" not in task.collaborator_ids
    assert "user-2" not in task.watcher_ids
    assert task.updated_at == LATER


# -- assignment -----------------------------------------------------------
def test_personal_rejects_team_and_duty_position_assignees():
    task = make_task()
    with pytest.raises(ValidationError) as exc:
        task.assign(Assignee.team("team-1"), LATER)
    assert exc.value.code == INVALID_ASSIGNEE

    with pytest.raises(ValidationError) as exc:
        task.assign(Assignee.duty_position("pos-1"), LATER)
    assert exc.value.code == INVALID_ASSIGNEE


def test_shared_rejects_non_user_assignee():
    task = make_task(scope=TaskScope.SHARED, collaborator_ids=["user-2"])
    with pytest.raises(ValidationError) as exc:
        task.assign(Assignee.team("team-1"), LATER)
    assert exc.value.code == INVALID_ASSIGNEE


def test_team_scope_accepts_team_and_duty_position_assignees():
    task = make_task(scope=TaskScope.TEAM)
    task.assign(Assignee.team("team-1"), LATER)
    assert task.assignee == Assignee.team("team-1")

    task.assign(Assignee.duty_position("pos-1"), LATER)
    assert task.assignee == Assignee.duty_position("pos-1")


def test_reassignment_replaces_assignee_without_changing_owner():
    task = make_task(scope=TaskScope.SQUADRON)
    task.assign(Assignee.user("user-2"), LATER)
    task.assign(Assignee.user("user-3"), LATER)
    assert task.assignee == Assignee.user("user-3")
    assert task.owner_id == "owner-1"


def test_unassign_clears_assignee():
    task = make_task(scope=TaskScope.TEAM)
    task.assign(Assignee.team("team-1"), LATER)
    task.unassign(LATER)
    assert task.assignee is None


def test_assignee_cannot_be_a_watcher_or_collaborator():
    task = make_task(scope=TaskScope.SQUADRON, watcher_ids=["user-2"])
    with pytest.raises(ValidationError) as exc:
        task.assign(Assignee.user("user-2"), LATER)
    assert exc.value.code == PARTICIPANT_CONFLICT

    task = make_task(scope=TaskScope.SQUADRON, collaborator_ids=["user-3"])
    with pytest.raises(ValidationError) as exc:
        task.assign(Assignee.user("user-3"), LATER)
    assert exc.value.code == PARTICIPANT_CONFLICT


# -- collaborators --------------------------------------------------------
def test_duplicate_collaborator_is_rejected():
    task = make_task(collaborator_ids=["user-2"])
    with pytest.raises(ConflictError) as exc:
        task.add_collaborator("user-2", LATER)
    assert exc.value.code == DUPLICATE_PARTICIPANT


def test_owner_cannot_be_a_collaborator():
    task = make_task()
    with pytest.raises(ValidationError) as exc:
        task.add_collaborator("owner-1", LATER)
    assert exc.value.code == PARTICIPANT_CONFLICT


def test_watcher_promoted_to_collaborator_upgrades_the_grant():
    task = make_task(watcher_ids=["user-2"])
    task.add_collaborator("user-2", LATER)
    assert task.collaborator_ids == ["user-2"]
    assert task.watcher_ids == []


def test_removing_last_collaborator_on_shared_task_is_rejected():
    task = make_task(scope=TaskScope.SHARED, collaborator_ids=["user-2"])
    with pytest.raises(ConflictError) as exc:
        task.remove_collaborator("user-2", LATER)
    assert exc.value.code == SHARED_REQUIRES_COLLABORATOR


def test_removing_unknown_collaborator_is_rejected():
    task = make_task()
    with pytest.raises(ValidationError) as exc:
        task.remove_collaborator("nobody", LATER)
    assert exc.value.code == UNKNOWN_PARTICIPANT


# -- watchers -------------------------------------------------------------
def test_duplicate_watcher_is_rejected():
    task = make_task(watcher_ids=["user-2"])
    with pytest.raises(ConflictError) as exc:
        task.add_watcher("user-2", LATER)
    assert exc.value.code == DUPLICATE_PARTICIPANT


def test_collaborator_cannot_be_a_watcher():
    task = make_task(collaborator_ids=["user-2"])
    with pytest.raises(ConflictError) as exc:
        task.add_watcher("user-2", LATER)
    assert exc.value.code == PARTICIPANT_CONFLICT


def test_owner_cannot_be_a_watcher():
    task = make_task()
    with pytest.raises(ValidationError) as exc:
        task.add_watcher("owner-1", LATER)
    assert exc.value.code == PARTICIPANT_CONFLICT


def test_remove_watcher():
    task = make_task(watcher_ids=["user-2"])
    task.remove_watcher("user-2", LATER)
    assert task.watcher_ids == []

    with pytest.raises(ValidationError) as exc:
        task.remove_watcher("user-2", LATER)
    assert exc.value.code == UNKNOWN_PARTICIPANT


# -- scope changes --------------------------------------------------------
def test_change_scope_to_shared_requires_a_collaborator():
    task = make_task()
    with pytest.raises(ValidationError) as exc:
        task.change_scope(TaskScope.SHARED, LATER)
    assert exc.value.code == SHARED_REQUIRES_COLLABORATOR

    task.add_collaborator("user-2", LATER)
    task.change_scope(TaskScope.SHARED, LATER)
    assert task.scope is TaskScope.SHARED


def test_narrowing_with_a_team_assignee_is_rejected():
    task = make_task(scope=TaskScope.TEAM)
    task.assign(Assignee.team("team-1"), LATER)
    with pytest.raises(ValidationError) as exc:
        task.change_scope(TaskScope.PERSONAL, LATER)
    assert exc.value.code == INVALID_ASSIGNEE


def test_scope_change_is_not_allowed_to_an_invalid_value():
    task = make_task()
    with pytest.raises(ValidationError):
        task.change_scope("squadron", LATER)  # type: ignore[arg-type]


def test_participation_snapshot_rejects_owner_in_watchers():
    with pytest.raises(ValidationError) as exc:
        make_task(watcher_ids=["owner-1"])
    assert exc.value.code == PARTICIPANT_CONFLICT


# -- assignee value object ------------------------------------------------
def test_assignee_requires_a_non_empty_id():
    with pytest.raises(ValidationError):
        Assignee(AssigneeKind.USER, "  ")


def test_assignee_requires_a_valid_kind():
    with pytest.raises(ValidationError):
        Assignee("user", "user-1")  # type: ignore[arg-type]
