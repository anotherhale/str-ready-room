"""Authorised, bounded context assembly for ASK GOOSE (ADR-009 §4).

The assembler is an ordinary read path.  For an ACTIVE member it applies the
same ADR-006 visibility criteria as the squadron view, in SQL, so the bundle
includes personal, shared, team, and squadron work the asker may read without
ever fetching a denied row.  A member with no roster projection falls back to
owner-scoped tasks and reports that limitation.  Denied records are never
fetched, so they cannot leak through counts or citations.
"""
from __future__ import annotations

from collections import Counter
from datetime import timedelta

from ...domain.settings.entities import OperatorSettings
from ...domain.shared.clock import Clock
from ...domain.tasks.entities import Task
from ...domain.tasks.enums import TaskStatus, Urgency
from ...domain.tasks.urgency import compute_urgency, days_until_due
from ..dto.jev import ContextItem, JevContext
from ..ports.persistence import DatabaseFactoryPort, TaskQuery
from ._task_visibility import visibility_for

OPEN_TASK_CAP = 30
CLOSED_TASK_CAP = 10
SERIES_CAP = 10
ROSTER_CAP = 40
CONTEXT_BUDGET = 60_000
CLOSED_WINDOW_DAYS = 30
DESCRIPTION_EXCERPT = 160

_URGENCY_ORDER = {
    Urgency.OVERDUE: 0,
    Urgency.DUE: 1,
    Urgency.WATCH: 2,
    Urgency.UP_NEXT: 3,
    Urgency.NORMAL: 4,
    Urgency.COMPLETED: 5,
}


class JevContextAssembler:
    def __init__(self, database: DatabaseFactoryPort, clock: Clock) -> None:
        self._database = database
        self._clock = clock

    def assemble(self, principal, question: str) -> JevContext:  # noqa: ANN001
        now = self._clock.now_utc()
        with self._database.create() as uow:
            settings = uow.settings.get(principal.id) or OperatorSettings(
                owner_id=principal.id, timezone=principal.timezone
            )
            today = self._clock.today(settings.timezone)
            roster = uow.squadron.get_roster(principal.id)
            if roster is not None:
                tasks = uow.tasks.list_visible_in_squadron(
                    visibility_for(roster, principal), include_all_statuses=True
                )
            else:
                tasks = uow.tasks.list(TaskQuery(include_all_statuses=True), principal.id)
            rules = uow.recurrence_rules.list_all(principal.id)

        warnings: list[str] = []
        if roster is None:
            warnings.append(
                "No ACTIVE squadron membership was found for this user; roster and "
                "assignee context are unavailable."
            )

        items: list[ContextItem] = []
        omitted: dict[str, int] = Counter()

        if roster is not None:
            items.append(
                ContextItem(
                    kind="squadron",
                    id=roster.squadron_id,
                    title=roster.squadron_name,
                    data={
                        "name": roster.squadron_name,
                        "member_count": len(roster.members),
                        "team_count": len(roster.teams),
                        "duty_position_count": len(roster.duty_positions),
                    },
                )
            )
            for member in roster.members[:ROSTER_CAP]:
                items.append(
                    ContextItem(
                        kind="member",
                        id=member.user_id,
                        title=member.display_name,
                        data={
                            "user_id": member.user_id,
                            "display_name": member.display_name,
                            "role": member.role,
                            "team_ids": list(member.team_ids),
                            "duty_position_ids": list(member.duty_position_ids),
                        },
                    )
                )
            if len(roster.members) > ROSTER_CAP:
                omitted["member"] = len(roster.members) - ROSTER_CAP
            for team in roster.teams[:ROSTER_CAP]:
                items.append(
                    ContextItem(
                        kind="team",
                        id=team.id,
                        title=team.name,
                        data={
                            "team_id": team.id,
                            "name": team.name,
                            "member_ids": list(team.member_ids),
                        },
                    )
                )
            if len(roster.teams) > ROSTER_CAP:
                omitted["team"] = len(roster.teams) - ROSTER_CAP
            for position in roster.duty_positions[:ROSTER_CAP]:
                items.append(
                    ContextItem(
                        kind="position",
                        id=position.id,
                        title=position.name,
                        data={
                            "duty_position_id": position.id,
                            "name": position.name,
                            "team_id": position.team_id,
                            "holder_id": position.holder_id,
                        },
                    )
                )
            if len(roster.duty_positions) > ROSTER_CAP:
                omitted["position"] = len(roster.duty_positions) - ROSTER_CAP

        rules_by_id = {rule.id: rule for rule in rules}
        open_tasks = [task for task in tasks if task.status is TaskStatus.OPEN]
        closed_cutoff = now - timedelta(days=CLOSED_WINDOW_DAYS)
        closed_tasks = [
            task
            for task in tasks
            if task.status is TaskStatus.COMPLETED
            and task.completed_at is not None
            and task.completed_at >= closed_cutoff
        ]
        open_tasks.sort(
            key=lambda task: (
                _URGENCY_ORDER[
                    compute_urgency(
                        status=task.status.value,
                        due_date=task.due_date,
                        today=today,
                        warning_window_days=settings.warning_window_days,
                    )
                ],
                task.due_date is None,
                task.due_date or today,
                task.id,
            )
        )
        closed_tasks.sort(key=lambda task: (task.completed_at or now, task.id), reverse=True)

        selected = open_tasks[:OPEN_TASK_CAP]
        if len(open_tasks) > OPEN_TASK_CAP:
            omitted["task_open"] = len(open_tasks) - OPEN_TASK_CAP
        selected_closed = closed_tasks[:CLOSED_TASK_CAP]
        if len(closed_tasks) > CLOSED_TASK_CAP:
            omitted["task_closed"] = len(closed_tasks) - CLOSED_TASK_CAP
        for task in selected + selected_closed:
            items.append(
                ContextItem(
                    kind="task",
                    id=task.id,
                    title=task.title,
                    data=self._task_data(task, today, settings, rules_by_id),
                )
            )

        active_rules = [rule for rule in rules if rule.active]
        active_rules.sort(key=lambda rule: (rule.next_occurrence is None, rule.next_occurrence or today, rule.id))
        for rule in active_rules[:SERIES_CAP]:
            items.append(
                ContextItem(
                    kind="series",
                    id=rule.id,
                    title=rule.name,
                    data={
                        "rule_id": rule.id,
                        "name": rule.name,
                        "frequency": rule.frequency.value,
                        "interval": rule.interval,
                        "next_occurrence": rule.next_occurrence.isoformat() if rule.next_occurrence else None,
                        "occurrences_generated": rule.occurrences_generated,
                        "active": rule.active,
                    },
                )
            )
        if len(active_rules) > SERIES_CAP:
            omitted["series"] = len(active_rules) - SERIES_CAP

        items, dropped = self._fit_budget(items, CONTEXT_BUDGET)
        if dropped:
            omitted["task"] = omitted.get("task", 0) + dropped

        return JevContext(
            question=question,
            today=today,
            timezone=settings.timezone,
            generated_at=now,
            squadron_id=roster.squadron_id if roster else None,
            squadron_name=roster.squadron_name if roster else None,
            items=tuple(items),
            asker_id=principal.id,
            asker_display_name=principal.display_name,
            omitted=dict(sorted(omitted.items())),
            warnings=tuple(warnings),
            budget_chars=CONTEXT_BUDGET,
        )

    @staticmethod
    def _task_data(task: Task, today, settings, rules_by_id):  # noqa: ANN001
        urgency = compute_urgency(
            status=task.status.value,
            due_date=task.due_date,
            today=today,
            warning_window_days=settings.warning_window_days,
        )
        rule = rules_by_id.get(task.recurrence_rule_id) if task.recurrence_rule_id else None
        return {
            "task_id": task.id,
            "title": task.title,
            "category": task.category,
            "work_type": task.work_type,
            "status": task.status.value,
            "priority": task.priority.value,
            "scope": task.scope.value,
            "due_date": task.due_date.isoformat() if task.due_date else None,
            "urgency": urgency.value,
            "days_until_due": days_until_due(task.due_date, today),
            "accountable_owner_id": task.accountable_owner_id,
            "assignee": (
                {"kind": task.assignee.kind.value, "id": task.assignee.id}
                if task.assignee is not None
                else None
            ),
            "team_id": task.team_id,
            "collaborator_ids": list(task.collaborator_ids),
            "watcher_ids": list(task.watcher_ids),
            "effort_hours": task.effort_hours,
            "created_at": task.created_at.isoformat() + "Z",
            "updated_at": task.updated_at.isoformat() + "Z",
            "completed_at": task.completed_at.isoformat() + "Z" if task.completed_at else None,
            "description_excerpt": (
                task.description[:DESCRIPTION_EXCERPT] if task.description else None
            ),
            "recurrence": (
                {
                    "rule_id": rule.id,
                    "name": rule.name,
                    "frequency": rule.frequency.value,
                    "next_occurrence": rule.next_occurrence.isoformat() if rule.next_occurrence else None,
                }
                if rule is not None
                else None
            ),
        }

    @staticmethod
    def _fit_budget(items: list[ContextItem], budget: int) -> tuple[list[ContextItem], int]:
        """Drop whole tasks from the end until the envelope fits the budget."""
        dropped = 0
        while items and _size(items) > budget:
            for index in range(len(items) - 1, -1, -1):
                if items[index].kind == "task":
                    del items[index]
                    dropped += 1
                    break
            else:
                break
        return items, dropped


def _size(items: list[ContextItem]) -> int:
    import json

    return len(json.dumps([item.to_envelope() for item in items], sort_keys=True, separators=(",", ":")))
