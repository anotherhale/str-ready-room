"""Decision-audit wiring through the real API, container, and SQLAlchemy adapter.

Covers the retrieval path (squadron-scoped, permission-gated, bounded), the
audit status surfaced on an intent routing, the disabled store, and strict-mode
failure semantics: an evaluation that could not be recorded is never presented
as a decision.
"""
from __future__ import annotations

from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.domain.decisioning.audit import DecisionAuditRecord

ADMIN_QUESTION = (
    "Where is my squadron spending the most time on administrative work rather "
    "than mission-critical tasks?"
)


def _settings(tmp_path, **overrides) -> Settings:
    values = {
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


def _foreign_record(squadron_id: str) -> DecisionAuditRecord:
    return DecisionAuditRecord(
        decision_id="foreign-1",
        squadron_id=squadron_id,
        recorded_at=datetime(2026, 3, 10, 12, 0, 0),
        decision_type="intent_routing",
        context_hash="c" * 64,
        context_schema_version="context.v1",
        classification_ceiling="internal",
        provider="fake",
        provider_version="1.0.0",
        contract_version="decision.v1",
        confidence=0.7,
        threshold=0.5,
        policy_version="policy.v1",
        timeout_seconds=20.0,
        outcome="abstained",
        abstention_reason="low_confidence",
        latency_ms=3.0,
    )


def _squadron_id(client) -> str:
    container = client.app.state.container
    with container.database.create() as uow:
        roster = uow.squadron.get_roster("maverick")
    assert roster is not None
    return roster.squadron_id


def _audit_count(client) -> int:
    container = client.app.state.container
    with container.database.create() as uow:
        return uow.decision_audit.count(_squadron_id(client))


def test_audit_store_is_enabled_by_default_but_not_required() -> None:
    assert Settings.model_fields["decision_audit_enabled"].default is True
    assert Settings.model_fields["decision_audit_required"].default is False


def test_intent_routing_reports_a_durable_audit_record(client):
    body = client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION}).json()

    assert body["audit_status"] == "persisted"
    assert body["audit_record_id"]
    assert body["audit_error"] is None

    page = client.get("/api/jev/decisions/audit").json()

    assert page["total"] == 1
    record = page["records"][0]
    assert record["decision_id"] == body["audit_record_id"]
    assert record["outcome"] == body["provenance"]["outcome"]
    assert record["context_hash"] == body["provenance"]["context_hash"]


def test_audit_payload_carries_no_question_text(client):
    client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION})

    body = client.get("/api/jev/decisions/audit").text

    assert ADMIN_QUESTION not in body
    assert "administrative work rather" not in body


def test_audit_listing_requires_the_audit_permission(client, monkeypatch):
    class _Denied:
        def authorize(self, _principal, _permission):
            return type(
                "Denied",
                (),
                {"allowed": False, "reason": "not permitted", "code": "forbidden"},
            )()

    monkeypatch.setattr(client.app.state.container.decision_audit, "_authorizer", _Denied())

    assert client.get("/api/jev/decisions/audit").status_code == 403


def test_audit_listing_excludes_another_squadrons_records(client):
    container = client.app.state.container
    with container.database.create() as uow:
        uow.decision_audit.append(_foreign_record("squadron-bravo"))
        uow.commit()

    client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION})
    page = client.get("/api/jev/decisions/audit").json()

    assert page["total"] == 1
    assert [record["decision_id"] for record in page["records"]] != ["foreign-1"]


def test_audit_listing_rejects_unbounded_paging(client):
    assert client.get("/api/jev/decisions/audit", params={"limit": 0}).status_code == 422
    assert client.get("/api/jev/decisions/audit", params={"limit": 201}).status_code == 422
    assert client.get("/api/jev/decisions/audit", params={"offset": -1}).status_code == 422


def test_disabled_store_skips_recording(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch, decision_audit_enabled=False)
    with test_client:
        body = test_client.post(
            "/api/jev/decisions/intent", json={"question": ADMIN_QUESTION}
        ).json()
        page = test_client.get("/api/jev/decisions/audit").json()

    assert body["audit_status"] == "skipped_disabled"
    assert body["audit_record_id"] is None
    assert page["total"] == 0


def test_strict_mode_never_presents_an_unaudited_decision(client, monkeypatch):
    container = client.app.state.container

    class _BrokenDatabase:
        def create(self):
            raise RuntimeError("audit store offline")

    monkeypatch.setattr(container.decision_audit, "_database", _BrokenDatabase())
    monkeypatch.setattr(container.decision_audit, "_required", True)

    body = client.post("/api/jev/decisions/intent", json={"question": ADMIN_QUESTION}).json()

    assert body["audit_status"] == "failed"
    assert body["audit_error"] == "audit_write_failed"
    assert body["source"] == "abstained"
    assert body["abstention_reason"] == "audit_unavailable"
    assert body["intent"] == "administrative_load"
    assert _audit_count(client) == 0
