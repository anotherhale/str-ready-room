"""ASK GOOSE endpoints: status and grounded question answering."""
from __future__ import annotations

from fastapi import APIRouter

from ...schemas.requests import JevAskRequest, JevProposalRequest
from ...schemas.responses import (
    JevAnswerResponse,
    JevCitationResponse,
    JevProposalResponse,
    JevStatusResponse,
)
from ..dependencies import ContainerDep, CurrentPrincipal

router = APIRouter(prefix="/jev", tags=["ask-goose"])


@router.get("/status", response_model=JevStatusResponse)
def get_status(container: ContainerDep) -> JevStatusResponse:
    status = container.jev.status()
    return JevStatusResponse(
        available=status.available,
        provider=status.provider,
        provider_kind=status.provider_kind,
        detail=status.detail,
    )


@router.post("/ask", response_model=JevAnswerResponse)
def ask(payload: JevAskRequest, container: ContainerDep, principal: CurrentPrincipal) -> JevAnswerResponse:
    result = container.jev.ask(
        principal,
        payload.question,
        [turn.model_dump() for turn in payload.history],
    )
    return JevAnswerResponse(
        available=result.available,
        answer=result.answer,
        citations=[
            JevCitationResponse(
                citation_id=citation.citation_id,
                kind=citation.kind,
                id=citation.id,
                title=citation.title,
                detail=citation.detail,
                task_id=citation.task_id,
            )
            for citation in result.citations
        ],
        provider=result.provider,
        provider_kind=result.provider_kind,
        grounded=result.grounded,
        warnings=list(result.warnings),
        context_summary=result.context_summary,
        detail=result.detail,
    )


@router.post("/proposals", response_model=JevProposalResponse)
def propose(
    payload: JevProposalRequest,
    container: ContainerDep,
    principal: CurrentPrincipal,
) -> JevProposalResponse:
    proposal = container.jev_proposals.propose(
        principal,
        kind=payload.kind,
        task_id=payload.task_id,
        assignee_id=payload.assignee_id,
        duty_position_id=payload.duty_position_id,
        title=payload.title,
        category=payload.category,
        due_date=payload.due_date.isoformat() if payload.due_date else None,
        rationale=payload.rationale,
    )
    return JevProposalResponse(
        proposal_id=proposal.proposal_id,
        kind=proposal.kind,
        summary=proposal.summary,
        change=proposal.change,
        rationale=proposal.rationale,
        citations=[
            JevCitationResponse(
                citation_id=citation.citation_id,
                kind=citation.kind,
                id=citation.id,
                title=citation.title,
                detail=citation.detail,
                task_id=citation.task_id,
            )
            for citation in proposal.citations
        ],
        persisted=proposal.persisted,
        requires_approval=proposal.requires_approval,
    )
