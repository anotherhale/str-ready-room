"""ASK GOOSE endpoints: status, grounded question answering, and decisions."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ...application.dto.decision_audit import DecisionAuditRecord
from ...application.dto.decisioning import DecisionProvenance
from ...application.dto.jev import IntentRouting
from ...schemas.requests import JevAskRequest, JevIntentRequest, JevProposalRequest
from ...schemas.responses import (
    JevAnswerResponse,
    JevCitationResponse,
    JevDecisionAuditListResponse,
    JevDecisionAuditRecordResponse,
    JevDecisionAuditResponse,
    JevDecisionProvenanceResponse,
    JevDecisionStatusResponse,
    JevIntentRoutingResponse,
    JevProposalResponse,
    JevStatusResponse,
    JevWithheldFieldResponse,
)
from ..dependencies import ContainerDep, CurrentPrincipal

router = APIRouter(prefix="/jev", tags=["ask-goose"])


def _provenance_response(provenance: DecisionProvenance) -> JevDecisionProvenanceResponse:
    return JevDecisionProvenanceResponse(
        decision_type=provenance.decision_type,
        context_hash=provenance.context_hash,
        context_schema_version=provenance.context_schema_version,
        classification_ceiling=provenance.classification_ceiling,
        provider=provenance.provider,
        provider_version=provenance.provider_version,
        contract_version=provenance.contract_version,
        confidence=provenance.confidence,
        threshold=provenance.threshold,
        policy_version=provenance.policy_version,
        timeout_seconds=provenance.timeout_seconds,
        outcome=provenance.outcome,
        abstention_reason=provenance.abstention_reason,
        latency_ms=provenance.latency_ms,
        correlation_id=provenance.correlation_id,
        excluded_fields=list(provenance.excluded_fields),
        over_cap_fields=list(provenance.over_cap_fields),
        withheld_fields=[
            JevWithheldFieldResponse(name=withheld.name, reason=withheld.reason.value)
            for withheld in provenance.withheld_fields
        ],
        resource_refs=list(provenance.resource_refs),
    )


def _routing_response(routing: IntentRouting) -> JevIntentRoutingResponse:
    return JevIntentRoutingResponse(
        intent=routing.intent,
        source=routing.source,
        confidence=routing.confidence,
        abstention_reason=routing.abstention_reason,
        provenance=(
            _provenance_response(routing.provenance)
            if routing.provenance is not None
            else None
        ),
        audit=(
            JevDecisionAuditResponse(
                persisted=routing.audit.persisted,
                audit_id=routing.audit.audit_id,
                failure=routing.audit.failure,
            )
            if routing.audit is not None
            else None
        ),
    )


def _audit_record_response(record: DecisionAuditRecord) -> JevDecisionAuditRecordResponse:
    return JevDecisionAuditRecordResponse(
        audit_id=record.audit_id,
        recorded_at=record.recorded_at,
        squadron_id=record.squadron_id,
        provenance=_provenance_response(record.provenance),
    )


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
                owner_id=citation.owner_id,
            )
            for citation in result.citations
        ],
        provider=result.provider,
        provider_kind=result.provider_kind,
        grounded=result.grounded,
        warnings=list(result.warnings),
        context_summary=result.context_summary,
        detail=result.detail,
        routing=_routing_response(result.routing) if result.routing is not None else None,
    )


@router.get("/decisions/status", response_model=JevDecisionStatusResponse)
def get_decision_status(
    container: ContainerDep,
    principal: CurrentPrincipal,
) -> JevDecisionStatusResponse:
    status = container.jev_decisions.status(principal)
    return JevDecisionStatusResponse(
        available=status.available,
        enabled=status.enabled,
        provider=status.provider,
        provider_version=status.provider_version,
        provider_kind=status.provider_kind,
        detail=status.detail,
    )


@router.post("/decisions/intent", response_model=JevIntentRoutingResponse)
def route_intent(
    payload: JevIntentRequest,
    container: ContainerDep,
    principal: CurrentPrincipal,
) -> JevIntentRoutingResponse:
    routing = container.jev_decisions.route_intent(principal, payload.question)
    return _routing_response(routing)


@router.get("/decisions/audit", response_model=JevDecisionAuditListResponse)
def list_decision_audit(
    container: ContainerDep,
    principal: CurrentPrincipal,
    limit: int = Query(50, ge=1, le=200),
    decision_type: str | None = Query(None),
) -> JevDecisionAuditListResponse:
    records = container.decision_audit.list_recent(
        principal, limit=limit, decision_type=decision_type
    )
    return JevDecisionAuditListResponse(
        records=[_audit_record_response(record) for record in records],
        count=len(records),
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
                owner_id=citation.owner_id,
            )
            for citation in proposal.citations
        ],
        persisted=proposal.persisted,
        requires_approval=proposal.requires_approval,
    )
