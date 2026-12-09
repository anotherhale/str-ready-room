"""Durable decision audit through the real API, database, and authorization."""
from __future__ import annotations

import json
import logging
import time
from datetime import datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.application.dto.decision_audit import DecisionAuditRecord
from app.application.dto.decisioning import DecisionProvenance
from app.application.ports.persistence import PersistenceError
from app.config import Settings
from app.decisioning.providers.fake import FakeDecisionProvider
from app.domain.decisioning.decision import (
    AbstentionReason,
    Decision,
    DecisionKind,
    DecisionOutcome,
)

QUESTION = (
    "Where is my squadron spending the most time on administrative work rather "
    "than mission-critical tasks?"
)


def _settings(tmp_path, **overrides) -> Settings:
    values: dict[str, Any] = {
        "database_url": f"sqlite:///{tmp_path}/decision_audit_test.db",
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


def _provenance() -> DecisionProvenance:
    return DecisionProvenance(
        decision_type="intent_routing",
        context_hash="b" * 64,
        context_schema_version="1.0",
        classification_ceiling="internal",
        provider="fake",
        provider_version="1.0",
        contract_version="1.0",
        confidence=0.9,
        threshold=0.5,
        policy_version="1.0",
        timeout_seconds=20.0,
        outcome="decided",
        abstention_reason=None,
        chosen_value="administrative_load",
        score=None,
        latency_ms=1.0,
        correlation_id="corr-x",
        excluded_fields=(),
        over_cap_fields=(),
        withheld_fields=(),
        resource_refs=(),
    )


def test_intent_records_a_persisted_audit_record_and_reads_it_back(client):
    body = client.post("/api/jev/decisions/intent", json={"question": QUESTION}).json()

    audit = body["audit"]
    assert audit is not None
    assert audit["persisted"] is True
    assert audit["failure"] is None
    assert audit["audit_id"]

    listing = client.get("/api/jev/decisions/audit").json()
    assert listing["count"] >= 1
    record = listing["records"][0]
    assert record["audit_id"] == audit["audit_id"]
    assert record["squadron_id"]
    assert record["provenance"]["decision_type"] == "intent_routing"
    assert QUESTION not in json.dumps(listing)


def test_new_fields_expose_only_the_chosen_option_and_no_question(client, monkeypatch):
    from app.application.services.jev_decisions import INTENT_CANDIDATES

    container = client.app.state.container
    monkeypatch.setattr(container.decision, "_provider", FakeDecisionProvider(confidence=0.9))

    client.post("/api/jev/decisions/intent", json={"question": QUESTION})
    record = client.get("/api/jev/decisions/audit").json()["records"][0]

    provenance = record["provenance"]
    assert provenance["chosen_value"] in INTENT_CANDIDATES
    for forbidden in ("question", "prompt", "principal", "secret", "raw_context"):
        assert forbidden not in provenance
    assert QUESTION not in json.dumps(record)
    assert "maverick" not in json.dumps(record)


def test_abstentions_are_durably_audited(client, monkeypatch):
    container = client.app.state.container
    provider = container.decision._provider

    def abstain(_request):
        return Decision(
            kind=DecisionKind.INTENT_ROUTING,
            outcome=DecisionOutcome.ABSTAINED,
            confidence=0.1,
            reason=AbstentionReason.LOW_CONFIDENCE,
        )

    monkeypatch.setattr(provider, "decide", abstain)

    body = client.post("/api/jev/decisions/intent", json={"question": QUESTION}).json()

    assert body["audit"]["persisted"] is True
    record = client.get("/api/jev/decisions/audit").json()["records"][0]
    assert record["provenance"]["outcome"] == "abstained"
    assert record["provenance"]["abstention_reason"] == "low_confidence"
    assert record["provenance"]["chosen_value"] is None
    assert record["provenance"]["score"] is None


def test_no_audit_is_written_when_no_provider_is_configured(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch, decision_provider="none")
    with test_client:
        body = test_client.post("/api/jev/decisions/intent", json={"question": QUESTION}).json()
        listing = test_client.get("/api/jev/decisions/audit").json()

    assert body["audit"] is None
    assert listing["count"] == 0


def test_audit_read_requires_audit_read_permission(client, monkeypatch):
    class _Denied:
        def authorize(self, _principal, _permission):
            return type(
                "Denied",
                (),
                {"allowed": False, "reason": "not permitted", "code": "forbidden"},
            )()

    container = client.app.state.container
    monkeypatch.setattr(container.decision_audit, "_authorizer", _Denied())

    assert client.get("/api/jev/decisions/audit").status_code == 403


def test_audit_read_is_tenant_scoped(client):
    container = client.app.state.container
    foreign = DecisionAuditRecord.create(
        audit_id="foreign-audit",
        recorded_at=datetime(2026, 3, 10, 13, 0, 0),
        squadron_id="some-other-squadron",
        provenance=_provenance(),
    )
    with container.decision_audit._database.create() as uow:
        uow.decision_audit.append(foreign)
        uow.commit()

    client.post("/api/jev/decisions/intent", json={"question": QUESTION})
    listing = client.get("/api/jev/decisions/audit").json()

    ids = [record["audit_id"] for record in listing["records"]]
    assert "foreign-audit" not in ids


def test_persistence_failure_is_reported_and_never_breaks_the_decision(client, monkeypatch):
    class _BrokenDatabase:
        def create(self):
            raise PersistenceError("simulated audit outage")

    container = client.app.state.container
    monkeypatch.setattr(container.decision_audit, "_database", _BrokenDatabase())

    decision = client.post("/api/jev/decisions/intent", json={"question": QUESTION})
    answer = client.post("/api/jev/ask", json={"question": QUESTION})

    assert decision.status_code == 200
    audit = decision.json()["audit"]
    assert audit["persisted"] is False
    assert audit["audit_id"] is None
    assert audit["failure"] == "persistence_unavailable"
    assert answer.status_code == 200
    assert answer.json()["grounded"] is True


def test_provider_error_is_audited_as_abstained_without_the_question(client, monkeypatch):
    container = client.app.state.container

    def explode(_request):
        raise RuntimeError("simulated provider failure")

    monkeypatch.setattr(container.decision._provider, "decide", explode)

    body = client.post("/api/jev/decisions/intent", json={"question": QUESTION}).json()

    assert body["audit"]["persisted"] is True
    record = client.get("/api/jev/decisions/audit").json()["records"][0]
    assert record["provenance"]["outcome"] == "abstained"
    assert record["provenance"]["abstention_reason"] == "provider_error"
    assert QUESTION not in json.dumps(record)


def test_provider_timeout_is_audited_as_abstained(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch, decision_timeout_seconds=0.05)
    with test_client:
        container = app.state.container

        def slow(_request):
            time.sleep(0.3)
            return Decision(
                kind=DecisionKind.INTENT_ROUTING,
                outcome=DecisionOutcome.ABSTAINED,
                confidence=0.0,
                reason=AbstentionReason.PROVIDER_ERROR,
            )

        monkeypatch.setattr(container.decision._provider, "decide", slow)

        body = test_client.post(
            "/api/jev/decisions/intent", json={"question": QUESTION}
        ).json()

        assert body["audit"]["persisted"] is True
        record = test_client.get("/api/jev/decisions/audit").json()["records"][0]
        assert record["provenance"]["outcome"] == "abstained"
        assert record["provenance"]["abstention_reason"] == "provider_error"


def test_disabled_decisioning_with_a_provider_writes_no_audit(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch, decision_enabled=False)
    with test_client:
        # The audit service is wired; only the evaluation is absent, so this
        # proves a disabled feature reports no audit attempt, not a failed write.
        assert test_client.app.state.container.decision_audit is not None
        body = test_client.post(
            "/api/jev/decisions/intent", json={"question": QUESTION}
        ).json()

        assert body["audit"] is None
        assert test_client.get("/api/jev/decisions/audit").json()["count"] == 0


def test_unwired_audit_is_not_reported_when_no_evaluation_happened(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch, decision_provider="none")
    with test_client:
        monkeypatch.setattr(test_client.app.state.container.jev_decisions, "_audit", None)
        body = test_client.post(
            "/api/jev/decisions/intent", json={"question": QUESTION}
        ).json()

    assert body["audit"] is None


def test_failure_log_carries_no_question_or_principal(client, monkeypatch, caplog):
    class _BrokenDatabase:
        def create(self):
            raise PersistenceError("simulated audit outage")

    container = client.app.state.container
    monkeypatch.setattr(container.decision_audit, "_database", _BrokenDatabase())

    with caplog.at_level(logging.WARNING, logger="ready_room.decision_audit"):
        client.post("/api/jev/decisions/intent", json={"question": QUESTION})

    assert "persistence_unavailable" in caplog.text
    assert QUESTION not in caplog.text
    assert "maverick" not in caplog.text


def test_unwired_audit_service_is_reported_as_not_configured(client, monkeypatch):
    container = client.app.state.container
    monkeypatch.setattr(container.jev_decisions, "_audit", None)

    body = client.post("/api/jev/decisions/intent", json={"question": QUESTION}).json()

    assert body["audit"]["persisted"] is False
    assert body["audit"]["failure"] == "audit_not_configured"
    assert body["audit"]["audit_id"] is None


def test_high_confidence_decision_is_audited_as_decided(client, monkeypatch):
    container = client.app.state.container
    monkeypatch.setattr(container.decision, "_provider", FakeDecisionProvider(confidence=0.9))

    body = client.post("/api/jev/decisions/intent", json={"question": QUESTION}).json()

    assert body["source"] == "decision"
    assert body["audit"]["persisted"] is True
    record = client.get("/api/jev/decisions/audit").json()["records"][0]
    assert record["provenance"]["outcome"] == "decided"
    assert record["provenance"]["chosen_value"] == "administrative_load"
    assert record["provenance"]["score"] is None


def test_audit_records_survive_and_accumulate_without_mutation(client):
    first = client.post("/api/jev/decisions/intent", json={"question": QUESTION}).json()
    second = client.post("/api/jev/decisions/intent", json={"question": QUESTION}).json()

    listing = client.get("/api/jev/decisions/audit").json()

    ids = {record["audit_id"] for record in listing["records"]}
    assert {first["audit"]["audit_id"], second["audit"]["audit_id"]} <= ids
    assert listing["count"] == 2


def test_demo_reset_keeps_audit_evidence_visible(client):
    first = client.post("/api/jev/decisions/intent", json={"question": QUESTION}).json()
    assert first["audit"]["persisted"] is True

    assert client.post("/api/demo/reset").status_code == 200

    listing = client.get("/api/jev/decisions/audit").json()
    ids = {record["audit_id"] for record in listing["records"]}
    assert first["audit"]["audit_id"] in ids
    assert listing["count"] == 1

