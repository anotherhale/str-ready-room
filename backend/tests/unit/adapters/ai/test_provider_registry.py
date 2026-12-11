import pytest
from pydantic import SecretStr, ValidationError

from app.ai.providers import openhands as openhands_module
from app.ai.providers.fake import FakeJevProvider
from app.ai.providers.openhands import OpenHandsJevProvider
from app.ai.providers.registry import build_jev_provider
from app.config import Settings


def test_registry_defaults_to_offline_fake() -> None:
    provider = build_jev_provider(Settings())

    assert isinstance(provider, FakeJevProvider)


@pytest.mark.parametrize("name", ["none", "off", ""])
def test_registry_can_disable_jev(name: str) -> None:
    provider = build_jev_provider(Settings(jev_provider=name))

    assert provider is None


def test_registry_rejects_unknown_provider() -> None:
    with pytest.raises(ValueError, match="unknown Jev provider"):
        build_jev_provider(Settings(jev_provider="unconfigured-vendor"))


def test_registry_builds_openhands_provider(monkeypatch) -> None:
    monkeypatch.setattr(openhands_module, "_default_llm_factory", lambda: lambda **_: object())
    monkeypatch.setattr(openhands_module, "_default_message_builder", lambda: lambda message: message)

    provider = build_jev_provider(
        Settings(jev_provider="openhands", jev_openhands_api_key=SecretStr("sk-test"))
    )

    assert isinstance(provider, OpenHandsJevProvider)
    assert provider.available is True
    assert provider.name == "openhands/deepseek-v4.1-flash"


def test_registry_reports_openhands_unavailable_without_key() -> None:
    provider = build_jev_provider(Settings(jev_provider="openhands"))

    assert isinstance(provider, OpenHandsJevProvider)
    assert provider.available is False
    assert "API key" in (provider.status_detail or "")


def test_registry_requires_openhands_model_prefix() -> None:
    with pytest.raises(ValueError, match="openhands/"):
        build_jev_provider(
            Settings(
                jev_provider="openhands",
                jev_model="deepseek-v4.1-flash",
                jev_openhands_api_key=SecretStr("sk-test"),
            )
        )


def test_settings_ignores_generic_llm_api_key(monkeypatch) -> None:
    monkeypatch.setenv("LLM_API_KEY", "sk-unrelated-vendor-key")
    for name in (
        "READY_ROOM_OPENHANDS_API_KEY",
        "READY_ROOM_JEV_OPENHANDS_API_KEY",
        "OPENHANDS_LLM_API_KEY",
    ):
        monkeypatch.delenv(name, raising=False)

    settings = Settings()

    assert settings.jev_openhands_api_key is None


def test_settings_rejects_fractional_timeout(monkeypatch) -> None:
    monkeypatch.setenv("READY_ROOM_JEV_TIMEOUT_SECONDS", "12.5")

    with pytest.raises(ValidationError):
        Settings()
