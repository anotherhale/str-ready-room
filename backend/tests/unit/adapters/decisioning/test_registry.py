"""Decision provider registry: offline default, closed vendor surface."""
from __future__ import annotations

import pytest
from pydantic import SecretStr
from pydantic import ValidationError as PydanticValidationError

from app.config import Settings
from app.decisioning.providers.fake import FakeDecisionProvider
from app.decisioning.providers.registry import build_decision_provider
from app.decisioning.providers.systemone import (
    DEFAULT_MODEL,
    SystemOneDecisionProvider,
)

#: Every environment name the contract accepts.  ``READY_ROOM_DECISION_SYSTEMONE_*``
#: is the documented name; the others are aliases for an existing deployment.
_API_KEY_ENV_NAMES = (
    "READY_ROOM_DECISION_SYSTEMONE_API_KEY",
    "READY_ROOM_SYSTEMONE_API_KEY",
    "DECISIONING_SYSTEMONE_API_KEY",
)
_ENDPOINT_ENV_NAMES = (
    "READY_ROOM_DECISION_SYSTEMONE_ENDPOINT",
    "READY_ROOM_SYSTEMONE_ENDPOINT",
    "DECISIONING_SYSTEMONE_ENDPOINT",
)
_MODEL_ENV_NAMES = (
    "READY_ROOM_DECISION_SYSTEMONE_MODEL",
    "READY_ROOM_SYSTEMONE_MODEL",
    "DECISIONING_SYSTEMONE_MODEL",
)

_ENDPOINT = "https://systemone.example.test/v1/systemone"


def test_registry_defaults_to_offline_fake() -> None:
    provider = build_decision_provider(Settings())

    assert isinstance(provider, FakeDecisionProvider)


@pytest.mark.parametrize("name", ["none", "off", ""])
def test_registry_can_disable_decisioning(name: str) -> None:
    assert build_decision_provider(Settings(decision_provider=name)) is None


def test_registry_rejects_unknown_provider() -> None:
    with pytest.raises(ValueError, match="unknown decision provider"):
        build_decision_provider(Settings(decision_provider="unconfigured-vendor"))


@pytest.mark.parametrize("name", ["typesafe", "typesafe_jev", "systemone"])
def test_live_provider_requires_an_api_key(name: str) -> None:
    settings = Settings(decision_provider=name, decision_systemone_endpoint=_ENDPOINT)
    with pytest.raises(ValueError, match="API_KEY is not set"):
        build_decision_provider(settings)


def test_live_provider_requires_an_explicit_endpoint() -> None:
    settings = Settings(decision_provider="typesafe", decision_systemone_api_key=SecretStr("sk-test"))
    with pytest.raises(ValueError, match="ENDPOINT is not set"):
        build_decision_provider(settings)


def test_live_provider_is_built_from_configuration() -> None:
    provider = build_decision_provider(
        Settings(
            decision_provider="typesafe",
            decision_systemone_api_key=SecretStr("sk-test"),
            decision_systemone_endpoint=_ENDPOINT,
        )
    )

    assert isinstance(provider, SystemOneDecisionProvider)
    assert provider.endpoint == _ENDPOINT
    assert provider.model == DEFAULT_MODEL


def test_live_provider_honours_configured_endpoint_and_model() -> None:
    provider = build_decision_provider(
        Settings(
            decision_provider="systemone",
            decision_systemone_api_key=SecretStr("sk-test"),
            decision_systemone_endpoint="https://example.test/v1/systemone",
            decision_systemone_model="jev-custom",
        )
    )

    assert isinstance(provider, SystemOneDecisionProvider)
    assert provider.endpoint == "https://example.test/v1/systemone"
    assert provider.model == "jev-custom"


def test_api_key_without_a_live_provider_is_a_configuration_error() -> None:
    settings = Settings(decision_systemone_api_key=SecretStr("sk-test"))
    with pytest.raises(ValueError, match="not typesafe"):
        build_decision_provider(settings)


def test_live_provider_requires_an_https_endpoint() -> None:
    settings = Settings(
        decision_provider="typesafe",
        decision_systemone_api_key=SecretStr("sk-test"),
        decision_systemone_endpoint="http://insecure.test/x",
    )
    with pytest.raises(ValueError, match="https"):
        build_decision_provider(settings)


def test_decision_timeout_is_bounded_at_startup() -> None:
    assert Settings().decision_timeout_seconds == 20.0

    with pytest.raises(PydanticValidationError):
        Settings(decision_timeout_seconds=0)
    with pytest.raises(PydanticValidationError):
        Settings(decision_timeout_seconds=121)


@pytest.mark.parametrize("env_name", _API_KEY_ENV_NAMES)
def test_api_key_is_read_from_every_documented_environment_name(
    env_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(env_name, "sk-from-env")

    settings = Settings()

    assert settings.decision_systemone_api_key is not None
    assert settings.decision_systemone_api_key.get_secret_value() == "sk-from-env"


@pytest.mark.parametrize("env_name", _ENDPOINT_ENV_NAMES)
def test_endpoint_is_read_from_every_documented_environment_name(
    env_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(env_name, _ENDPOINT)

    assert Settings().decision_systemone_endpoint == _ENDPOINT


@pytest.mark.parametrize("env_name", _MODEL_ENV_NAMES)
def test_model_is_read_from_every_documented_environment_name(
    env_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(env_name, "jev-test-model")

    assert Settings().decision_systemone_model == "jev-test-model"


def test_live_provider_is_built_from_the_documented_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("READY_ROOM_DECISION_PROVIDER", "systemone")
    monkeypatch.setenv("READY_ROOM_SYSTEMONE_API_KEY", "sk-from-env")
    monkeypatch.setenv("READY_ROOM_SYSTEMONE_ENDPOINT", _ENDPOINT)
    monkeypatch.setenv("READY_ROOM_SYSTEMONE_MODEL", "jev-test-model")

    provider = build_decision_provider(Settings())

    assert isinstance(provider, SystemOneDecisionProvider)
    assert provider.name == "systemone"
