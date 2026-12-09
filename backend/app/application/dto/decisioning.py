"""Application-owned decision policy, evaluation, and provenance types.

The provider reports confidence; the application owns the acceptance threshold.
Thresholds are per decision kind, versioned, and recorded with every result, so a
decision can be explained without retaining the context that produced it.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from ...domain.decisioning.context import WithheldField
from ...domain.decisioning.decision import (
    AbstentionReason,
    Decision,
    DecisionKind,
    DecisionOutcome,
)
from ...domain.shared.errors import ValidationError

DEFAULT_MIN_CONFIDENCE = 0.5
DEFAULT_POLICY_VERSION = "1.0"
#: Bounded to the audit column width (``decision_audit_records.policy_version``
#: is ``String(120)``) so a policy-version change can never make a valid
#: evaluation fail to persist on a width-enforcing dialect.
MAX_POLICY_VERSION_CHARS = 120
#: Bounded to the audit column width (``decision_audit_records.chosen_value`` is
#: ``String(120)``) and to the decision candidate maximum, so an accepted option
#: can never fail to persist on a width-enforcing dialect.
MAX_CHOSEN_VALUE_CHARS = 120

#: The fixed candidate set offered for intent routing.  This is the single
#: canonical definition: the use case passes it to the provider and the audit
#: write boundary re-checks membership against it.
INTENT_CANDIDATES: tuple[str, ...] = (
    "administrative_load",
    "streamline",
    "delegation",
    "capacity",
    "overview",
)

#: The closed candidate set for each choice decision kind that has a fixed set.
#: A choice kind absent from this mapping has no fixed closed set, so the audit
#: write boundary fails closed rather than persisting unbounded provider text.
CHOICE_CLOSED_SETS: Mapping[DecisionKind, frozenset[str]] = {
    DecisionKind.INTENT_ROUTING: frozenset(INTENT_CANDIDATES),
}


def closed_candidates(kind: DecisionKind) -> frozenset[str] | None:
    """Return the fixed closed candidate set for a choice kind, or ``None``.

    ``None`` means the kind has no application-defined closed set, so a decided
    choice for it cannot be audited without risking free-text ``chosen_value``.
    """
    return CHOICE_CLOSED_SETS.get(kind)


@dataclass(frozen=True, slots=True)
class DecisionPolicy:
    """Application-owned acceptance rules.

    Thresholds are deliberately provisional: a provider's confidence is not
    assumed calibrated, and a production threshold needs evaluation evidence.
    """

    thresholds: Mapping[DecisionKind, float] = field(default_factory=dict)
    default_threshold: float = DEFAULT_MIN_CONFIDENCE
    policy_version: str = DEFAULT_POLICY_VERSION
    #: Deny-by-default: a decision kind must be opted in by policy.  Only the
    #: wired use case is enabled until a new one is deliberately added.
    supported_kinds: frozenset[DecisionKind] = field(
        default_factory=lambda: frozenset({DecisionKind.INTENT_ROUTING})
    )

    def __post_init__(self) -> None:
        if not isinstance(self.policy_version, str) or not self.policy_version.strip():
            raise ValidationError("a decision policy version must be a non-empty string")
        if len(self.policy_version) > MAX_POLICY_VERSION_CHARS:
            raise ValidationError(
                f"policy_version must be {MAX_POLICY_VERSION_CHARS} characters or fewer"
            )
        _validate_threshold(self.default_threshold, "default_threshold")
        for kind, threshold in self.thresholds.items():
            if not isinstance(kind, DecisionKind):
                raise ValidationError("decision thresholds must be keyed by DecisionKind")
            _validate_threshold(threshold, f"threshold for {kind.value}")
        if not isinstance(self.supported_kinds, frozenset):
            raise ValidationError("supported_kinds must be a frozenset of DecisionKind")
        for kind in self.supported_kinds:
            if not isinstance(kind, DecisionKind):
                raise ValidationError("supported_kinds must contain only DecisionKind values")

    def threshold_for(self, kind: DecisionKind) -> float:
        return float(self.thresholds.get(kind, self.default_threshold))

    def is_supported(self, kind: DecisionKind) -> bool:
        return kind in self.supported_kinds


def _validate_threshold(value: object, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"{label} must be a number")
    if not 0.0 <= float(value) <= 1.0:
        raise ValidationError(f"{label} must be between 0.0 and 1.0")


@dataclass(frozen=True, slots=True)
class DecisionProvenance:
    """Safe-to-record facts about one decision.

    Names only for withheld context; never the withheld values.  There is no
    field for the approved state or the raw context.

    ``chosen_value`` is the accepted option id for a choice decision and is a
    member of the request's closed candidate set (checked by
    ``DecisionEvaluation.provenance``).  ``score`` is the provider-reported
    value for a score decision and is deliberately **uncalibrated**; ``None``
    means "no score was reported" and is distinct from a reported ``0.0``.
    A legacy (pre-v4) row may carry a decided outcome with a null
    ``chosen_value`` because the value was never stored; new appends always
    fill the field for their kind.
    """

    decision_type: str
    context_hash: str
    context_schema_version: str
    classification_ceiling: str
    provider: str
    provider_version: str
    contract_version: str
    confidence: float
    threshold: float
    policy_version: str
    timeout_seconds: float
    outcome: str
    abstention_reason: str | None
    latency_ms: float
    correlation_id: str | None
    excluded_fields: tuple[str, ...]
    over_cap_fields: tuple[str, ...]
    withheld_fields: tuple[WithheldField, ...]
    resource_refs: tuple[str, ...]
    chosen_value: str | None = None
    score: float | None = None

    def __post_init__(self) -> None:
        try:
            kind = DecisionKind(self.decision_type)
        except ValueError as exc:
            raise ValidationError("decision_type must be a known DecisionKind") from exc
        if self.outcome not in {DecisionOutcome.DECIDED.value, DecisionOutcome.ABSTAINED.value}:
            raise ValidationError("outcome must be 'decided' or 'abstained'")

        if self.chosen_value is not None:
            if not isinstance(self.chosen_value, str) or not self.chosen_value.strip():
                raise ValidationError("chosen_value must be a non-empty string when present")
            if len(self.chosen_value) > MAX_CHOSEN_VALUE_CHARS:
                raise ValidationError(
                    f"chosen_value must be {MAX_CHOSEN_VALUE_CHARS} characters or fewer"
                )
        if self.score is not None:
            if isinstance(self.score, bool) or not isinstance(self.score, (int, float)):
                raise ValidationError("score must be a number when present")
            if not 0.0 <= float(self.score) <= 1.0:
                raise ValidationError("score must be between 0.0 and 1.0")

        if self.outcome == DecisionOutcome.ABSTAINED.value:
            if self.chosen_value is not None or self.score is not None:
                raise ValidationError("an abstained evaluation carries no chosen_value and no score")
            return

        # A decided choice decision reports an option, never a score; a decided
        # score decision reports a score, never an option.  A null chosen_value
        # on a legacy choice row is tolerated for data preservation; the append
        # path rejects it.
        if kind.is_choice and self.score is not None:
            raise ValidationError(f"{kind.value} is a choice decision and cannot carry a score")
        if kind.is_score and self.chosen_value is not None:
            raise ValidationError(f"{kind.value} is a score decision and cannot carry a chosen_value")

    def to_dict(self) -> dict[str, object]:
        return {
            "decision_type": self.decision_type,
            "context_hash": self.context_hash,
            "context_schema_version": self.context_schema_version,
            "classification_ceiling": self.classification_ceiling,
            "provider": self.provider,
            "provider_version": self.provider_version,
            "contract_version": self.contract_version,
            "confidence": self.confidence,
            "threshold": self.threshold,
            "policy_version": self.policy_version,
            "timeout_seconds": self.timeout_seconds,
            "outcome": self.outcome,
            "abstention_reason": self.abstention_reason,
            "chosen_value": self.chosen_value,
            "score": self.score,
            "latency_ms": self.latency_ms,
            "correlation_id": self.correlation_id,
            "excluded_fields": list(self.excluded_fields),
            "over_cap_fields": list(self.over_cap_fields),
            "withheld_fields": [
                {"name": withheld.name, "reason": withheld.reason.value}
                for withheld in self.withheld_fields
            ],
            "resource_refs": list(self.resource_refs),
        }


@dataclass(frozen=True, slots=True)
class DecisionEvaluation:
    """A decision plus the evidence needed to explain and audit it."""

    request_kind: DecisionKind
    context_hash: str
    context_schema_version: str
    classification_ceiling: str
    correlation_id: str | None
    provider_name: str
    provider_version: str
    contract_version: str
    decision: Decision
    latency_ms: float
    threshold: float
    policy_version: str
    timeout_seconds: float
    excluded_context_fields: tuple[str, ...] = ()
    over_cap_context_fields: tuple[str, ...] = ()
    withheld_context_fields: tuple[WithheldField, ...] = ()
    resource_refs: tuple[str, ...] = ()
    #: The closed candidate set the provider was offered.  Empty for score
    #: decisions.  Used to reject a chosen value that was never offered.
    candidates: tuple[str, ...] = ()

    @property
    def is_decided(self) -> bool:
        return self.decision.outcome is DecisionOutcome.DECIDED

    @property
    def choice(self) -> str | None:
        return self.decision.choice if self.is_decided else None

    @property
    def score(self) -> float | None:
        return self.decision.score if self.is_decided else None

    @property
    def chosen_value(self) -> str | None:
        return self.choice if self.request_kind.is_choice else None

    @property
    def abstention_reason(self) -> AbstentionReason | None:
        return None if self.is_decided else self.decision.reason

    @property
    def confidence(self) -> float:
        return self.decision.confidence

    def provenance(self) -> DecisionProvenance:
        chosen_value: str | None = None
        score: float | None = None
        if self.is_decided:
            if self.request_kind.is_choice:
                choice = self.decision.choice
                if choice is None or choice not in self.candidates:
                    raise ValidationError(
                        "a decided choice must be one of the request's offered candidates"
                    )
                chosen_value = choice
            else:
                score = self.decision.score
        return DecisionProvenance(
            decision_type=self.request_kind.value,
            context_hash=self.context_hash,
            context_schema_version=self.context_schema_version,
            classification_ceiling=self.classification_ceiling,
            provider=self.provider_name,
            provider_version=self.provider_version,
            contract_version=self.contract_version,
            confidence=self.confidence,
            threshold=self.threshold,
            policy_version=self.policy_version,
            timeout_seconds=self.timeout_seconds,
            outcome=self.decision.outcome.value,
            abstention_reason=(
                self.abstention_reason.value if self.abstention_reason is not None else None
            ),
            latency_ms=self.latency_ms,
            correlation_id=self.correlation_id,
            excluded_fields=self.excluded_context_fields,
            over_cap_fields=self.over_cap_context_fields,
            withheld_fields=self.withheld_context_fields,
            resource_refs=self.resource_refs,
            chosen_value=chosen_value,
            score=score,
        )


@dataclass(frozen=True, slots=True)
class DecisionStatus:
    available: bool
    enabled: bool
    provider: str | None
    provider_version: str | None
    provider_kind: str
    detail: str | None = None


__all__ = [
    "CHOICE_CLOSED_SETS",
    "DEFAULT_MIN_CONFIDENCE",
    "DEFAULT_POLICY_VERSION",
    "INTENT_CANDIDATES",
    "MAX_CHOSEN_VALUE_CHARS",
    "MAX_POLICY_VERSION_CHARS",
    "DecisionEvaluation",
    "DecisionPolicy",
    "DecisionProvenance",
    "DecisionStatus",
    "closed_candidates",
]
