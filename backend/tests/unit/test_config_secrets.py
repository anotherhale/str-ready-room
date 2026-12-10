"""Regression tests: no secret reaches a startup configuration error.

A pydantic ``model_validator`` error embeds the whole merged settings input in
``exc.errors()[0]["input"]`` and a truncated rendering in ``str(exc)``, which
printed the System One API key and the CalDAV/IMAP passwords at startup.  The
cross-field check now runs in the provider registry (a message-only
``ValueError``), the secrets are ``SecretStr``, and field errors carry only the
offending field, so a canary value must never appear in any error surface.
"""
from __future__ import annotations

import json
from typing import Any

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.config import Settings
from app.decisioning.providers.registry import build_decision_provider

CANARY_KEY = "sk-CANARY-APIKEY-9f8e7d"
CANARY_CALDAV = "caldav-CANARY-PASSWORD-123"
CANARY_IMAP = "imap-CANARY-PASSWORD-456"
CANARIES = (CANARY_KEY, CANARY_CALDAV, CANARY_IMAP)


def _assert_no_secret(exc: BaseException) -> None:
    rendered = f"{exc!s}\n{exc!r}"
    errors = exc.errors() if isinstance(exc, PydanticValidationError) else []
    errors_json = json.dumps(errors, default=str)
    for canary in CANARIES:
        assert canary not in rendered, f"secret leaked into the error text: {canary!r}"
        assert canary not in errors_json, f"secret leaked into exc.errors(): {canary!r}"


@pytest.fixture
def secret_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("READY_ROOM_DECISION_SYSTEMONE_API_KEY", CANARY_KEY)
    monkeypatch.setenv("READY_ROOM_CALDAV_PASSWORD", CANARY_CALDAV)
    monkeypatch.setenv("READY_ROOM_IMAP_PASSWORD", CANARY_IMAP)


def test_live_provider_without_a_key_never_prints_secrets(
    secret_env: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("READY_ROOM_DECISION_SYSTEMONE_API_KEY")
    settings = Settings(
        decision_provider="typesafe",
        decision_systemone_endpoint="https://systemone.example.test/v1/systemone",
    )

    with pytest.raises(ValueError, match="API_KEY is not set") as exc_info:
        build_decision_provider(settings)

    _assert_no_secret(exc_info.value)


def test_live_provider_with_a_non_https_endpoint_never_prints_secrets(
    secret_env: None,
) -> None:
    settings = Settings(
        decision_provider="typesafe",
        decision_systemone_endpoint="http://insecure.test/x",
    )

    with pytest.raises(ValueError, match="https") as exc_info:
        build_decision_provider(settings)

    _assert_no_secret(exc_info.value)


def test_api_key_without_a_live_provider_never_prints_secrets(secret_env: None) -> None:
    settings = Settings()

    with pytest.raises(ValueError, match="not typesafe") as exc_info:
        build_decision_provider(settings)

    _assert_no_secret(exc_info.value)


def test_unrelated_field_error_never_prints_secrets(secret_env: None) -> None:
    with pytest.raises(PydanticValidationError) as exc_info:
        Settings(decision_timeout_seconds=0)

    _assert_no_secret(exc_info.value)


def test_secret_fields_are_secretstr(secret_env: None) -> None:
    settings = Settings()

    assert settings.decision_systemone_api_key is not None
    assert settings.decision_systemone_api_key.get_secret_value() == CANARY_KEY
    assert CANARY_KEY not in repr(settings.decision_systemone_api_key)
    assert settings.caldav_password.get_secret_value() == CANARY_CALDAV
    assert CANARY_CALDAV not in repr(settings.caldav_password)
    assert settings.imap_password.get_secret_value() == CANARY_IMAP
    assert CANARY_IMAP not in repr(settings.imap_password)


def test_no_vendor_default_endpoint_is_baked_in() -> None:
    settings: Any = Settings()

    assert settings.decision_systemone_endpoint == ""
