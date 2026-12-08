"""Evaluate a bounded decision request and police the provider's answer.

Every structured decision the application acts on passes through here, so the
same rules apply to every provider:

1. **Disabled means abstain.** A feature flag that is off never reaches the
   provider. Turning decisioning off changes whether the application has an
   opinion, never what it is allowed to do.
2. **A provider failure is an abstention, not an exception.** A raised error, a
   timeout, or a payload that is not a ``Decision`` becomes ``PROVIDER_ERROR`` or
   ``MALFORMED_OUTPUT``.
3. **A malformed answer is discarded.** ``validate_against`` checks the answer
   against the question that produced it; a failure is downgraded to an
   abstention.
4. **Confidence below the application's threshold is an abstention.**
5. **A late answer is an abstention.** The request carries a deadline; an answer
   that arrives after it is stale, so it is discarded as ``PROVIDER_ERROR`` even
   if it is otherwise valid. The adapter is expected to bound its own I/O, but
   the service does not rely on that.

The service carries no authorization or persistence dependency.  It can only
return advice; enforcement stays with the deterministic application paths.
"""
from __future__ import annotations

import time
from collections.abc import Callable

from ...domain.decisioning.decision import (
    AbstentionReason,
    Decision,
    DecisionOutcome,
    DecisionRequest,
    validate_against,
    validate_provider_name,
    validate_provider_version,
)
from ...domain.shared.errors import ValidationError
from ..dto.decisioning import (
    DecisionEvaluation,
    DecisionPolicy,
    DecisionStatus,
)
from ..ports.decisioning import DecisionProvider

#: Recorded when a provider cannot name itself in an identifier-shaped way.
UNIDENTIFIED_PROVIDER = "unidentified"
UNKNOWN_PROVIDER_VERSION = "unknown"


def _safe_provider_name(provider: DecisionProvider | None) -> str:
    if provider is None:
        return "none"
    try:
        raw = provider.name
    except Exception:
        return UNIDENTIFIED_PROVIDER
    try:
        return validate_provider_name(raw)
    except ValidationError:
        return UNIDENTIFIED_PROVIDER


def _safe_provider_version(provider: DecisionProvider | None) -> str:
    if provider is None:
        return "none"
    try:
        raw = provider.version
    except Exception:
        return UNKNOWN_PROVIDER_VERSION
    try:
        return validate_provider_version(raw)
    except ValidationError:
        return UNKNOWN_PROVIDER_VERSION


class DecisionService:
    """Ask the configured provider one bounded question and police the answer."""

    def __init__(
        self,
        provider: DecisionProvider | None,
        *,
        enabled: bool,
        policy: DecisionPolicy,
        timer: Callable[[], float] = time.perf_counter,
    ) -> None:
        self._provider = provider
        self._enabled = enabled
        self._policy = policy
        self._timer = timer

    @property
    def provider_name(self) -> str:
        return _safe_provider_name(self._provider)

    @property
    def provider_version(self) -> str:
        return _safe_provider_version(self._provider)

    @property
    def enabled(self) -> bool:
        return self._enabled

    def status(self) -> DecisionStatus:
        if not self._enabled:
            return DecisionStatus(
                available=False,
                enabled=False,
                provider=self.provider_name if self._provider is not None else None,
                provider_version=self.provider_version if self._provider is not None else None,
                provider_kind="none",
                detail="Decision intelligence is disabled by configuration.",
            )
        if self._provider is None:
            return DecisionStatus(
                available=False,
                enabled=True,
                provider=None,
                provider_version=None,
                provider_kind="none",
                detail="No decision provider is configured.",
            )
        name = self.provider_name
        return DecisionStatus(
            available=True,
            enabled=True,
            provider=name,
            provider_version=self.provider_version,
            provider_kind="deterministic_fake" if name == "fake" else "live",
        )

    def evaluate(self, request: DecisionRequest) -> DecisionEvaluation:
        provider_name = _safe_provider_name(self._provider)
        provider_version = _safe_provider_version(self._provider)

        if not self._enabled:
            return self._evaluation(
                request,
                Decision.abstain(request.kind, AbstentionReason.DISABLED),
                latency_ms=0.0,
                provider_name=provider_name,
                provider_version=provider_version,
            )
        if self._provider is None:
            return self._evaluation(
                request,
                Decision.abstain(request.kind, AbstentionReason.DISABLED),
                latency_ms=0.0,
                provider_name=provider_name,
                provider_version=provider_version,
            )
        if not self._policy.is_supported(request.kind):
            return self._evaluation(
                request,
                Decision.abstain(request.kind, AbstentionReason.UNSUPPORTED_DECISION),
                latency_ms=0.0,
                provider_name=provider_name,
                provider_version=provider_version,
            )

        started = self._timer()
        try:
            raw = self._provider.decide(request)
        except ValidationError:
            return self._evaluation(
                request,
                Decision.abstain(request.kind, AbstentionReason.MALFORMED_OUTPUT),
                latency_ms=self._elapsed_ms(started),
                provider_name=provider_name,
                provider_version=provider_version,
            )
        except Exception:
            return self._evaluation(
                request,
                Decision.abstain(request.kind, AbstentionReason.PROVIDER_ERROR),
                latency_ms=self._elapsed_ms(started),
                provider_name=provider_name,
                provider_version=provider_version,
            )
        latency_ms = self._elapsed_ms(started)

        if not isinstance(raw, Decision):
            return self._evaluation(
                request,
                Decision.abstain(request.kind, AbstentionReason.MALFORMED_OUTPUT),
                latency_ms=latency_ms,
                provider_name=provider_name,
                provider_version=provider_version,
            )

        try:
            validate_against(request, raw)
        except ValidationError:
            return self._evaluation(
                request,
                Decision.abstain(request.kind, AbstentionReason.MALFORMED_OUTPUT),
                latency_ms=latency_ms,
                provider_name=provider_name,
                provider_version=provider_version,
            )

        if latency_ms > request.timeout_seconds * 1000:
            return self._evaluation(
                request,
                Decision.abstain(request.kind, AbstentionReason.PROVIDER_ERROR),
                latency_ms=latency_ms,
                provider_name=provider_name,
                provider_version=provider_version,
            )

        threshold = self._policy.threshold_for(request.kind)
        if raw.outcome is DecisionOutcome.DECIDED and raw.confidence < threshold:
            return self._evaluation(
                request,
                Decision.abstain(
                    request.kind,
                    AbstentionReason.LOW_CONFIDENCE,
                    confidence=raw.confidence,
                ),
                latency_ms=latency_ms,
                provider_name=provider_name,
                provider_version=provider_version,
            )

        return self._evaluation(
            request,
            raw,
            latency_ms=latency_ms,
            provider_name=provider_name,
            provider_version=provider_version,
        )

    def _evaluation(
        self,
        request: DecisionRequest,
        decision: Decision,
        *,
        latency_ms: float,
        provider_name: str,
        provider_version: str,
    ) -> DecisionEvaluation:
        return DecisionEvaluation(
            request_kind=request.kind,
            context_hash=request.context_hash.digest,
            context_schema_version=request.context_schema_version,
            classification_ceiling=request.classification_ceiling,
            correlation_id=request.correlation_id,
            provider_name=provider_name,
            provider_version=provider_version,
            contract_version=request.contract_version,
            decision=decision,
            latency_ms=latency_ms,
            threshold=self._policy.threshold_for(request.kind),
            policy_version=self._policy.policy_version,
            timeout_seconds=request.timeout_seconds,
            excluded_context_fields=request.excluded_context_fields,
            over_cap_context_fields=request.over_cap_context_fields,
            withheld_context_fields=request.withheld_fields,
            resource_refs=request.resource_refs,
        )

    def _elapsed_ms(self, started: float) -> float:
        return round((self._timer() - started) * 1000, 2)


__all__ = ["DecisionService", "UNIDENTIFIED_PROVIDER", "UNKNOWN_PROVIDER_VERSION"]
