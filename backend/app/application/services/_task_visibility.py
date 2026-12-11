"""Build the repository visibility criteria from one resolved principal.

Both the squadron view and the ASK GOOSE context assembler use this function so
task visibility is computed in exactly one place (ADR-006 §8).
"""
from __future__ import annotations

from ...domain.identity.principal import Principal
from ...domain.squadron.roster import SquadronRoster
from ..ports.persistence import TaskVisibilityCriteria


def visibility_for(roster: SquadronRoster, principal: Principal) -> TaskVisibilityCriteria:
    member = roster.member(principal.id)
    return TaskVisibilityCriteria(
        squadron_id=roster.squadron_id,
        actor_id=principal.id,
        actor_team_ids=frozenset(member.team_ids) if member else frozenset(),
        actor_duty_position_ids=(
            frozenset(member.duty_position_ids) if member else frozenset()
        ),
    )
