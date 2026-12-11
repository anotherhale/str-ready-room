"""Live TypeSafe / System One (JEV) decision provider.

The vendor name stays in configuration (``config.py``) and this adapter; it must
never appear in ``domain/`` or ``application/`` (see
``tests/architecture/test_decisioning_boundaries.py``).  This module speaks the
verified System One wire contract and maps the reply onto the vendor-neutral
``Decision`` contract.  It carries no authority: it receives an approved
``DecisionRequest`` and returns an advisory ``Decision`` or an abstention.

Wire contract (verified against the live endpoint)::

    POST <endpoint>            # explicit https endpoint, no vendor default
    Authorization: Bearer <api-key>
    Content-Type: application/json

    {"model": "<model>",
     "state": "<approved prose>",
     "questions": {"decision": {"type": "choice",
                                "instructions": "...",
                                "criteria": {"<value>": "<description>", ...}}
                   | {"type": "score",
                      "instructions": "...",
                      "criteria": ["<level 0>", "<level 1>", ...]}}}

    -> {"model": "<model>",
        "answers": {"decision": {"type": "choice",
                                 "choice": "<value>",
                                 "confidence": 0.0..1.0,
                                 "probabilities": {"<value>": 0.0..1.0, ...}}
                    | {"type": "score",
                       "score": <expected rubric level, 0..len-1>,
                       "confidence": 0.0..1.0,
                       "legend": {"<index>": "<level>", ...},
                       "probabilities": {"<index>": 0.0..1.0, ...}}
                    | {"type": "refusal", "reason": "..."}}}

Design notes:

* The body carries only ``request.state.text`` — the prose an envelope already
  approved — never the raw context, a principal, or a repository.
* Only the expected answer shape for the asked kind is accepted.  Anything else
  is ``MALFORMED_OUTPUT``; a native refusal is ``PROVIDER_REFUSED``.
* Structured results are preserved: the choice/score, the provider confidence,
  and the probability distribution are all mapped onto ``Decision`` rather than
  discarded.
* The credential never appears in ``repr``, an exception, or a log line.
* Redirects are never followed: a 30x is a ``PROVIDER_ERROR``, so the bearer key
  cannot be replayed to a second host or downgraded to plaintext.
* A transport failure or non-200 is ``PROVIDER_ERROR``; a well-formed reply that
  fails the domain contract (for example duplicate probability labels) is
  ``MALFORMED_OUTPUT``.  The adapter never raises for a business condition.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Mapping
from typing import Protocol

from ...domain.decisioning.decision import (
    AbstentionReason,
    Decision,
    DecisionKind,
    DecisionOutcome,
    DecisionRequest,
)
from ...domain.shared.errors import ValidationError

PROVIDER_NAME = "systemone"
PROVIDER_VERSION = "1.0"
DEFAULT_MODEL = "jev-1.13-free"

QUESTION_ID = "decision"
MAX_RESPONSE_BYTES = 64 * 1024

#: Closed instructions per decision kind.  The application, not the vendor,
#: chooses the wording; an unknown kind is an unsupported decision.
_INSTRUCTIONS: dict[DecisionKind, str] = {
    DecisionKind.INTENT_ROUTING: (
        "Choose the single best intent for the operator's question from the offered candidates."
    ),
    DecisionKind.WORK_CLASSIFICATION: (
        "Choose the single best work classification from the offered candidates."
    ),
    DecisionKind.CANDIDATE_SELECTION: (
        "Choose the single best candidate from the offered candidates."
    ),
    DecisionKind.RELEVANCE: "Rate how relevant the provided context is to the question.",
    DecisionKind.COMPLETENESS: "Rate how complete the provided information is.",
    DecisionKind.RISK_SCORE: "Rate the operational risk described by the provided context.",
}

#: Application-owned rubrics for score kinds.  The vendor's own ``legend`` is
#: ignored: labels stay ours so a rubric change is a reviewable code change.
_SCORE_RUBRICS: dict[DecisionKind, tuple[str, ...]] = {
    DecisionKind.RELEVANCE: ("irrelevant", "slightly_relevant", "relevant", "highly_relevant"),
    DecisionKind.COMPLETENESS: ("missing", "partial", "mostly_complete", "complete"),
    DecisionKind.RISK_SCORE: ("negligible", "low", "moderate", "high", "severe"),
}


class _Malformed(Exception):
    """The reply did not match the contract for the asked kind."""


class _Refused(Exception):
    """The provider explicitly declined to answer."""


class HttpTransport(Protocol):
    """One bounded POST.  Injected so tests exercise real bytes, not mocks."""

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes]: ...


class _RejectRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse every 30x so the bearer key is never replayed elsewhere."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> None:
        # Returning ``None`` makes urllib raise the original HTTPError instead of
        # issuing a second request (which would copy ``Authorization``).
        return None


class UrllibTransport:
    """Stdlib HTTPS transport: no extra runtime dependency, certs verified."""

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes]:
        request = urllib.request.Request(url, data=body, headers=dict(headers), method="POST")
        opener = urllib.request.build_opener(_RejectRedirects)
        try:
            with opener.open(request, timeout=timeout) as response:
                return int(response.status), response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read(MAX_RESPONSE_BYTES + 1)
            except Exception:  # noqa: BLE001 - a broken error body is still a non-200
                payload = b""
            finally:
                exc.close()
            return int(exc.code), payload


class SystemOneDecisionProvider:
    """Adapter for the verified System One structured-decision service."""

    def __init__(
        self,
        *,
        endpoint: str,
        api_key: str,
        model: str = DEFAULT_MODEL,
        transport: HttpTransport | None = None,
    ) -> None:
        endpoint = (endpoint or "").strip()
        if not endpoint:
            raise ValueError("a System One endpoint is required")
        if not endpoint.lower().startswith("https://"):
            raise ValueError("the System One endpoint must be an https URL")
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError("a System One API key is required")
        model = (model or "").strip()
        if not model:
            raise ValueError("a System One model is required")

        self._endpoint = endpoint
        self._api_key = api_key.strip()
        self._model = model
        self._transport = transport or UrllibTransport()

    @property
    def name(self) -> str:
        return PROVIDER_NAME

    @property
    def version(self) -> str:
        return PROVIDER_VERSION

    @property
    def endpoint(self) -> str:
        return self._endpoint

    @property
    def model(self) -> str:
        return self._model

    def __repr__(self) -> str:  # never expose the credential
        return (
            f"SystemOneDecisionProvider(model={self._model!r}, "
            f"endpoint={self._endpoint!r})"
        )

    def decide(self, request: DecisionRequest) -> Decision:
        if request.kind not in _INSTRUCTIONS:
            return Decision.abstain(request.kind, AbstentionReason.UNSUPPORTED_DECISION)
        if request.state is None:
            return Decision.abstain(request.kind, AbstentionReason.INSUFFICIENT_CONTEXT)

        try:
            body = self._encode(request)
            status, raw = self._transport.post(
                self._endpoint, self._headers(), body, self._timeout(request)
            )
        except Exception:  # noqa: BLE001 - any transport failure is a provider error
            return Decision.abstain(request.kind, AbstentionReason.PROVIDER_ERROR)

        if status != 200:
            return Decision.abstain(request.kind, AbstentionReason.PROVIDER_ERROR)

        try:
            return self._decode(request, raw)
        except _Refused:
            return Decision.abstain(request.kind, AbstentionReason.PROVIDER_REFUSED)
        except _Malformed:
            return Decision.abstain(request.kind, AbstentionReason.MALFORMED_OUTPUT)
        except ValidationError:
            # A well-formed reply that breaks the domain contract (e.g. duplicate
            # probability labels) is a malformed answer, not a transport failure.
            return Decision.abstain(request.kind, AbstentionReason.MALFORMED_OUTPUT)
        except Exception:  # noqa: BLE001 - an unexpected parse failure fails closed
            return Decision.abstain(request.kind, AbstentionReason.PROVIDER_ERROR)

    # -- request ---------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    @staticmethod
    def _timeout(request: DecisionRequest) -> float:
        # Leave a margin under the caller's deadline so the service discards a
        # slow answer rather than the adapter racing the timer.
        return max(0.1, float(request.timeout_seconds) - 0.5)

    def _encode(self, request: DecisionRequest) -> bytes:
        assert request.state is not None  # checked by decide()
        question = self._question(request)
        body = {
            "model": self._model,
            "state": request.state.text,
            "questions": {QUESTION_ID: question},
        }
        return json.dumps(body, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def _question(request: DecisionRequest) -> dict[str, object]:
        instructions = _INSTRUCTIONS[request.kind]
        if request.kind.is_choice:
            return {
                "type": "choice",
                "instructions": instructions,
                "criteria": {candidate: candidate for candidate in request.candidates},
            }
        rubric = _SCORE_RUBRICS[request.kind]
        return {
            "type": "score",
            "instructions": instructions,
            "criteria": list(rubric),
        }

    # -- response --------------------------------------------------------

    def _decode(self, request: DecisionRequest, raw: bytes) -> Decision:
        if not raw or len(raw) > MAX_RESPONSE_BYTES:
            raise _Malformed()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise _Malformed() from exc
        if not isinstance(payload, dict):
            raise _Malformed()
        answers = payload.get("answers")
        if not isinstance(answers, dict):
            raise _Malformed()
        answer = answers.get(QUESTION_ID)
        if not isinstance(answer, dict):
            raise _Malformed()

        answer_type = answer.get("type")
        if answer_type == "refusal":
            raise _Refused()
        if request.kind.is_choice:
            if answer_type != "choice":
                raise _Malformed()
            return self._choice_decision(request, answer)
        if answer_type != "score":
            raise _Malformed()
        return self._score_decision(request, answer)

    def _choice_decision(self, request: DecisionRequest, answer: dict) -> Decision:
        choice = answer.get("choice")
        if not isinstance(choice, str) or choice not in request.candidates:
            raise _Malformed()
        confidence = _confidence(answer)
        probabilities = _choice_probabilities(answer.get("probabilities"), request.candidates)
        return Decision(
            kind=request.kind,
            outcome=DecisionOutcome.DECIDED,
            confidence=confidence,
            choice=choice,
            probabilities=probabilities,
        )

    def _score_decision(self, request: DecisionRequest, answer: dict) -> Decision:
        rubric = _SCORE_RUBRICS[request.kind]
        raw_score = answer.get("score")
        if isinstance(raw_score, bool) or not isinstance(raw_score, (int, float)):
            raise _Malformed()
        raw_score = float(raw_score)
        top = len(rubric) - 1
        if top <= 0:
            normalized = 0.0
        else:
            if not 0.0 <= raw_score <= float(top):
                raise _Malformed()
            normalized = raw_score / float(top)
        confidence = _confidence(answer)
        probabilities = _score_probabilities(answer.get("probabilities"), rubric)
        return Decision(
            kind=request.kind,
            outcome=DecisionOutcome.DECIDED,
            confidence=confidence,
            score=normalized,
            probabilities=probabilities,
        )


def _confidence(answer: dict) -> float:
    value = answer.get("confidence")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _Malformed()
    value = float(value)
    if not 0.0 <= value <= 1.0:
        raise _Malformed()
    return value


def _probability(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise _Malformed()
    probability = float(value)
    if not 0.0 <= probability <= 1.0:
        raise _Malformed()
    return probability


def _choice_probabilities(
    raw: object, candidates: tuple[str, ...]
) -> tuple[tuple[str, float], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, dict):
        raise _Malformed()
    result: list[tuple[str, float]] = []
    for label, value in raw.items():
        if not isinstance(label, str) or label not in candidates:
            raise _Malformed()
        result.append((label, _probability(value)))
    return tuple(result)


def _score_probabilities(
    raw: object, rubric: tuple[str, ...]
) -> tuple[tuple[str, float], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, dict):
        raise _Malformed()
    result: list[tuple[str, float]] = []
    for key, value in raw.items():
        if not isinstance(key, str):
            raise _Malformed()
        try:
            index = int(key)
        except ValueError as exc:
            raise _Malformed() from exc
        if index < 0 or index >= len(rubric):
            raise _Malformed()
        result.append((rubric[index], _probability(value)))
    return tuple(result)


__all__ = [
    "DEFAULT_MODEL",
    "HttpTransport",
    "MAX_RESPONSE_BYTES",
    "PROVIDER_NAME",
    "PROVIDER_VERSION",
    "QUESTION_ID",
    "SystemOneDecisionProvider",
    "UrllibTransport",
]
