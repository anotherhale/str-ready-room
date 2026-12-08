"""Deterministic, offline decision provider used by demos and tests.

This is a real second adapter, not a mock.  It applies a visible rule and
abstains whenever that rule cannot produce a defensible answer:

* a **choice** question picks the lexicographically first candidate at low
  confidence — an arbitrary but stable tie-break, not a claim of merit, so any
  sensible threshold turns it into an abstention;
* a **score** question answers the midpoint, which carries no lean.

Every answer therefore carries low confidence by default.  With any caller
threshold above it, the honest result is an abstention and deterministic
behaviour resumes.
"""
from __future__ import annotations

from ...domain.decisioning.decision import (
    AbstentionReason,
    Decision,
    DecisionOutcome,
    DecisionRequest,
)

DEFAULT_CONFIDENCE = 0.1
PROVIDER_NAME = "fake"
PROVIDER_VERSION = "1.0"


class FakeDecisionProvider:
    """Deterministic provider for tests, offline demos, and the disabled path."""

    def __init__(self, *, confidence: float = DEFAULT_CONFIDENCE) -> None:
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
            raise ValueError("confidence must be a number")
        if not 0.0 <= float(confidence) <= 1.0:
            raise ValueError("confidence must be between 0.0 and 1.0")
        self._confidence = float(confidence)

    @property
    def name(self) -> str:
        return PROVIDER_NAME

    @property
    def version(self) -> str:
        return PROVIDER_VERSION

    def decide(self, request: DecisionRequest) -> Decision:
        if not request.state:
            return Decision.abstain(request.kind, AbstentionReason.INSUFFICIENT_CONTEXT)
        if request.kind.is_choice:
            if not request.candidates:
                return Decision.abstain(request.kind, AbstentionReason.INSUFFICIENT_CONTEXT)
            return Decision(
                kind=request.kind,
                outcome=DecisionOutcome.DECIDED,
                confidence=self._confidence,
                choice=min(request.candidates),
                rationale="fake provider: stable lexical tie-break",
            )

        return Decision(
            kind=request.kind,
            outcome=DecisionOutcome.DECIDED,
            confidence=self._confidence,
            score=0.5,
            rationale="fake provider: no signal",
        )


__all__ = ["DEFAULT_CONFIDENCE", "FakeDecisionProvider", "PROVIDER_NAME", "PROVIDER_VERSION"]
