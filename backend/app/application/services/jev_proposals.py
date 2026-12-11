"""Reviewable ASK GOOSE proposals (ADR-009 §7).

Proposals describe an exact intended change, its rationale, and its supporting
records.  This service never writes: a human must review and execute the change
through the normal application workflow.
"""
from __future__ import annotations

from ...domain.authorization.permissions import Permission
from ...domain.shared.clock import Clock
from ...domain.shared.errors import AuthorizationError, NotFoundError, ValidationError
from ..dto.jev import Citation, JevProposal
from ..ports.clock import IdGenerator
from ..ports.identity import AuthorizationPort
from ..ports.persistence import DatabaseFactoryPort

SUPPORTED_KINDS = ("create_task", "reassign_task", "assign_duty_owner", "adjust_recurrence")


class JevProposalService:
    def __init__(
        self,
        database: DatabaseFactoryPort,
        authorizer: AuthorizationPort,
        clock: Clock,
        ids: IdGenerator,
    ) -> None:
        self._database = database
        self._authorizer = authorizer
        self._clock = clock
        self._ids = ids

    def propose(
        self,
        principal,  # noqa: ANN001
        *,
        kind: str,
        task_id: str | None = None,
        assignee_id: str | None = None,
        duty_position_id: str | None = None,
        title: str | None = None,
        category: str | None = None,
        due_date: str | None = None,
        rationale: str = "",
    ) -> JevProposal:
        decision = self._authorizer.authorize(principal, Permission.JEV_READ)
        if not decision.allowed:
            raise AuthorizationError(decision.reason, code=decision.code)
        if kind not in SUPPORTED_KINDS:
            raise ValidationError(f"Unsupported proposal kind: {kind}")

        with self._database.create() as uow:
            roster = uow.squadron.get_roster(principal.id)
            task = uow.tasks.get_by_id(task_id, principal.id) if task_id else None
        if task_id and task is None:
            raise NotFoundError("Task not found")

        citations: list[Citation] = []
        change: dict = {"kind": kind}
        if task is not None:
            citations.append(
                Citation(
                    citation_id=f"task:{task.id}",
                    kind="task",
                    id=task.id,
                    title=task.title,
                    detail=f"{task.category} · {task.status.value} · {task.priority.value}",
                    task_id=task.id,
                    owner_id=task.accountable_owner_id,
                )
            )
            change["task_id"] = task.id
            change["current_assignee"] = (
                {"kind": task.assignee.kind.value, "id": task.assignee.id} if task.assignee else None
            )

        if kind in {"reassign_task", "assign_duty_owner"}:
            if task is None:
                raise ValidationError("A task is required for this proposal")
            if kind == "reassign_task":
                if not assignee_id:
                    raise ValidationError("assignee_id is required")
                member = next((m for m in (roster.members if roster else ()) if m.user_id == assignee_id), None)
                if member is None:
                    raise ValidationError("Assignee is not an ACTIVE member of this squadron")
                change["assignee"] = {"kind": "user", "id": member.user_id}
                citations.append(
                    Citation(
                        citation_id=f"member:{member.user_id}",
                        kind="member",
                        id=member.user_id,
                        title=member.display_name,
                        detail=f"role: {member.role}",
                    )
                )
                summary = f"Reassign '{task.title}' to {member.display_name}"
            else:
                if not duty_position_id:
                    raise ValidationError("duty_position_id is required")
                position = next(
                    (p for p in (roster.duty_positions if roster else ()) if p.id == duty_position_id),
                    None,
                )
                if position is None:
                    raise ValidationError("Duty position not found in this squadron")
                change["duty_position"] = {"id": position.id, "holder_id": position.holder_id}
                citations.append(
                    Citation(
                        citation_id=f"position:{position.id}",
                        kind="position",
                        id=position.id,
                        title=position.name,
                        detail=f"current holder: {position.holder_id or 'vacant'}",
                    )
                )
                summary = f"Assign '{task.title}' to duty position {position.name}"
        elif kind == "adjust_recurrence":
            if task is None or task.recurrence_rule_id is None:
                raise ValidationError("A recurring task is required")
            change["recurrence_rule_id"] = task.recurrence_rule_id
            change["due_date"] = due_date or (task.due_date.isoformat() if task.due_date else None)
            summary = f"Adjust the recurrence anchored on '{task.title}'"
        else:  # create_task
            if not title or not category:
                raise ValidationError("title and category are required to propose a task")
            change.update({"title": title, "category": category, "due_date": due_date})
            summary = f"Create task '{title}' in {category}"

        return JevProposal(
            proposal_id=self._ids.new_id(),
            kind=kind,
            summary=summary,
            change=change,
            rationale=rationale.strip() or "No rationale supplied; reviewer must assess the change.",
            citations=tuple(citations),
            persisted=False,
            requires_approval=True,
        )
