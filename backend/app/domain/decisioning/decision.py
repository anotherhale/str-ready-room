"""Vendor-neutral structured decisioning: bounded judgment, never authority.

A decision is an advisory, bounded, structured opinion.  The contract has no
field that can name a permission, a principal, a scope, or an executable action,
so there is nothing in it that could be mistaken for authority.  The application
owns acceptance thresholds, validation, authorization, and execution.

Abstention is a first-class outcome.  A disabled, broken, malformed, or unsure
provider produces ``DecisionOutcome.ABSTAINED`` with a named reason; callers
fall back to deterministic behaviour.  Failing closed is expressed by *not
deciding*, never by deciding "allow".
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar

from ..shared.errors import ValidationError
from .context import (
    CONTEXT_SCHEMA_VERSION,
    DEFAULT_CEILING,
    ApprovedState,
    ContextEnvelope,
    ContextHash,
    WithheldField,
    WithholdingReason,
)

DECISION_CONTRACT_VERSION = "1.0"

MAX_CANDIDATES = 50
MAX_CANDIDATE_LENGTH = 120
MAX_RATIONALE_LENGTH = 400
MAX_CORRELATION_LENGTH = 120
MAX_PROVIDER_NAME_LENGTH = 80
MAX_PROVIDER_VERSION_LENGTH = 40
MAX_RESOURCE_REFS = 20
MAX_RESOURCE_REF_LENGTH = 160

#: A decision is a bounded advisory, so it has a deadline as well as a shape.
#: Adapters must honour this; the service also discards a late answer so a slow
#: provider cannot turn into a stale decision.
DEFAULT_TIMEOUT_SECONDS = 20.0
MAX_TIMEOUT_SECONDS = 120.0

_PROVIDER_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
_PROVIDER_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")


def validate_provider_name(value: object) -> str:
    """Check a provider-supplied name is a bounded telemetry identifier."""
    if not isinstance(value, str):
        raise ValidationError("provider name must be a string")
    if not value:
        raise ValidationError("provider name must not be empty")
    if len(value) > MAX_PROVIDER_NAME_LENGTH:
        raise ValidationError(f"provider name may be at most {MAX_PROVIDER_NAME_LENGTH} characters")
    if not _PROVIDER_NAME_RE.fullmatch(value):
        raise ValidationError(
            "provider name must be a lowercase identifier of [a-z0-9._-], "
            "starting with a letter or digit"
        )
    return value


def validate_provider_version(value: object) -> str:
    """Check a provider-supplied version is a bounded, log-safe identifier."""
    if not isinstance(value, str):
        raise ValidationError("provider version must be a string")
    if not value:
        raise ValidationError("provider version must not be empty")
    if len(value) > MAX_PROVIDER_VERSION_LENGTH:
        raise ValidationError(
            f"provider version may be at most {MAX_PROVIDER_VERSION_LENGTH} characters"
        )
    if not _PROVIDER_VERSION_RE.fullmatch(value):
        raise ValidationError("provider version must be an identifier of [A-Za-z0-9._+-]")
    return value


class DecisionKind(StrEnum):
    """The finite set of questions the application may ask.

    The set is closed on purpose: a new decision type is a code change that names
    its output shape, so a provider cannot invent a kind the application has no
    rule for.
    """

    INTENT_ROUTING = "intent_routing"
    WORK_CLASSIFICATION = "work_classification"
    CANDIDATE_SELECTION = "candidate_selection"
    RELEVANCE = "relevance"
    COMPLETENESS = "completeness"
    RISK_SCORE = "risk_score"

    @property
    def is_choice(self) -> bool:
        return self in _CHOICE_KINDS

    @property
    def is_score(self) -> bool:
        return self in _SCORE_KINDS


_CHOICE_KINDS: frozenset[DecisionKind] = frozenset(
    {
        DecisionKind.INTENT_ROUTING,
        DecisionKind.WORK_CLASSIFICATION,
        DecisionKind.CANDIDATE_SELECTION,
    }
)

_SCORE_KINDS: frozenset[DecisionKind] = frozenset(
    {
        DecisionKind.RELEVANCE,
        DecisionKind.COMPLETENESS,
        DecisionKind.RISK_SCORE,
    }
)


class DecisionOutcome(StrEnum):
    """Whether the provider reached a usable answer."""

    DECIDED = "decided"
    ABSTAINED = "abstained"


class AbstentionReason(StrEnum):
    """Why a decision carries no opinion."""

    #: The feature flag is off; deterministic behaviour applies.
    DISABLED = "disabled"
    #: The provider raised, timed out, or was unreachable.
    PROVIDER_ERROR = "provider_error"
    #: The provider answered with a shape this contract does not allow.
    MALFORMED_OUTPUT = "malformed_output"
    #: The provider answered, but below the application's threshold.
    LOW_CONFIDENCE = "low_confidence"
    #: The provider had too little authorised context to judge.
    INSUFFICIENT_CONTEXT = "insufficient_context"
    #: The application has no policy for this decision kind.
    UNSUPPORTED_DECISION = "unsupported_decision"
    #: The provider declined to answer; a legal, explicit refusal.
    PROVIDER_REFUSED = "provider_refused"


@dataclass(frozen=True, slots=True)
class DecisionRequest:
    """A bounded question for a decision provider."""

    kind: DecisionKind
    context_hash: ContextHash
    candidates: tuple[str, ...] = ()
    correlation_id: str | None = None
    state: ApprovedState | None = None
    excluded_context_fields: tuple[str, ...] = ()
    over_cap_context_fields: tuple[str, ...] = ()
    withheld_fields: tuple[WithheldField, ...] = ()
    resource_refs: tuple[str, ...] = ()
    context_schema_version: str = CONTEXT_SCHEMA_VERSION
    classification_ceiling: str = DEFAULT_CEILING.value
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS

    contract_version: ClassVar[str] = DECISION_CONTRACT_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.kind, DecisionKind):
            raise ValidationError("decision kind must be a DecisionKind")
        if not isinstance(self.context_hash, ContextHash):
            raise ValidationError(
                "context_hash must be a ContextHash minted by a ContextEnvelope, "
                "not a caller-assembled string"
            )
        if self.state is not None and not isinstance(self.state, ApprovedState):
            raise ValidationError(
                "state must be an ApprovedState minted by a ContextEnvelope, "
                "not a caller-assembled string"
            )
        if self.kind.is_choice:
            if not self.candidates:
                raise ValidationError(f"{self.kind.value} requires at least one candidate")
        elif self.candidates:
            raise ValidationError(f"{self.kind.value} does not take candidates")

        if len(self.candidates) > MAX_CANDIDATES:
            raise ValidationError(f"at most {MAX_CANDIDATES} candidates are allowed")
        seen: set[str] = set()
        for candidate in self.candidates:
            if not isinstance(candidate, str) or not candidate.strip():
                raise ValidationError("candidates must be non-empty strings")
            if len(candidate) > MAX_CANDIDATE_LENGTH:
                raise ValidationError(
                    f"a candidate may be at most {MAX_CANDIDATE_LENGTH} characters"
                )
            if candidate in seen:
                raise ValidationError(f"duplicate candidate: {candidate!r}")
            seen.add(candidate)

        if self.correlation_id is not None and len(self.correlation_id) > MAX_CORRELATION_LENGTH:
            raise ValidationError(
                f"correlation_id may be at most {MAX_CORRELATION_LENGTH} characters"
            )

        if isinstance(self.timeout_seconds, bool) or not isinstance(
            self.timeout_seconds, (int, float)
        ):
            raise ValidationError("timeout_seconds must be a number")
        if not 0.0 < float(self.timeout_seconds) <= MAX_TIMEOUT_SECONDS:
            raise ValidationError(
                f"timeout_seconds must be greater than 0 and at most {MAX_TIMEOUT_SECONDS}"
            )

        stray = set(self.over_cap_context_fields) - set(self.excluded_context_fields)
        if stray:
            raise ValidationError(
                f"over-cap context fields must also be excluded context fields: {sorted(stray)!r}"
            )

        withheld_by_name: dict[str, WithholdingReason] = {}
        for withheld in self.withheld_fields:
            if not isinstance(withheld, WithheldField):
                raise ValidationError("withheld_fields must contain WithheldField values")
            if withheld.name in withheld_by_name:
                raise ValidationError(f"duplicate withheld field: {withheld.name!r}")
            withheld_by_name[withheld.name] = withheld.reason
        if set(withheld_by_name) != set(self.excluded_context_fields):
            raise ValidationError(
                "withheld_fields must describe exactly the excluded context fields"
            )
        over_cap = set(self.over_cap_context_fields)
        for name, reason in withheld_by_name.items():
            expected = (
                WithholdingReason.OVER_CAP
                if name in over_cap
                else WithholdingReason.ABOVE_CEILING
            )
            if reason is not expected:
                raise ValidationError(
                    f"withholding reason for {name!r} must be {expected.value!r}"
                )

        if len(self.resource_refs) > MAX_RESOURCE_REFS:
            raise ValidationError(f"at most {MAX_RESOURCE_REFS} resource references are allowed")
        for ref in self.resource_refs:
            if not isinstance(ref, str) or not ref.strip():
                raise ValidationError("resource references must be non-empty strings")
            if len(ref) > MAX_RESOURCE_REF_LENGTH:
                raise ValidationError(
                    f"a resource reference may be at most {MAX_RESOURCE_REF_LENGTH} characters"
                )

        if not isinstance(self.context_schema_version, str) or not self.context_schema_version.strip():
            raise ValidationError("a context schema version must be a non-empty string")
        if not isinstance(self.classification_ceiling, str) or not self.classification_ceiling.strip():
            raise ValidationError("a classification ceiling must be a non-empty string")

    @classmethod
    def from_context(
        cls,
        kind: DecisionKind,
        envelope: ContextEnvelope,
        *,
        candidates: tuple[str, ...] = (),
        correlation_id: str | None = None,
        resource_refs: tuple[str, ...] = (),
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> DecisionRequest:
        """Build a request from a classified envelope.

        This is the only sanctioned way to turn context into a question: it
        guarantees the hash the provider sees was computed over content an
        envelope approved.
        """
        if not isinstance(envelope, ContextEnvelope):
            raise ValidationError("a decision request requires a ContextEnvelope")
        return cls(
            kind=kind,
            context_hash=envelope.context_hash,
            candidates=candidates,
            correlation_id=correlation_id,
            state=envelope.approved_state,
            excluded_context_fields=envelope.excluded_field_names,
            over_cap_context_fields=envelope.over_cap_field_names,
            withheld_fields=envelope.withheld_fields,
            resource_refs=resource_refs,
            context_schema_version=envelope.schema_version,
            classification_ceiling=envelope.ceiling.value,
            timeout_seconds=timeout_seconds,
        )


@dataclass(frozen=True, slots=True)
class Decision:
    """A provider's bounded, advisory answer."""

    kind: DecisionKind
    outcome: DecisionOutcome
    confidence: float
    choice: str | None = None
    score: float | None = None
    rationale: str = ""
    reason: AbstentionReason | None = None
    #: Optional structured evidence: the provider's distribution over the
    #: offered candidates (choice) or rubric levels (score).  Advisory only;
    #: it names no permission, principal, or action.  Empty when not supplied.
    probabilities: tuple[tuple[str, float], ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.kind, DecisionKind):
            raise ValidationError("decision kind must be a DecisionKind")
        if not isinstance(self.outcome, DecisionOutcome):
            raise ValidationError("decision outcome must be a DecisionOutcome")
        if isinstance(self.confidence, bool) or not isinstance(self.confidence, (int, float)):
            raise ValidationError("confidence must be a number")
        if not 0.0 <= float(self.confidence) <= 1.0:
            raise ValidationError("confidence must be between 0.0 and 1.0")
        if not isinstance(self.rationale, str):
            raise ValidationError("rationale must be a string")
        if len(self.rationale) > MAX_RATIONALE_LENGTH:
            raise ValidationError(f"rationale may be at most {MAX_RATIONALE_LENGTH} characters")

        if self.outcome is DecisionOutcome.ABSTAINED:
            if not isinstance(self.reason, AbstentionReason):
                raise ValidationError("an abstention reason must be an AbstentionReason")
            if self.choice is not None or self.score is not None:
                raise ValidationError("an abstention carries no choice and no score")
            if self.probabilities:
                raise ValidationError("an abstention carries no probabilities")
            return

        if self.reason is not None:
            raise ValidationError("a decided outcome must not carry an abstention reason")
        if self.kind.is_choice:
            if self.choice is None:
                raise ValidationError(f"{self.kind.value} must supply a choice")
            if self.score is not None:
                raise ValidationError(f"{self.kind.value} must not supply a score")
        else:
            if self.score is None:
                raise ValidationError(f"{self.kind.value} must supply a score")
            if self.choice is not None:
                raise ValidationError(f"{self.kind.value} must not supply a choice")
            if isinstance(self.score, bool) or not isinstance(self.score, (int, float)):
                raise ValidationError("score must be a number")
            if not 0.0 <= float(self.score) <= 1.0:
                raise ValidationError("score must be between 0.0 and 1.0")

        self._validate_probabilities()

    def _validate_probabilities(self) -> None:
        if len(self.probabilities) > MAX_CANDIDATES:
            raise ValidationError(f"at most {MAX_CANDIDATES} probabilities are allowed")
        seen: set[str] = set()
        for entry in self.probabilities:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise ValidationError("probabilities must be (label, value) pairs")
            label, value = entry
            if not isinstance(label, str) or not label:
                raise ValidationError("probability labels must be non-empty strings")
            if label in seen:
                raise ValidationError(f"duplicate probability label: {label!r}")
            seen.add(label)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValidationError("probability values must be numbers")
            if not 0.0 <= float(value) <= 1.0:
                raise ValidationError("probability values must be between 0.0 and 1.0")

    @classmethod
    def abstain(
        cls,
        kind: DecisionKind,
        reason: AbstentionReason,
        *,
        confidence: float = 0.0,
    ) -> Decision:
        return cls(kind=kind, outcome=DecisionOutcome.ABSTAINED, confidence=confidence, reason=reason)


def validate_against(request: DecisionRequest, decision: Decision) -> None:
    """Check a decision against the question that produced it.

    Raises ``ValidationError`` when the provider answered a different kind than
    it was asked, or named a choice the caller never offered.  The service
    downgrades both to ``MALFORMED_OUTPUT`` rather than propagating an answer
    nobody can safely act on.
    """
    if decision.kind is not request.kind:
        raise ValidationError(
            f"provider answered {decision.kind.value} for a {request.kind.value} request"
        )
    if decision.outcome is DecisionOutcome.DECIDED and request.kind.is_choice:
        if decision.choice not in request.candidates:
            raise ValidationError(
                f"choice {decision.choice!r} is not one of the offered candidates"
            )
        offered = set(request.candidates)
        for label, _value in decision.probabilities:
            if label not in offered:
                raise ValidationError(
                    f"probability label {label!r} is not one of the offered candidates"
                )


__all__ = [
    "DECISION_CONTRACT_VERSION",
    "DEFAULT_TIMEOUT_SECONDS",
    "MAX_TIMEOUT_SECONDS",
    "MAX_CANDIDATES",
    "MAX_CANDIDATE_LENGTH",
    "MAX_CORRELATION_LENGTH",
    "MAX_PROVIDER_NAME_LENGTH",
    "MAX_PROVIDER_VERSION_LENGTH",
    "MAX_RATIONALE_LENGTH",
    "MAX_RESOURCE_REFS",
    "MAX_RESOURCE_REF_LENGTH",
    "AbstentionReason",
    "Decision",
    "DecisionKind",
    "DecisionOutcome",
    "DecisionRequest",
    "validate_against",
    "validate_provider_name",
    "validate_provider_version",
]
