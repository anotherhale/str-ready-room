"""ASK GOOSE intent routing: the first bounded decision use case.

This is the only place ASK GOOSE asks a decision provider a question.  It builds
the smallest envelope it can — the current question, classified ``INTERNAL`` and
bounded by the field cap — and never the conversation history or the squadron
context.  An over-cap question is withheld, not truncated, so the provider sees
no approved context and must abstain.  The result is advisory: the application
accepts it only when it is a decided, offered candidate, and otherwise falls
back to a deterministic keyword map so ASK GOOSE keeps working with decisioning
disabled or unavailable.

The decision provider sees no principal, repository, or permission.  Authorization
is checked here, in the use case, before any provider call.
"""
from __future__ import annotations

from ...domain.authorization.permissions import Permission
from ...domain.decisioning.context import ContextEnvelope, DataClassification
from ...domain.decisioning.decision import (
    DEFAULT_TIMEOUT_SECONDS,
    DecisionKind,
    DecisionRequest,
)
from ...domain.shared.errors import AuthorizationError, ValidationError
from ..dto.decision_audit import (
    AUDIT_FAILURE_NOT_CONFIGURED,
    AuditWriteResult,
)
from ..dto.decisioning import DecisionEvaluation, DecisionStatus
from ..dto.jev import IntentRouting
from ..ports.clock import IdGenerator
from ..ports.identity import AuthorizationPort
from .decision_audit import DecisionAuditService
from .decision_service import DecisionService

MAX_ROUTING_QUESTION_CHARS = 1_000

INTENT_OVERVIEW = "overview"
INTENT_CANDIDATES: tuple[str, ...] = (
    "administrative_load",
    "streamline",
    "delegation",
    "capacity",
    INTENT_OVERVIEW,
)

#: Application-owned deterministic fallback.  It is deliberately simple and
#: visible so a reviewer can see exactly what happens when no decision is made.
_INTENT_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "administrative_load",
        ("administrative", "mission-critical", "mission critical", "admin work", "spending"),
    ),
    ("streamline", ("streamline", "top three", "process", "improve", "bottleneck")),
    ("delegation", ("delegate", "delegat", "hand off", "assign to", "my squad")),
    ("capacity", ("capacity", "more work", "workload", "bandwidth", "who appears")),
)


def fallback_intent(question: str) -> str:
    """Deterministic intent mapping used when no decision is accepted."""
    lowered = question.casefold()
    for intent, words in _INTENT_RULES:
        if any(word in lowered for word in words):
            return intent
    return INTENT_OVERVIEW


class JevDecisionService:
    """Route an ASK GOOSE question with advisory decision intelligence."""

    def __init__(
        self,
        decisions: DecisionService,
        authorizer: AuthorizationPort,
        ids: IdGenerator,
        *,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
        audit: DecisionAuditService | None = None,
    ) -> None:
        self._decisions = decisions
        self._authorizer = authorizer
        self._ids = ids
        self._timeout_seconds = timeout_seconds
        self._audit = audit

    @property
    def decisions(self) -> DecisionService:
        return self._decisions

    def status(self, principal) -> DecisionStatus:  # noqa: ANN001
        self._require_read(principal)
        return self._decisions.status()

    def _require_read(self, principal) -> None:  # noqa: ANN001
        decision = self._authorizer.authorize(principal, Permission.JEV_READ)
        if not decision.allowed:
            raise AuthorizationError(decision.reason, code=decision.code)

    def route_intent(self, principal, question: str) -> IntentRouting:  # noqa: ANN001
        self._require_read(principal)

        cleaned = " ".join((question or "").split())
        if len(cleaned) < 3:
            raise ValidationError("Ask a question of at least three characters")
        if len(cleaned) > MAX_ROUTING_QUESTION_CHARS:
            raise ValidationError(
                f"Question must be {MAX_ROUTING_QUESTION_CHARS} characters or fewer"
            )

        envelope = ContextEnvelope.from_candidates(
            [("question", DataClassification.INTERNAL, cleaned)]
        )
        request = DecisionRequest.from_context(
            DecisionKind.INTENT_ROUTING,
            envelope,
            candidates=INTENT_CANDIDATES,
            correlation_id=self._ids.new_id(),
            timeout_seconds=self._timeout_seconds,
        )
        evaluation = self._decisions.evaluate(request)
        audit = self._submit_for_audit(principal, evaluation)
        return self._routing(cleaned, evaluation, audit)

    def _submit_for_audit(self, principal, evaluation: DecisionEvaluation) -> AuditWriteResult | None:  # noqa: ANN001
        # ``provider_name == "none"`` means no provider was consulted (decisioning
        # disabled or unconfigured), so there is no evaluation to audit.  An
        # unwired audit service must not be reported as a failed write for a
        # feature that never ran.
        if evaluation.provider_name == "none":
            return None
        if self._audit is None:
            return AuditWriteResult.not_persisted(AUDIT_FAILURE_NOT_CONFIGURED)
        return self._audit.record(principal, evaluation)

    @staticmethod
    def _routing(
        question: str,
        evaluation: DecisionEvaluation,
        audit: AuditWriteResult | None = None,
    ) -> IntentRouting:
        provenance = evaluation.provenance()
        if evaluation.is_decided and evaluation.choice in INTENT_CANDIDATES:
            return IntentRouting(
                intent=evaluation.choice,
                source="decision",
                confidence=evaluation.confidence,
                abstention_reason=None,
                distribution=evaluation.probabilities,
                provenance=provenance,
                audit=audit,
            )
        return IntentRouting(
            intent=fallback_intent(question),
            source="abstained" if evaluation.abstention_reason is not None else "fallback",
            confidence=evaluation.confidence if evaluation.is_decided else None,
            abstention_reason=(
                evaluation.abstention_reason.value
                if evaluation.abstention_reason is not None
                else None
            ),
            provenance=provenance,
            audit=audit,
        )


__all__ = [
    "INTENT_CANDIDATES",
    "INTENT_OVERVIEW",
    "JevDecisionService",
    "fallback_intent",
]
