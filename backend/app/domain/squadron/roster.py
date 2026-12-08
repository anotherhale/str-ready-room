"""Read model for the squadron roster used by ASK GOOSE.

This is a projection, not an aggregate: it is assembled by a scoped repository
from membership, team, and duty-position rows and never mutates them.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class RosterMember:
    user_id: str
    display_name: str
    role: str
    team_ids: tuple[str, ...] = ()
    duty_position_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class RosterTeam:
    id: str
    name: str
    member_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class RosterDutyPosition:
    id: str
    name: str
    team_id: str | None = None
    holder_id: str | None = None


@dataclass(frozen=True)
class SquadronRoster:
    squadron_id: str
    squadron_name: str
    members: tuple[RosterMember, ...] = ()
    teams: tuple[RosterTeam, ...] = ()
    duty_positions: tuple[RosterDutyPosition, ...] = ()
    warnings: tuple[str, ...] = field(default_factory=tuple)

    def member(self, user_id: str) -> RosterMember | None:
        return next((m for m in self.members if m.user_id == user_id), None)

    def team(self, team_id: str) -> RosterTeam | None:
        return next((t for t in self.teams if t.id == team_id), None)

    def position(self, position_id: str) -> RosterDutyPosition | None:
        return next((p for p in self.duty_positions if p.id == position_id), None)

    def label_for_user(self, user_id: str) -> str:
        member = self.member(user_id)
        return member.display_name if member else user_id
