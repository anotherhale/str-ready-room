"""Squadron aggregate: membership lifecycle, teams, and duty positions."""

from .entities import (
    INVALID_TRANSITION,
    LAST_ADMINISTRATOR,
    Membership,
    Squadron,
    ensure_not_last_administrator,
)
from .enums import MembershipStatus, SquadronRole
from .teams import (
    INVALID_ASSIGNMENT,
    NO_ACTIVE_ASSIGNMENT,
    OVERLAPPING_ASSIGNMENT,
    DutyPosition,
    DutyPositionAssignment,
    Team,
    TeamMembership,
)

__all__ = [
    "INVALID_ASSIGNMENT",
    "INVALID_TRANSITION",
    "LAST_ADMINISTRATOR",
    "NO_ACTIVE_ASSIGNMENT",
    "OVERLAPPING_ASSIGNMENT",
    "DutyPosition",
    "DutyPositionAssignment",
    "Membership",
    "MembershipStatus",
    "Squadron",
    "SquadronRole",
    "Team",
    "TeamMembership",
    "ensure_not_last_administrator",
]
