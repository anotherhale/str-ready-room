"""Teams and duty positions (P1-02).

Teams group squadron members.  A duty position outlives its holder: assignments
are time-bounded so work can route to whoever held the position at a given
instant, including a past one.

Assignments are half-open intervals ``[started_at, ended_at)``.  A handover
where one assignment ends at ``T`` and the next starts at ``T`` is therefore
*not* an overlap, while two assignments that cover the same instant are
rejected, preserving the single-holder invariant.

Plain dataclasses only: no framework, ORM, or transport schema is imported.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from ..shared.errors import ConflictError, ValidationError

OVERLAPPING_ASSIGNMENT = "overlapping_duty_assignment"
NO_ACTIVE_ASSIGNMENT = "no_active_duty_assignment"
INVALID_ASSIGNMENT = "invalid_duty_assignment"


def _normalize_name(value: str, *, label: str) -> str:
    cleaned = " ".join(value.split())
    if not cleaned:
        raise ValidationError(f"{label} name is required")
    if len(cleaned) > 200:
        raise ValidationError(f"{label} name must be 200 characters or fewer")
    return cleaned


def _validate_interval(started_at: datetime, ended_at: datetime | None) -> None:
    if ended_at is not None and ended_at <= started_at:
        raise ValidationError(
            "An assignment must end after it starts", code=INVALID_ASSIGNMENT
        )


@dataclass
class Team:
    """A team or department inside the single squadron (ADR-003 §3)."""

    id: str
    squadron_id: str
    name: str
    created_at: datetime
    updated_at: datetime
    description: str | None = None

    @classmethod
    def create(
        cls,
        *,
        id: str,
        squadron_id: str,
        name: str,
        now: datetime,
        description: str | None = None,
    ) -> Team:
        if not id:
            raise ValidationError("Team id is required")
        if not squadron_id:
            raise ValidationError("Team squadron id is required")
        return cls(
            id=id,
            squadron_id=squadron_id,
            name=_normalize_name(name, label="Team"),
            created_at=now,
            updated_at=now,
            description=description,
        )

    def rename(self, name: str, now: datetime) -> None:
        cleaned = _normalize_name(name, label="Team")
        if cleaned == self.name:
            return
        self.name = cleaned
        self.updated_at = now


@dataclass
class TeamMembership:
    """One person's time-bounded place on a team.

    Team membership is separate from squadron membership (``Membership``): a
    squadron member need not belong to a team, and ending team membership never
    changes squadron standing.
    """

    id: str
    team_id: str
    user_id: str
    started_at: datetime
    ended_at: datetime | None = None

    @classmethod
    def join(
        cls, *, id: str, team_id: str, user_id: str, now: datetime
    ) -> TeamMembership:
        if not id:
            raise ValidationError("Team membership id is required")
        if not team_id:
            raise ValidationError("Team membership team id is required")
        if not user_id:
            raise ValidationError("Team membership user id is required")
        return cls(id=id, team_id=team_id, user_id=user_id, started_at=now)

    @property
    def is_active(self) -> bool:
        return self.ended_at is None

    def covers(self, at: datetime) -> bool:
        return self.started_at <= at and (
            self.ended_at is None or at < self.ended_at
        )

    def end(self, now: datetime) -> None:
        if self.ended_at is not None:
            raise ConflictError(
                "Team membership has already ended", code=INVALID_ASSIGNMENT
            )
        if now < self.started_at:
            raise ValidationError(
                "Team membership cannot end before it starts", code=INVALID_ASSIGNMENT
            )
        self.ended_at = now


@dataclass
class DutyPositionAssignment:
    """One holder's time-bounded tenure on a duty position."""

    id: str
    duty_position_id: str
    user_id: str
    started_at: datetime
    ended_at: datetime | None = None

    @property
    def is_open(self) -> bool:
        return self.ended_at is None

    def covers(self, at: datetime) -> bool:
        return self.started_at <= at and (
            self.ended_at is None or at < self.ended_at
        )

    def overlaps(self, started_at: datetime, ended_at: datetime | None) -> bool:
        """Half-open overlap test; a ``None`` end means open-ended."""
        if ended_at is not None and ended_at <= self.started_at:
            return False
        return not (self.ended_at is not None and self.ended_at <= started_at)

    def end(self, now: datetime) -> None:
        if self.ended_at is not None:
            raise ConflictError(
                "Duty assignment has already ended", code=INVALID_ASSIGNMENT
            )
        if now < self.started_at:
            raise ValidationError(
                "Duty assignment cannot end before it starts", code=INVALID_ASSIGNMENT
            )
        self.ended_at = now


@dataclass
class DutyPosition:
    """A named responsibility whose holder changes over time.

    The position, not the person, owns the responsibility (ADR-007 routing).
    At most one assignment may cover any instant.
    """

    id: str
    squadron_id: str
    name: str
    created_at: datetime
    updated_at: datetime
    team_id: str | None = None
    assignments: list[DutyPositionAssignment] = field(default_factory=list)

    @classmethod
    def create(
        cls,
        *,
        id: str,
        squadron_id: str,
        name: str,
        now: datetime,
        team_id: str | None = None,
    ) -> DutyPosition:
        if not id:
            raise ValidationError("Duty position id is required")
        if not squadron_id:
            raise ValidationError("Duty position squadron id is required")
        return cls(
            id=id,
            squadron_id=squadron_id,
            name=_normalize_name(name, label="Duty position"),
            created_at=now,
            updated_at=now,
            team_id=team_id,
        )

    def rename(self, name: str, now: datetime) -> None:
        cleaned = _normalize_name(name, label="Duty position")
        if cleaned == self.name:
            return
        self.name = cleaned
        self.updated_at = now

    def assign(
        self,
        *,
        id: str,
        user_id: str,
        now: datetime,
        started_at: datetime | None = None,
        ended_at: datetime | None = None,
    ) -> DutyPositionAssignment:
        if not id:
            raise ValidationError("Duty assignment id is required")
        if not user_id:
            raise ValidationError("Duty assignment user id is required")
        start = now if started_at is None else started_at
        _validate_interval(start, ended_at)
        for existing in self.assignments:
            if existing.overlaps(start, ended_at):
                raise ConflictError(
                    "Duty position already has a holder covering this interval",
                    code=OVERLAPPING_ASSIGNMENT,
                )
        assignment = DutyPositionAssignment(
            id=id,
            duty_position_id=self.id,
            user_id=user_id,
            started_at=start,
            ended_at=ended_at,
        )
        self.assignments.append(assignment)
        self.updated_at = now
        return assignment

    def end_assignment(
        self, *, now: datetime, user_id: str | None = None
    ) -> DutyPositionAssignment:
        open_assignments = [
            assignment
            for assignment in self.assignments
            if assignment.is_open and (user_id is None or assignment.user_id == user_id)
        ]
        if not open_assignments:
            raise ConflictError(
                "Duty position has no open assignment to end",
                code=NO_ACTIVE_ASSIGNMENT,
            )
        assignment = open_assignments[0]
        assignment.end(now)
        self.updated_at = now
        return assignment

    def current_holder(self, at: datetime) -> str | None:
        holders = [
            assignment for assignment in self.assignments if assignment.covers(at)
        ]
        if not holders:
            return None
        if len(holders) > 1:
            raise ConflictError(
                "Duty position has more than one holder at the requested instant",
                code=OVERLAPPING_ASSIGNMENT,
            )
        return holders[0].user_id

    def holder_history(self) -> list[DutyPositionAssignment]:
        return sorted(self.assignments, key=lambda assignment: assignment.started_at)

    def is_vacant(self, at: datetime) -> bool:
        return self.current_holder(at) is None
