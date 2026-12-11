"""End-to-end ASK GOOSE tests through the real API and SQLAlchemy adapter."""
from __future__ import annotations

import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.application.ports.ai import ProviderUnavailableError
from app.application.services.demo_squadron_seed import SQUADRON_ID
from app.application.services.jev_context import JevContextAssembler
from app.config import Settings

DEMO_QUESTIONS = (
    "Where is my squadron spending the most time on administrative work rather than mission-critical tasks?",
    "What are the top three processes we could streamline or improve?",
    "What tasks can I delegate to members of my squad?",
    "Who appears to have capacity to take on more work this week?",
)


def _settings(tmp_path, **overrides) -> Settings:
    values: dict[str, Any] = {
        "database_url": f"sqlite:///{tmp_path}/jev_test.db",
        "operator_id": "maverick",
        "operator_display_name": "Maverick",
        "default_timezone": "America/New_York",
        "seed_on_startup": True,
        "fixed_now_utc": "2026-03-10T13:00:00",
        "jev_provider": "fake",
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


def test_status_reports_deterministic_fake(client):
    resp = client.get("/api/jev/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is True
    assert body["provider"] == "fake"
    assert body["provider_kind"] == "deterministic_fake"


@pytest.mark.parametrize("question", DEMO_QUESTIONS)
def test_four_demo_questions_are_grounded_and_cited(client, question):
    resp = client.post("/api/jev/ask", json={"question": question})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["available"] is True
    assert body["grounded"] is True, body
    assert body["citations"], body
    assert "Basis:" in body["answer"]
    assert "Recommendation" in body["answer"] or "Missing information" in body["answer"]
    counts = body["context_summary"]["item_counts"]
    assert counts["task"] > 0
    assert counts["member"] >= 10
    assert counts["team"] >= 4
    assert counts["position"] >= 5
    for citation in body["citations"]:
        assert citation["citation_id"] == f"{citation['kind']}:{citation['id']}"


def test_task_citations_resolve_to_real_records(client):
    resp = client.post("/api/jev/ask", json={"question": DEMO_QUESTIONS[0]})
    task_citations = [c for c in resp.json()["citations"] if c["kind"] == "task"]
    assert task_citations
    for citation in task_citations:
        task = client.get(f"/api/tasks/{citation['task_id']}")
        assert task.status_code == 200, task.text
        assert task.json()["id"] == citation["id"]


def test_private_task_owned_by_another_user_is_not_assembled(client):
    container = client.app.state.container
    from app.domain.tasks.entities import Task
    from app.domain.tasks.enums import TaskScope

    with container.database.create() as uow:
        secret = Task.create(
            id="private-secret-task",
            owner_id="someone-else",
            title="PRIVATE another user task must never appear",
            category="Personnel",
            now=container.clock.now_utc(),
            scope=TaskScope.PERSONAL,
        )
        uow.tasks.save(secret)
        uow.commit()

    assembler = JevContextAssembler(container.database, container.clock)
    context = assembler.assemble(container.auth_provider.resolve_current_principal(None), "all tasks")
    assert "task:private-secret-task" not in context.citation_ids
    assert all("PRIVATE another user" not in item.title for item in context.items)

    resp = client.post("/api/jev/ask", json={"question": "List every task in the database"})
    assert resp.status_code == 200
    assert "PRIVATE another user" not in resp.json()["answer"]
    assert all(c["id"] != "private-secret-task" for c in resp.json()["citations"])


def test_squadron_scoped_task_owned_by_another_user_is_assembled(client):
    from datetime import date

    from app.domain.tasks.entities import Task
    from app.domain.tasks.enums import TaskScope

    container = client.app.state.container
    with container.database.create() as uow:
        visible = Task.create(
            id="squadron-visible-task",
            owner_id="someone-else",
            title="SQUADRON visible task",
            category="Operations",
            now=container.clock.now_utc(),
            due_date=date(2026, 3, 1),
            scope=TaskScope.SQUADRON,
            squadron_id=SQUADRON_ID,
        )
        uow.tasks.save(visible)
        uow.commit()

    assembler = JevContextAssembler(container.database, container.clock)
    context = assembler.assemble(
        container.auth_provider.resolve_current_principal(None), "all tasks"
    )
    assert "task:squadron-visible-task" in context.citation_ids


def test_recurrence_successor_is_in_scope_aware_jev_context(client):
    from datetime import date

    from app.domain.tasks.entities import RecurrenceRule, Task
    from app.domain.tasks.enums import Frequency, TaskScope

    container = client.app.state.container
    now = container.clock.now_utc()
    rule = RecurrenceRule(
        id="rule-context",
        owner_id="maverick",
        name="Weekly context brief",
        frequency=Frequency.WEEKLY,
        interval=1,
        anchor_date=date(2026, 3, 9),
        created_at=now,
        day_of_week=0,
        next_occurrence=date(2026, 3, 16),
        occurrences_generated=1,
    )
    task = Task.create(
        id="recurring-context-task",
        owner_id="maverick",
        title="Weekly context brief",
        category="Operations",
        now=now,
        due_date=date(2026, 3, 9),
        series_id="series-context",
        recurrence_rule_id=rule.id,
        occurrence_number=1,
        scope=TaskScope.SQUADRON,
        squadron_id=SQUADRON_ID,
    )
    with container.database.create() as uow:
        uow.recurrence_rules.save(rule)
        uow.tasks.save(task)
        uow.commit()

    container.tasks.complete_task(
        container.auth_provider.resolve_current_principal(None), task.id
    )

    with container.database.create() as uow:
        successor = uow.tasks.find_open_by_recurrence_rule(rule.id, "maverick")
    assert successor is not None
    assert successor.squadron_id == SQUADRON_ID

    assembler = JevContextAssembler(container.database, container.clock)
    context = assembler.assemble(
        container.auth_provider.resolve_current_principal(None), "all tasks"
    )
    assert f"task:{successor.id}" in context.citation_ids


def test_provider_unavailable_degrades_without_breaking_app(client, monkeypatch):
    container = client.app.state.container
    provider = container.jev._provider

    def boom(_request):
        raise ProviderUnavailableError("simulated outage")

    monkeypatch.setattr(provider, "complete", boom)
    resp = client.post("/api/jev/ask", json={"question": DEMO_QUESTIONS[0]})
    assert resp.status_code == 200
    body = resp.json()
    assert body["available"] is False
    assert body["grounded"] is False
    assert body["citations"] == []
    assert "simulated outage" in body["warnings"][0]
    assert client.get("/api/dashboard").status_code == 200


def test_openhands_without_key_reports_unavailable_and_falls_back(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch, jev_provider="openhands")
    with test_client:
        status = test_client.get("/api/jev/status").json()
        assert status["available"] is False
        assert status["provider_kind"] == "live"
        assert "API key" in status["detail"]

        resp = test_client.post("/api/jev/ask", json={"question": DEMO_QUESTIONS[0]})
        assert resp.status_code == 200
        body = resp.json()
        assert body["available"] is True
        assert body["provider"] == "fake"
        assert body["provider_kind"] == "deterministic_fake"
        assert body["grounded"] is True
        assert body["citations"]
        assert any("Live provider unavailable" in warning for warning in body["warnings"])
        assert "API key" in body["detail"]


def test_provider_none_reports_unavailable(tmp_path, monkeypatch):
    app, test_client = _client(tmp_path, monkeypatch, jev_provider="none")
    with test_client:
        status = test_client.get("/api/jev/status").json()
        assert status["available"] is False
        assert status["provider_kind"] == "none"
        resp = test_client.post("/api/jev/ask", json={"question": DEMO_QUESTIONS[0]})
        assert resp.status_code == 200
        assert resp.json()["available"] is False
        assert test_client.get("/api/dashboard").status_code == 200


def test_follow_up_history_is_accepted(client):
    first = client.post("/api/jev/ask", json={"question": DEMO_QUESTIONS[0]}).json()
    resp = client.post(
        "/api/jev/ask",
        json={
            "question": "Which of those should I streamline first?",
            "history": [
                {"role": "user", "content": DEMO_QUESTIONS[0]},
                {"role": "assistant", "content": first["answer"]},
            ],
        },
    )
    assert resp.status_code == 200
    assert resp.json()["grounded"] is True


def test_context_is_bounded(client):
    resp = client.post("/api/jev/ask", json={"question": DEMO_QUESTIONS[1]})
    summary = resp.json()["context_summary"]
    assert summary["item_counts"]["task"] <= 40
    assert "omitted" in summary


def test_reassign_proposal_is_reviewable_and_not_executed(client):
    tasks = client.get("/api/tasks", params={"status": "open"}).json()["items"]
    candidate = next(t for t in tasks if t["assignee"] is None)
    before = client.get(f"/api/tasks/{candidate['id']}").json()

    resp = client.post(
        "/api/jev/proposals",
        json={
            "kind": "reassign_task",
            "task_id": candidate["id"],
            "assignee_id": "sundown",
            "rationale": "Sundown has the lightest recorded load.",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["persisted"] is False
    assert body["requires_approval"] is True
    assert body["change"]["assignee"] == {"kind": "user", "id": "sundown"}
    assert any(c["citation_id"] == f"task:{candidate['id']}" for c in body["citations"])
    assert any(c["citation_id"] == "member:sundown" for c in body["citations"])

    after = client.get(f"/api/tasks/{candidate['id']}").json()
    assert after["assignee"] == before["assignee"]


def test_proposal_rejects_non_member_assignee(client):
    tasks = client.get("/api/tasks", params={"status": "open"}).json()["items"]
    candidate = next(t for t in tasks if t["assignee"] is None)
    resp = client.post(
        "/api/jev/proposals",
        json={"kind": "reassign_task", "task_id": candidate["id"], "assignee_id": "outsider"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "validation_error"


class _FakeOpenHandsLLM:
    """A deterministic stand-in for the SDK LLM, used only by the API test."""

    def __init__(self, *, error: Exception | None = None) -> None:
        self._error = error

    def completion(self, messages, tools=None, **kwargs):  # noqa: ANN001, ANN201, ARG002
        if self._error is not None:
            raise self._error
        text = messages[-1].content
        match = re.search(r'"citation_id":"(task:[^"]+)"', text)
        citation = match.group(1) if match else "task:missing"
        return type(
            "Response",
            (),
            {
                "message": type(
                    "Message",
                    (),
                    {"content": [type("Block", (), {"text": f"Administrative load is concentrated here [{citation}]."})()]},
                )(),
                "metrics": {
                    "accumulated_token_usage": {"prompt_tokens": 1, "completion_tokens": 1}
                },
                "raw_response": {
                    "choices": [{"finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1, "completion_tokens": 1},
                },
            },
        )()


class _FakeAuthError(Exception):
    pass


_FakeAuthError.__name__ = "LLMAuthenticationError"


def _openhands_client(tmp_path, monkeypatch, llm):
    import app.ai.providers.openhands as openhands_module

    monkeypatch.setattr(openhands_module, "_default_llm_factory", lambda: lambda **_: llm)
    monkeypatch.setattr(openhands_module, "_default_message_builder", lambda: lambda message: message)
    return _client(
        tmp_path,
        monkeypatch,
        jev_provider="openhands",
        jev_openhands_api_key="sk-test",
    )


def test_openhands_provider_reports_live_and_returns_grounded_answer(tmp_path, monkeypatch):
    app, test_client = _openhands_client(tmp_path, monkeypatch, _FakeOpenHandsLLM())
    with test_client:
        status = test_client.get("/api/jev/status").json()
        assert status["available"] is True
        assert status["provider"] == "openhands/deepseek-v4.1-flash"
        assert status["provider_kind"] == "live"

        resp = test_client.post("/api/jev/ask", json={"question": DEMO_QUESTIONS[0]})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["available"] is True
        assert body["provider"] == "openhands/deepseek-v4.1-flash"
        assert body["provider_kind"] == "live"
        assert body["grounded"] is True, body
        assert body["citations"]


def test_openhands_auth_failure_falls_back_to_deterministic(tmp_path, monkeypatch):
    app, test_client = _openhands_client(
        tmp_path, monkeypatch, _FakeOpenHandsLLM(error=_FakeAuthError("bad key"))
    )
    with test_client:
        resp = test_client.post("/api/jev/ask", json={"question": DEMO_QUESTIONS[0]})
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["available"] is True
        assert body["provider"] == "fake"
        assert body["provider_kind"] == "deterministic_fake"
        assert body["grounded"] is True
        assert any("Live provider unavailable; deterministic analysis shown." in w for w in body["warnings"])
        assert test_client.get("/api/dashboard").status_code == 200
