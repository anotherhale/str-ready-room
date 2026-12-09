"""End-to-end decision intelligence through the real API and SQLAlchemy adapter."""
from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.decisioning.providers.fake import FakeDecisionProvider
from app.domain.decisioning.decision import Decision, DecisionKind, DecisionOutcome

ADMIN_QUESTION = (
    "Where is my squadron spending the most time on administrative work rather "
    "than mission-critical tasks?"
)


def _settings(tmp_path, **overrides) -> Settings:
    values: dict[str, Any] = {
        "database_url": f"sqlite:///{tmp_path}/decision_test.db",
        "operator_id": "maverick",
        "operator_display_name": "Maverick",
        "default_timezone": "America/New_York",
        "seed_on_startup": True,
        "fixed_now_utc": "2026-03-10T13:00:00",
        "jev_provider": "fake",
        "decision_enabled": True,
        "decision_provider": "fake",
        "decision_min_confidence": 0.5,
    }
    values.update(overrides)
    return Settings(**values)


def _client(tmp_path, monkeypatch, **overrides):
    settings = _settings(tmp_path, **overrides)
    import app.config as config_module
    import app.main as main_module

    monkeypatch.setattr(config_module, "get_settings", lambda: settings)
    monkeypatch.setattr(main_module, "get_settings", lambda: settings)
    app = main_module.create_app()
    return app, TestClient(app)


@pytest.fixture
def client(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch)
    with test_client:
        yield test_client


def test_decisioning_is_off_by_default() -> None:
    assert Settings.model_fields["decision_enabled"].default is False


def test_decision_endpoints_require_jev_read(client, monkeypatch):
    class _Denied:
        def authorize(self, _principal, _permission):
            return type(
                "Denied",
                (),
                {"allowed": False, "reason": "not permitted", "code": "forbidden"},
            )()

    container = client.app.state.container
    monkeypatch.setattr(container.jev_decisions, "_authorizer", _Denied())

    assert client.get("/api/jev/decisions/status").status_code == 403
    assert (
        client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION}).status_code
        == 403
    )


def test_ask_attaches_abstained_routing_without_breaking_grounding(client):
    body = client.post("/api/jev/ask", json={"question": ADMIN_QUESTION}).json()

    assert body["available"] is True
    assert body["grounded"] is True
    routing = body["routing"]
    assert routing["source"] == "abstained"
    assert routing["abstention_reason"] == "low_confidence"
    assert routing["intent"] == "administrative_load"
    assert routing["provenance"]["decision_type"] == "intent_routing"
    assert routing["provenance"]["provider"] == "fake"
    assert len(routing["provenance"]["context_hash"]) == 64


def test_ask_works_when_decisioning_is_disabled(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch, decision_enabled=False)
    with test_client:
        body = test_client.post("/api/jev/ask", json={"question": ADMIN_QUESTION}).json()
        status = test_client.get("/api/jev/decisions/status").json()

    assert body["grounded"] is True
    assert body["routing"]["source"] == "abstained"
    assert body["routing"]["abstention_reason"] == "disabled"
    assert status["enabled"] is False
    assert status["available"] is False


def test_ask_works_when_no_decision_provider_is_configured(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch, decision_provider="none")
    with test_client:
        body = test_client.post("/api/jev/ask", json={"question": ADMIN_QUESTION}).json()
        status = test_client.get("/api/jev/decisions/status").json()

    assert body["available"] is True
    assert body["routing"]["abstention_reason"] == "disabled"
    assert status["available"] is False
    assert status["provider_kind"] == "none"


def test_intent_endpoint_returns_provenance_and_deterministic_fallback(client):
    resp = client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["source"] == "abstained"
    assert body["intent"] == "administrative_load"
    provenance = body["provenance"]
    assert provenance["policy_version"] == "1.0"
    assert provenance["threshold"] == 0.5
    assert provenance["timeout_seconds"] == 20.0
    assert provenance["contract_version"] == "1.0"
    assert provenance["context_schema_version"] == "1.0"
    assert provenance["classification_ceiling"] == "internal"
    assert ADMIN_QUESTION not in json.dumps(provenance)


def test_high_confidence_decision_is_accepted(client, monkeypatch):
    container = client.app.state.container
    monkeypatch.setattr(container.decision, "_provider", FakeDecisionProvider(confidence=0.9))

    body = client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION}).json()

    assert body["source"] == "decision"
    assert body["intent"] == "administrative_load"
    assert body["confidence"] == 0.9


def test_provider_failure_abstains_and_does_not_break_ask(client, monkeypatch):
    container = client.app.state.container
    provider = container.decision._provider

    def boom(_request):
        raise RuntimeError("simulated decision outage")

    monkeypatch.setattr(provider, "decide", boom)

    decision = client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION})
    answer = client.post("/api/jev/ask", json={"question": ADMIN_QUESTION})

    assert decision.status_code == 200
    assert decision.json()["abstention_reason"] == "provider_error"
    assert decision.json()["source"] == "abstained"
    assert answer.status_code == 200
    assert answer.json()["grounded"] is True


def test_malformed_choice_falls_back_safely(client, monkeypatch):
    container = client.app.state.container
    provider = container.decision._provider

    def invented(_request):
        return Decision(
            kind=DecisionKind.INTENT_ROUTING,
            outcome=DecisionOutcome.DECIDED,
            confidence=0.99,
            choice="not-an-offered-intent",
        )

    monkeypatch.setattr(provider, "decide", invented)

    body = client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION}).json()

    assert body["source"] == "abstained"
    assert body["abstention_reason"] == "malformed_output"
    assert body["intent"] == "administrative_load"


def test_malformed_abstention_reason_is_a_200_abstention(client, monkeypatch):
    container = client.app.state.container
    provider = container.decision._provider

    def malformed(_request):
        return Decision(
            kind=DecisionKind.INTENT_ROUTING,
            outcome=DecisionOutcome.ABSTAINED,
            confidence=0.0,
            reason="disabled",  # type: ignore[arg-type]
        )

    monkeypatch.setattr(provider, "decide", malformed)

    decision = client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION})
    answer = client.post("/api/jev/ask", json={"question": ADMIN_QUESTION})

    assert decision.status_code == 200, decision.text
    assert decision.json()["abstention_reason"] == "malformed_output"
    assert answer.status_code == 200
    assert answer.json()["grounded"] is True


def test_over_cap_question_is_withheld_not_truncated(client):
    long_question = "administrative " + ("x" * 300)

    decision = client.post(
        "/api/jev/decisions/intent", json={"question": long_question}
    ).json()
    answer = client.post("/api/jev/ask", json={"question": long_question}).json()

    assert decision["abstention_reason"] == "insufficient_context"
    assert decision["provenance"]["over_cap_fields"] == ["question"]
    assert decision["provenance"]["withheld_fields"] == [
        {"name": "question", "reason": "over_cap"}
    ]
    assert long_question not in json.dumps(decision["provenance"])
    assert answer["grounded"] is True


def test_decisioning_does_not_mutate_task_state(client):
    before = client.get("/api/tasks", params={"status": "all"}).json()

    client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION})

    after = client.get("/api/tasks", params={"status": "all"}).json()
    assert before == after
