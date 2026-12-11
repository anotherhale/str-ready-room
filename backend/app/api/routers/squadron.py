"""Squadron View endpoints: overview/roster and member-associated tasks."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ...schemas.responses import SquadronMemberTasksResponse, SquadronOverviewResponse
from ..dependencies import ContainerDep, CurrentPrincipal

router = APIRouter(prefix="/squadron", tags=["squadron"])


@router.get("", response_model=SquadronOverviewResponse)
def get_squadron_overview(
    container: ContainerDep, principal: CurrentPrincipal
) -> SquadronOverviewResponse:
    return SquadronOverviewResponse.model_validate(
        container.squadron_view.build_overview(principal)
    )


@router.get("/members/{user_id}/tasks", response_model=SquadronMemberTasksResponse)
def get_member_tasks(
    user_id: str,
    container: ContainerDep,
    principal: CurrentPrincipal,
    status_filter: str = Query(default="open", alias="status"),
    overdue: bool = Query(default=False),
) -> SquadronMemberTasksResponse:
    return SquadronMemberTasksResponse.model_validate(
        container.squadron_view.member_tasks(
            principal, user_id, status=status_filter, overdue=overdue
        )
    )
