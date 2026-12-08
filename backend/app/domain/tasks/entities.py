"""Task aggregate and RecurrenceRule entity.

Plain Python dataclasses with lifecycle methods that enforce domain
invariants.  Nothing here imports a framework, ORM, or transport schema.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from ..shared.errors import ConflictError, ValidationError
from .enums import AssigneeKind, EndType, Frequency, Priority, TaskScope, TaskStatus
from .events import (
    DomainEvent,
    TaskCompleted,
    TaskCreated,
    TaskDeleted,
    TaskReopened,
)
from .value_objects import Assignee, normalize_description, normalize_title

#: Stable validation codes for task participation rules (ADR-006 §2).
INVALID_ASSIGNEE = "invalid_assignee"
DUPLICATE_PARTICIPANT = "duplicate_participant"
PARTICIPANT_CONFLICT = "participant_conflict"
SHARED_REQUIRES_COLLABORATOR = "shared_requires_collaborator"
UNKNOWN_PARTICIPANT = "unknown_participant"

#: Scopes whose audience is "owner plus explicit shares" (ADR-006 §1).
_NARROW_SCOPES = frozenset({TaskScope.PERSONAL, TaskScope.SHARED})


def _require_participant_id(value: str) -> str:
    cleaned = (value or "").strip()
    if not cleaned:
        raise ValidationError("Participant id is required")
    return cleaned


@dataclass
class Task:
    """A single responsibility owned by one operator."""

    id: str
    owner_id: str
    title: str
    category: str
    created_at: datetime
    updated_at: datetime
    status: TaskStatus = TaskStatus.OPEN
    priority: Priority = Priority.NORMAL
    description: str | None = None
    due_date: date | None = None
    completed_at: datetime | None = None
    recurrence_rule_id: str | None = None
    series_id: str | None = None
    occurrence_number: int = 1
    scope: TaskScope = TaskScope.PERSONAL
    squadron_id: str | None = None
    assignee: Assignee | None = None
    collaborator_ids: list[str] = field(default_factory=list)
    watcher_ids: list[str] = field(default_factory=list)
    team_id: str | None = None
    #: Coarse work classification used by ASK GOOSE analyses.  ``administrative``
    #: and ``mission_support`` are the non-mission categories; ``mission`` is
    #: flying/operational work.  Stored so an answer never guesses from a title.
    work_type: str = "mission_support"
    #: Optional planning estimate in hours.  This is *not* measured time; the
    #: conversation layer must label it as an estimate.
    effort_hours: float | None = None
    _events: list[DomainEvent] = field(default_factory=list, repr=False, compare=False)

    # -- lifecycle -----------------------------------------------------
    def complete(self, now: datetime) -> bool:
        """Complete the task.  Idempotent: a second call is a no-op.

        Returns ``True`` when this call performed the transition.
        """
        if self.status is TaskStatus.COMPLETED:
            return False
        self.status = TaskStatus.COMPLETED
        self.completed_at = now
        self.updated_at = now
        self._events.append(TaskCompleted(task_id=self.id))
        return True

    def reopen(self, now: datetime) -> bool:
        """Return the task to the active set.  Idempotent."""
        if self.status is TaskStatus.OPEN and self.completed_at is None:
            return False
        self.status = TaskStatus.OPEN
        self.completed_at = None
        self.updated_at = now
        self._events.append(TaskReopened(task_id=self.id))
        return True

    def update(
        self,
        now: datetime,
        *,
        title: str | None = None,
        description: str | None = None,
        description_provided: bool = False,
        category: str | None = None,
        priority: Priority | None = None,
        due_date: date | None = None,
        due_date_provided: bool = False,
    ) -> None:
        """Apply an edit.  ``*_provided`` distinguishes "clear" from "leave"."""
        if title is not None:
            self.title = normalize_title(title)
        if description_provided:
            self.description = normalize_description(description)
        if category is not None:
            self.category = category
        if priority is not None:
            self.priority = priority
        if due_date_provided:
            self.due_date = due_date
        self.updated_at = now

    def mark_deleted(self) -> None:
        self._events.append(TaskDeleted(task_id=self.id))

    def attach_to_series(self, series_id: str, rule_id: str, occurrence_number: int) -> None:
        self.series_id = series_id
        self.recurrence_rule_id = rule_id
        self.occurrence_number = occurrence_number

    def record_event(self, event: DomainEvent) -> None:
        self._events.append(event)

    def drain_events(self) -> list[DomainEvent]:
        drained, self._events = self._events, []
        return drained

    @property
    def is_open(self) -> bool:
        return self.status is TaskStatus.OPEN

    @property
    def is_completed(self) -> bool:
        return self.status is TaskStatus.COMPLETED

    @property
    def is_recurring(self) -> bool:
        return self.recurrence_rule_id is not None

    # -- accountable ownership and participation (ADR-006 §2) ----------
    @property
    def accountable_owner_id(self) -> str:
        """Compatibility alias for ``owner_id`` during the ADR-006 migration.

        ``owner_id`` stays the stored column until the persistence ticket lands;
        the two names always resolve to the same value, so there is one source
        of truth.
        """
        return self.owner_id

    @accountable_owner_id.setter
    def accountable_owner_id(self, value: str) -> None:
        cleaned = (value or "").strip()
        if not cleaned:
            raise ValidationError("accountable_owner_id is required")
        self.owner_id = cleaned

    def change_accountable_owner(self, new_owner_id: str, now: datetime) -> None:
        """Explicit, audited change of who is answerable (ADR-006 §2.1).

        Assignment, handoff, and scope changes never call this.  The incoming
        owner becomes an implicit participant, so any share they held is removed
        rather than duplicated.
        """
        cleaned = (new_owner_id or "").strip()
        if not cleaned:
            raise ValidationError("accountable_owner_id is required")
        if cleaned == self.owner_id:
            return
        self.collaborator_ids = [uid for uid in self.collaborator_ids if uid != cleaned]
        self.watcher_ids = [uid for uid in self.watcher_ids if uid != cleaned]
        self.owner_id = cleaned
        self.updated_at = now

    def assign(self, assignee: Assignee, now: datetime) -> None:
        """Set the single assignee, replacing any previous one.

        At most one assignee exists: assignment replaces, never accumulates.
        The assignee is an implicit participant, so it may not also be a stored
        collaborator or watcher (ADR-006 §2.5).
        """
        self._validate_assignee_for_scope(assignee)
        if assignee.kind is AssigneeKind.USER:
            if assignee.id in self.watcher_ids:
                raise ValidationError(
                    "A watcher cannot be the assignee",
                    code=PARTICIPANT_CONFLICT,
                )
            if assignee.id in self.collaborator_ids:
                raise ValidationError(
                    "A collaborator cannot be the assignee",
                    code=PARTICIPANT_CONFLICT,
                )
        self.assignee = assignee
        self.updated_at = now

    def unassign(self, now: datetime) -> None:
        self.assignee = None
        self.updated_at = now

    def add_collaborator(self, user_id: str, now: datetime) -> None:
        """Grant a write share.  Promoting a watcher upgrades the grant."""
        uid = _require_participant_id(user_id)
        self._reject_implicit_participant(uid, role="collaborator")
        if uid in self.collaborator_ids:
            raise ConflictError(
                "User is already a collaborator", code=DUPLICATE_PARTICIPANT
            )
        if uid in self.watcher_ids:
            self.watcher_ids.remove(uid)
        self.collaborator_ids.append(uid)
        self.updated_at = now

    def remove_collaborator(self, user_id: str, now: datetime) -> None:
        if user_id not in self.collaborator_ids:
            raise ValidationError(
                "User is not a collaborator", code=UNKNOWN_PARTICIPANT
            )
        if self.scope is TaskScope.SHARED and len(self.collaborator_ids) == 1:
            raise ConflictError(
                "A shared task requires at least one collaborator; "
                "narrow the scope to personal first",
                code=SHARED_REQUIRES_COLLABORATOR,
            )
        self.collaborator_ids.remove(user_id)
        self.updated_at = now

    def add_watcher(self, user_id: str, now: datetime) -> None:
        """Grant a read share.  A collaborator cannot also be a watcher."""
        uid = _require_participant_id(user_id)
        self._reject_implicit_participant(uid, role="watcher")
        if uid in self.collaborator_ids:
            raise ConflictError(
                "User is already a collaborator", code=PARTICIPANT_CONFLICT
            )
        if uid in self.watcher_ids:
            raise ConflictError(
                "User is already a watcher", code=DUPLICATE_PARTICIPANT
            )
        self.watcher_ids.append(uid)
        self.updated_at = now

    def remove_watcher(self, user_id: str, now: datetime) -> None:
        if user_id not in self.watcher_ids:
            raise ValidationError("User is not a watcher", code=UNKNOWN_PARTICIPANT)
        self.watcher_ids.remove(user_id)
        self.updated_at = now

    def change_scope(self, scope: TaskScope, now: datetime) -> None:
        """Change visibility scope.  Narrowing is allowed; widening is gated
        by the caller's grant ceiling (authorization, not this entity)."""
        if not isinstance(scope, TaskScope):
            raise ValidationError("scope must be a TaskScope")
        if scope is TaskScope.SHARED and not self.collaborator_ids:
            raise ValidationError(
                "A shared task requires at least one collaborator",
                code=SHARED_REQUIRES_COLLABORATOR,
            )
        if (
            scope in _NARROW_SCOPES
            and self.assignee is not None
            and self.assignee.kind is not AssigneeKind.USER
        ):
            raise ValidationError(
                "Personal and shared tasks can only be assigned to a user",
                code=INVALID_ASSIGNEE,
            )
        self.scope = scope
        self.updated_at = now

    # -- participation invariants --------------------------------------
    def _reject_implicit_participant(self, user_id: str, *, role: str) -> None:
        if user_id == self.owner_id:
            raise ValidationError(
                "The accountable owner is already an implicit participant",
                code=PARTICIPANT_CONFLICT,
            )
        if (
            self.assignee is not None
            and self.assignee.kind is AssigneeKind.USER
            and self.assignee.id == user_id
        ):
            raise ValidationError(
                f"The assignee is already an implicit participant, not a {role}",
                code=PARTICIPANT_CONFLICT,
            )

    def _validate_assignee_for_scope(self, assignee: Assignee) -> None:
        if self.scope in _NARROW_SCOPES and assignee.kind is not AssigneeKind.USER:
            raise ValidationError(
                "Personal and shared tasks can only be assigned to a user",
                code=INVALID_ASSIGNEE,
            )

    def _validate_participation(self) -> None:
        owner = (self.owner_id or "").strip()
        if not owner:
            raise ValidationError("accountable_owner_id is required")
        if len(set(self.collaborator_ids)) != len(self.collaborator_ids):
            raise ValidationError(
                "Collaborators must be unique", code=DUPLICATE_PARTICIPANT
            )
        if len(set(self.watcher_ids)) != len(self.watcher_ids):
            raise ValidationError(
                "Watchers must be unique", code=DUPLICATE_PARTICIPANT
            )
        overlap = set(self.collaborator_ids) & set(self.watcher_ids)
        if overlap:
            raise ValidationError(
                "A user cannot be both a collaborator and a watcher",
                code=PARTICIPANT_CONFLICT,
            )
        if owner in self.collaborator_ids or owner in self.watcher_ids:
            raise ValidationError(
                "The accountable owner is an implicit participant, not a share",
                code=PARTICIPANT_CONFLICT,
            )
        if self.scope is TaskScope.SHARED and not self.collaborator_ids:
            raise ValidationError(
                "A shared task requires at least one collaborator",
                code=SHARED_REQUIRES_COLLABORATOR,
            )
        if self.assignee is not None:
            self._validate_assignee_for_scope(self.assignee)
            if self.assignee.kind is AssigneeKind.USER:
                if self.assignee.id in self.watcher_ids:
                    raise ValidationError(
                        "A watcher cannot be the assignee", code=PARTICIPANT_CONFLICT
                    )
                if self.assignee.id in self.collaborator_ids:
                    raise ValidationError(
                        "The assignee is an implicit participant, not a share",
                        code=PARTICIPANT_CONFLICT,
                    )

    def __post_init__(self) -> None:
        self.title = normalize_title(self.title)
        if self.occurrence_number < 1:
            raise ValidationError("occurrence_number must be >= 1")
        self._validate_participation()

    @classmethod
    def create(
        cls,
        *,
        id: str,
        owner_id: str,
        title: str,
        category: str,
        now: datetime,
        priority: Priority = Priority.NORMAL,
        description: str | None = None,
        due_date: date | None = None,
        series_id: str | None = None,
        recurrence_rule_id: str | None = None,
        occurrence_number: int = 1,
        scope: TaskScope = TaskScope.PERSONAL,
        squadron_id: str | None = None,
        assignee: Assignee | None = None,
        collaborator_ids: list[str] | None = None,
        watcher_ids: list[str] | None = None,
        team_id: str | None = None,
        work_type: str = "mission_support",
        effort_hours: float | None = None,
    ) -> Task:
        task = cls(
            id=id,
            owner_id=owner_id,
            title=title,
            category=category,
            priority=priority,
            description=description,
            due_date=due_date,
            created_at=now,
            updated_at=now,
            series_id=series_id,
            recurrence_rule_id=recurrence_rule_id,
            occurrence_number=occurrence_number,
            scope=scope,
            squadron_id=squadron_id,
            assignee=assignee,
            collaborator_ids=list(collaborator_ids or []),
            watcher_ids=list(watcher_ids or []),
            team_id=team_id,
            work_type=work_type,
            effort_hours=effort_hours,
        )
        task._events.append(TaskCreated(task_id=id))
        return task


@dataclass
class RecurrenceRule:
    """A recurrence definition.  Occurrences are ordinary Task rows."""

    id: str
    owner_id: str
    name: str
    frequency: Frequency
    interval: int
    anchor_date: date
    created_at: datetime
    day_of_week: int | None = None
    next_occurrence: date | None = None
    end_type: EndType = EndType.NEVER
    end_count: int | None = None
    end_date: date | None = None
    occurrences_generated: int = 0
    active: bool = True

    def __post_init__(self) -> None:
        if self.interval < 1:
            raise ValidationError("Recurrence interval must be at least 1")
        if self.day_of_week is not None and not (0 <= self.day_of_week <= 6):
            raise ValidationError("day_of_week must be between 0 (Monday) and 6 (Sunday)")
        if self.end_type is EndType.COUNT and (self.end_count is None or self.end_count < 1):
            raise ValidationError("end_count must be >= 1 when end_type is 'count'")
        if self.end_type is EndType.ON_DATE and self.end_date is None:
            raise ValidationError("end_date is required when end_type is 'on_date'")
        if self.occurrences_generated < 0:
            raise ValidationError("occurrences_generated must not be negative")

    def record_generation(self) -> None:
        self.occurrences_generated += 1

    def deactivate(self) -> None:
        if not self.active:
            raise ConflictError("Recurrence rule is already inactive")
        self.active = False
