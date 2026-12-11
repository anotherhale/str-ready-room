"""Contract tests for the live TypeSafe / System One decision provider.

The adapter has four separable obligations, tested by group:

* **what leaves** — the endpoint, the bearer credential, and a body carrying only
  the approved prose plus a typed question, never the raw context;
* **what comes back** — each native answer shape mapped onto ``Decision`` and
  every malformed shape named individually;
* **what must never escape** — the credential, from ``repr`` or a message;
* **failing closed** — transport errors, non-200, oversized and bad JSON become
  an abstention, never an answer.

A recording transport stands in for the network, so assertions are about the
real bytes the adapter produced, not a mock of the code under test.
"""
from __future__ import annotations

import json
import threading
from collections.abc import Mapping
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import pytest

from app.decisioning.providers.systemone import (
    MAX_RESPONSE_BYTES,
    QUESTION_ID,
    SystemOneDecisionProvider,
    UrllibTransport,
)
from app.domain.decisioning.context import ContextEnvelope, DataClassification
from app.domain.decisioning.decision import (
    AbstentionReason,
    DecisionKind,
    DecisionOutcome,
    DecisionRequest,
)

_ENDPOINT = "https://systemone.example.test/v1/systemone"
_KEY = "sk-test-0123456789abcdef-secret"


class RecordingTransport:
    """Records each POST and returns a canned status/body."""

    def __init__(self, *, status: int = 200, payload: Any = None) -> None:
        self.calls: list[tuple[str, dict[str, str], bytes, float]] = []
        self._status = status
        self._payload = payload

    def post(
        self, url: str, headers: Mapping[str, str], body: bytes, timeout: float
    ) -> tuple[int, bytes]:
        self.calls.append((url, dict(headers), body, timeout))
        if isinstance(self._payload, BaseException):
            raise self._payload
        if isinstance(self._payload, bytes):
            return self._status, self._payload
        if self._payload is None:
            return self._status, b""
        return self._status, json.dumps(self._payload).encode("utf-8")


def _request(
    kind: DecisionKind = DecisionKind.INTENT_ROUTING,
    candidates: tuple[str, ...] = ("alpha", "beta"),
    timeout: float = 10.0,
) -> DecisionRequest:
    envelope = ContextEnvelope.from_candidates(
        [
            ("question", DataClassification.INTERNAL, "Which team should handle this work?"),
            ("classified_note", DataClassification.CONFIDENTIAL, "MUST NOT TRAVEL"),
        ]
    )
    return DecisionRequest.from_context(
        kind, envelope, candidates=candidates, timeout_seconds=timeout
    )


def _provider(transport: RecordingTransport, **kwargs: Any) -> SystemOneDecisionProvider:
    kwargs.setdefault("endpoint", _ENDPOINT)
    kwargs.setdefault("api_key", _KEY)
    return SystemOneDecisionProvider(transport=transport, **kwargs)


def _answer(payload: dict[str, Any]) -> dict[str, Any]:
    return {"answers": {QUESTION_ID: payload}}


# -- what leaves ---------------------------------------------------------


def test_posts_to_endpoint_with_bearer_and_model() -> None:
    transport = RecordingTransport(
        payload=_answer({"type": "choice", "choice": "beta", "confidence": 0.8})
    )
    _provider(transport).decide(_request())

    assert len(transport.calls) == 1
    url, headers, body, _timeout = transport.calls[0]
    assert url == _ENDPOINT
    assert headers["Authorization"] == f"Bearer {_KEY}"
    assert headers["Content-Type"] == "application/json"
    decoded = json.loads(body)
    assert decoded["model"] == "jev-1.13-free"


def test_body_carries_only_approved_state_and_a_typed_question() -> None:
    transport = RecordingTransport(
        payload=_answer({"type": "choice", "choice": "alpha", "confidence": 0.7})
    )
    _provider(transport).decide(_request())

    decoded = json.loads(transport.calls[0][2])
    state = decoded["state"]
    assert "Which team should handle this work?" in state
    assert "MUST NOT TRAVEL" not in state
    question = decoded["questions"][QUESTION_ID]
    assert question["type"] == "choice"
    assert set(question["criteria"]) == {"alpha", "beta"}


def test_timeout_is_bounded_under_the_request_deadline() -> None:
    transport = RecordingTransport(
        payload=_answer({"type": "choice", "choice": "alpha", "confidence": 0.7})
    )
    _provider(transport).decide(_request(timeout=10.0))

    recorded = transport.calls[0][3]
    assert 0.0 < recorded <= 10.0


# -- what comes back -----------------------------------------------------


def test_choice_answer_maps_to_a_decision() -> None:
    transport = RecordingTransport(
        payload=_answer(
            {
                "type": "choice",
                "choice": "beta",
                "confidence": 0.82,
                "probabilities": {"alpha": 0.18, "beta": 0.82},
            }
        )
    )
    decision = _provider(transport).decide(_request())

    assert decision.outcome is DecisionOutcome.DECIDED
    assert decision.kind is DecisionKind.INTENT_ROUTING
    assert decision.choice == "beta"
    assert decision.confidence == pytest.approx(0.82)
    assert decision.probabilities == (("alpha", 0.18), ("beta", 0.82))


def test_score_answer_maps_expected_level_to_a_normalized_score() -> None:
    # RISK_SCORE has five rubric levels, so the top level index is four.
    transport = RecordingTransport(
        payload=_answer(
            {
                "type": "score",
                "score": 2.0,
                "confidence": 0.6,
                "probabilities": {"0": 0.1, "1": 0.1, "2": 0.8},
            }
        )
    )
    decision = _provider(transport).decide(
        _request(DecisionKind.RISK_SCORE, candidates=())
    )

    assert decision.outcome is DecisionOutcome.DECIDED
    assert decision.score == pytest.approx(0.5)
    assert decision.probabilities[0] == ("negligible", 0.1)
    assert decision.probabilities[-1] == ("moderate", 0.8)


def test_live_choice_response_fixture_is_mapped() -> None:
    """The exact shape the live service returned during verification."""
    transport = RecordingTransport(
        payload={
            "model": "jev-1.13-free",
            "answers": {
                QUESTION_ID: {
                    "type": "choice",
                    "choice": "beta",
                    "confidence": 0.97,
                    "probabilities": {"alpha": 0.03, "beta": 0.97},
                }
            },
            "usage": {"input_tokens": 340, "output_tokens": 40, "cost": 0},
        }
    )
    decision = _provider(transport).decide(_request())

    assert decision.choice == "beta"
    assert decision.confidence == pytest.approx(0.97)
    assert dict(decision.probabilities) == {"alpha": 0.03, "beta": 0.97}


def test_refusal_is_a_provider_refusal() -> None:
    transport = RecordingTransport(
        payload=_answer({"type": "refusal", "reason": "cannot answer"})
    )
    decision = _provider(transport).decide(_request())

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.PROVIDER_REFUSED


@pytest.mark.parametrize(
    "payload",
    [
        {"type": "score", "score": 1.0, "confidence": 0.5},  # wrong shape for a choice
        {"type": "choice", "choice": "gamma", "confidence": 0.5},  # not offered
        {"type": "choice", "choice": "alpha"},  # missing confidence
        {"type": "choice", "choice": "alpha", "confidence": 1.5},  # out of range
        {"type": "choice", "choice": "alpha", "confidence": 0.5, "probabilities": {"alpha": 2.0}},
        {"type": "choice", "choice": "alpha", "confidence": 0.5, "probabilities": {"zzz": 0.5}},
    ],
)
def test_malformed_choice_answers_fail_closed(payload: dict[str, Any]) -> None:
    decision = _provider(RecordingTransport(payload=_answer(payload))).decide(_request())

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


def test_score_out_of_rubric_range_is_malformed() -> None:
    decision = _provider(
        RecordingTransport(
            payload=_answer({"type": "score", "score": 9.0, "confidence": 0.5})
        )
    ).decide(_request(DecisionKind.RISK_SCORE, candidates=()))

    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


@pytest.mark.parametrize(
    "raw",
    [
        b'["alpha", "beta"]',  # a JSON array, not an object
        b'"just a string"',  # a JSON string, not an object
    ],
)
def test_non_object_payload_is_malformed(raw: bytes) -> None:
    decision = _provider(RecordingTransport(payload=raw)).decide(_request())

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


def test_choice_answer_for_a_score_question_is_malformed() -> None:
    decision = _provider(
        RecordingTransport(
            payload=_answer({"type": "choice", "choice": "alpha", "confidence": 0.5})
        )
    ).decide(_request(DecisionKind.RISK_SCORE, candidates=()))

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


@pytest.mark.parametrize("answers", [[], "not a mapping", None])
def test_answers_that_are_not_a_mapping_are_malformed(answers: Any) -> None:
    decision = _provider(RecordingTransport(payload={"answers": answers})).decide(_request())

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


@pytest.mark.parametrize("answer", ["alpha", [], 1])
def test_answer_for_the_question_that_is_not_a_mapping_is_malformed(answer: Any) -> None:
    decision = _provider(
        RecordingTransport(payload={"answers": {QUESTION_ID: answer}})
    ).decide(_request())

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


@pytest.mark.parametrize(
    ("kind", "probabilities"),
    [
        (DecisionKind.INTENT_ROUTING, {"alpha": "high"}),  # a choice value that is not a number
        (DecisionKind.INTENT_ROUTING, {"alpha": True}),  # a choice value that is a boolean
        (DecisionKind.RISK_SCORE, {"0": "high"}),  # a score value that is not a number
    ],
)
def test_non_numeric_probability_value_is_malformed(
    kind: DecisionKind, probabilities: dict[str, Any]
) -> None:
    if kind.is_choice:
        answer: dict[str, Any] = {"type": "choice", "choice": "alpha", "confidence": 0.5}
        candidates: tuple[str, ...] = ("alpha", "beta")
    else:
        answer = {"type": "score", "score": 1.0, "confidence": 0.5}
        candidates = ()
    answer["probabilities"] = probabilities

    decision = _provider(RecordingTransport(payload=_answer(answer))).decide(
        _request(kind, candidates=candidates)
    )

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


@pytest.mark.parametrize(
    "answer",
    [
        {"type": "score", "confidence": 0.5},  # score missing
        {"type": "score", "score": "high", "confidence": 0.5},  # score not a number
        {"type": "score", "score": True, "confidence": 0.5},  # score is a boolean
    ],
)
def test_non_numeric_score_is_malformed(answer: dict[str, Any]) -> None:
    decision = _provider(RecordingTransport(payload=_answer(answer))).decide(
        _request(DecisionKind.RISK_SCORE, candidates=())
    )

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


@pytest.mark.parametrize("confidence", ["high", None, True])
def test_non_numeric_confidence_is_malformed(confidence: Any) -> None:
    decision = _provider(
        RecordingTransport(
            payload=_answer(
                {"type": "choice", "choice": "alpha", "confidence": confidence}
            )
        )
    ).decide(_request())

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


@pytest.mark.parametrize(
    ("kind", "answer"),
    [
        (
            DecisionKind.INTENT_ROUTING,
            {"type": "choice", "choice": "alpha", "confidence": 0.5, "probabilities": [0.5, 0.5]},
        ),
        (
            DecisionKind.RISK_SCORE,
            {"type": "score", "score": 1.0, "confidence": 0.5, "probabilities": [0.5, 0.5]},
        ),
    ],
)
def test_probabilities_as_a_list_are_malformed(
    kind: DecisionKind, answer: dict[str, Any]
) -> None:
    candidates = ("alpha", "beta") if kind.is_choice else ()
    decision = _provider(RecordingTransport(payload=_answer(answer))).decide(
        _request(kind, candidates=candidates)
    )

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


@pytest.mark.parametrize(
    "probabilities",
    [
        {"high": 0.5},  # a key that is not an integer
        {"9": 0.5},  # above the top rubric index
        {"-1": 0.5},  # below zero
    ],
)
def test_out_of_contract_score_probability_keys_are_malformed(
    probabilities: dict[str, float],
) -> None:
    decision = _provider(
        RecordingTransport(
            payload=_answer(
                {
                    "type": "score",
                    "score": 1.0,
                    "confidence": 0.5,
                    "probabilities": probabilities,
                }
            )
        )
    ).decide(_request(DecisionKind.RISK_SCORE, candidates=()))

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


def test_score_answer_without_probabilities_is_accepted() -> None:
    decision = _provider(
        RecordingTransport(
            payload=_answer({"type": "score", "score": 1.0, "confidence": 0.5})
        )
    ).decide(_request(DecisionKind.RISK_SCORE, candidates=()))

    assert decision.outcome is DecisionOutcome.DECIDED
    assert decision.probabilities == ()


# -- failing closed ------------------------------------------------------


def test_non_200_is_a_provider_error() -> None:
    decision = _provider(
        RecordingTransport(status=503, payload={"error": "unavailable"})
    ).decide(_request())

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.PROVIDER_ERROR


def test_transport_failure_is_a_provider_error() -> None:
    decision = _provider(
        RecordingTransport(payload=TimeoutError("slow"))
    ).decide(_request())

    assert decision.reason is AbstentionReason.PROVIDER_ERROR


def test_bad_json_is_malformed() -> None:
    decision = _provider(RecordingTransport(payload=b"{not json")).decide(_request())

    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


def test_oversized_response_is_malformed() -> None:
    decision = _provider(
        RecordingTransport(payload=b"x" * (MAX_RESPONSE_BYTES + 1))
    ).decide(_request())

    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


def test_missing_state_is_insufficient_context() -> None:
    request = replace(_request(), state=None)
    decision = _provider(RecordingTransport(payload=_answer({}))).decide(request)

    assert decision.reason is AbstentionReason.INSUFFICIENT_CONTEXT


# -- what must never escape ---------------------------------------------


def test_repr_never_exposes_the_credential() -> None:
    provider = _provider(RecordingTransport())

    assert _KEY not in repr(provider)
    assert _KEY not in str(provider)
    assert "systemone" in repr(provider).lower() or "SystemOne" in repr(provider)


@pytest.mark.parametrize("endpoint", ["http://insecure.test/x", "", "ftp://x/y"])
def test_non_https_endpoint_is_rejected(endpoint: str) -> None:
    with pytest.raises(ValueError):
        SystemOneDecisionProvider(endpoint=endpoint, api_key=_KEY, transport=RecordingTransport())


def test_missing_api_key_is_rejected() -> None:
    with pytest.raises(ValueError):
        SystemOneDecisionProvider(endpoint=_ENDPOINT, api_key="", transport=RecordingTransport())


def test_missing_endpoint_is_rejected() -> None:
    with pytest.raises(ValueError):
        SystemOneDecisionProvider(endpoint="", api_key=_KEY, transport=RecordingTransport())


@pytest.mark.parametrize("model", ["", "   "])
def test_empty_model_is_rejected(model: str) -> None:
    with pytest.raises(ValueError):
        SystemOneDecisionProvider(
            endpoint=_ENDPOINT, api_key=_KEY, model=model, transport=RecordingTransport()
        )


def test_provider_reports_name_version_endpoint_and_model() -> None:
    provider = _provider(RecordingTransport(), model="jev-test")

    assert provider.name == "systemone"
    assert provider.version == "1.0"
    assert provider.endpoint == _ENDPOINT
    assert provider.model == "jev-test"


def test_duplicate_probability_labels_are_malformed_not_a_provider_error() -> None:
    # "1" and "01" both parse to rubric index 1, so the decoded distribution has
    # a duplicate label.  That is an off-contract reply (MALFORMED_OUTPUT), not a
    # transport failure.
    decision = _provider(
        RecordingTransport(
            payload=_answer(
                {
                    "type": "score",
                    "score": 1.0,
                    "confidence": 0.5,
                    "probabilities": {"1": 0.5, "01": 0.5},
                }
            )
        )
    ).decide(_request(DecisionKind.RISK_SCORE, candidates=()))

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.MALFORMED_OUTPUT


def test_redirect_status_is_a_provider_error() -> None:
    decision = _provider(
        RecordingTransport(status=302, payload=b"")
    ).decide(_request())

    assert decision.outcome is DecisionOutcome.ABSTAINED
    assert decision.reason is AbstentionReason.PROVIDER_ERROR


# -- the real stdlib transport -------------------------------------------


class _Handler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        if self.path == "/redirect":
            self.send_response(302)
            self.send_header(
                "Location", f"http://127.0.0.1:{self.server.server_port}/landed"  # type: ignore[attr-defined]
            )
            self.end_headers()
            return
        if self.path == "/landed":
            self.server.hits.append(self.path)  # type: ignore[attr-defined]
            self._write(200, b"{}")
            return
        if self.path == "/error":
            self._write(503, b"nope")
            return
        if self.path == "/large":
            self._write(200, b"x" * (MAX_RESPONSE_BYTES + 10))
            return
        self._write(404, b"")

    def _write(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:  # keep test output quiet
        pass


class _LoopbackServer(HTTPServer):
    hits: list[str]


@pytest.fixture
def loopback() -> Any:
    try:
        server = _LoopbackServer(("127.0.0.1", 0), _Handler)
    except OSError as exc:  # a sandbox without sockets cannot run this probe
        pytest.skip(f"loopback sockets unavailable: {exc}")
    server.hits = []
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", server.hits
    finally:
        server.shutdown()
        server.server_close()


def test_urllib_transport_does_not_follow_a_redirect(loopback: Any) -> None:
    base_url, hits = loopback
    transport = UrllibTransport()

    status, _body = transport.post(
        f"{base_url}/redirect",
        {"Authorization": f"Bearer {_KEY}"},
        b"{}",
        timeout=5.0,
    )

    assert status == 302
    assert hits == [], "the bearer-carrying request was replayed to the redirect target"


def test_urllib_transport_returns_an_http_error_status_and_body(loopback: Any) -> None:
    base_url, _hits = loopback

    status, body = UrllibTransport().post(f"{base_url}/error", {}, b"{}", timeout=5.0)

    assert status == 503
    assert body == b"nope"


def test_urllib_transport_caps_the_response_body(loopback: Any) -> None:
    base_url, _hits = loopback

    _status, body = UrllibTransport().post(f"{base_url}/large", {}, b"{}", timeout=5.0)

    assert len(body) == MAX_RESPONSE_BYTES + 1
