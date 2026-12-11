"""Repository-level tests for the scoped squadron task read path."""
from __future__ import annotations

from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.adapters.persistence.sqlalchemy.models import Base
from app.adapters.persistence.sqlalchemy.repositories import SqlAlchemyTaskRepository
from app.application.ports.persistence import TaskVisibilityCriteria
from app.domain.tasks.entities import Task
from app.domain.tasks.enums import TaskScope, TaskStatus
from app.domain.tasks.value_objects import Assignee

NOW = datetime(2026, 3, 10, 12, 0)
TODAY = date(2026, 3, 10)


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = create_engine(f"sqlite:///{tmp_path / 'visibility.db'}")
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def _task(
    task_id: str,
    owner_id: str,
    *,
    squadron_id: str | None = "squadron-1",
    scope: TaskScope = TaskScope.PERSONAL,
    team_id: str | None = None,
    assignee: Assignee | None = None,
    collaborators: tuple[str, ...] = (),
    watchers: tuple[str, ...] = (),
    status: TaskStatus = TaskStatus.OPEN,
    due_date: date | None = None,
) -> Task:
    task = Task.create(
        id=task_id,
        owner_id=owner_id,
        title=task_id,
        category="General",
        now=NOW,
        scope=scope,
        squadron_id=squadron_id,
        team_id=team_id,
        assignee=assignee,
        collaborator_ids=list(collaborators),
        watcher_ids=list(watchers),
        due_date=due_date,
    )
    if status is TaskStatus.COMPLETED:
        task.complete(NOW)
    return task


def _seed(engine: Engine) -> None:
    tasks = [
        _task("squadron", "bob", scope=TaskScope.SQUADRON),
        _task("team-a", "bob", scope=TaskScope.TEAM, team_id="team-a"),
        _task("team-b", "bob", scope=TaskScope.TEAM, team_id="team-b"),
        _task(
            "team-b-shared",
            "bob",
            scope=TaskScope.TEAM,
            team_id="team-b",
            collaborators=("alice",),
        ),
        _task("personal-bob", "bob"),
        _task("personal-alice", "alice"),
        _task("shared-alice", "bob", scope=TaskScope.SHARED, collaborators=("alice",)),
        _task("watched-alice", "bob", watchers=("alice",)),
        _task("assigned-alice", "bob", assignee=Assignee.user("alice")),
        _task(
            "team-assigned",
            "bob",
            scope=TaskScope.TEAM,
            team_id="team-a",
            assignee=Assignee.team("team-a"),
        ),
        _task(
            "position-assigned",
            "bob",
            scope=TaskScope.TEAM,
            team_id="team-b",
            assignee=Assignee.duty_position("pos-1"),
        ),
        _task("other-squadron", "bob", squadron_id="squadron-2", scope=TaskScope.SQUADRON),
    ]
    with Session(engine) as session:
        repository = SqlAlchemyTaskRepository(session)
        for task in tasks:
            repository.save(task)
        session.commit()


def _visible(engine: Engine, **kwargs) -> set[str]:
    with Session(engine) as session:
        repository = SqlAlchemyTaskRepository(session)
        tasks = repository.list_visible_in_squadron(
            TaskVisibilityCriteria(
                squadron_id="squadron-1",
                actor_id="alice",
                actor_team_ids=frozenset({"team-a"}),
                actor_duty_position_ids=frozenset({"pos-1"}),
            ),
            **kwargs,
        )
    return {task.id for task in tasks}


def test_visibility_follows_owner_share_team_and_squadron_relationships(engine: Engine) -> None:
    _seed(engine)

    visible = _visible(engine)

    assert visible == {
        "squadron",
        "team-a",
        "personal-alice",
        "shared-alice",
        "watched-alice",
        "assigned-alice",
        "team-assigned",
        "position-assigned",
        "team-b-shared",
    }
    assert "team-b" not in visible
    assert "personal-bob" not in visible
    assert "other-squadron" not in visible


def test_associated_user_filter_returns_only_owned_or_user_assigned_tasks(engine: Engine) -> None:
    _seed(engine)

    visible = _visible(engine, associated_user_id="bob")

    assert visible == {
        "squadron",
        "team-a",
        "shared-alice",
        "watched-alice",
        "assigned-alice",
        "team-assigned",
        "position-assigned",
        "team-b-shared",
    }
    assert "personal-alice" not in visible


def test_associated_position_filter_returns_position_assigned_tasks(engine: Engine) -> None:
    _seed(engine)

    visible = _visible(
        engine,
        associated_user_id="alice",
        associated_position_ids=("pos-1",),
    )

    assert "position-assigned" in visible
    assert {"personal-alice", "assigned-alice"} <= visible
    assert "personal-bob" not in visible


def test_unassigned_filter_returns_only_tasks_without_an_assignee(engine: Engine) -> None:
    _seed(engine)

    visible = _visible(engine, unassigned=True)

    assert "assigned-alice" not in visible
    assert "team-assigned" not in visible
    assert "position-assigned" not in visible
    assert {"squadron", "team-a", "personal-alice", "shared-alice", "watched-alice"} <= visible


def test_share_predicate_does_not_treat_wildcards_as_matches(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemyTaskRepository(session)
        repository.save(_task("shared-alice", "bob", collaborators=("alice",)))
        repository.save(_task("watched-carol", "bob", watchers=("carol",)))
        session.commit()

    with Session(engine) as session:
        repository = SqlAlchemyTaskRepository(session)
        tasks = repository.list_visible_in_squadron(
            TaskVisibilityCriteria(squadron_id="squadron-1", actor_id="%")
        )

    assert {task.id for task in tasks} == set()


def test_share_clause_compiles_for_both_supported_dialects(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemyTaskRepository(session)
        cases = (
            ("sqlite", sqlite.dialect(), "instr"),
            ("postgresql", postgresql.dialect(), "strpos"),
        )
        for dialect_name, dialect, function_name in cases:
            clause = repository._share_clause("alice", dialect_name)
            compiled = str(
                clause.compile(dialect=dialect, compile_kwargs={"literal_binds": True})
            )
            assert function_name in compiled
            assert '"alice"' in compiled


def test_actor_owned_legacy_null_squadron_task_remains_visible(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemyTaskRepository(session)
        repository.save(_task("legacy-alice", "alice", squadron_id=None))
        repository.save(_task("legacy-bob", "bob", squadron_id=None))
        repository.save(_task("squadron-bob", "bob", scope=TaskScope.SQUADRON))
        session.commit()

    visible = _visible(engine)

    assert "legacy-alice" in visible
    assert "legacy-bob" not in visible
    assert "squadron-bob" in visible


def test_status_and_due_before_filters_apply_in_sql(engine: Engine) -> None:
    with Session(engine) as session:
        repository = SqlAlchemyTaskRepository(session)
        repository.save(_task("overdue", "alice", due_date=date(2026, 3, 1)))
        repository.save(_task("future", "alice", due_date=date(2026, 3, 20)))
        completed = _task(
            "completed", "alice", due_date=date(2026, 3, 1), status=TaskStatus.COMPLETED
        )
        repository.save(completed)
        session.commit()

    assert _visible(engine, status=TaskStatus.OPEN, due_before=TODAY) == {"overdue"}
    assert _visible(engine, status=TaskStatus.COMPLETED) == {"completed"}
    assert _visible(engine, include_all_statuses=True) == {"overdue", "future", "completed"}
