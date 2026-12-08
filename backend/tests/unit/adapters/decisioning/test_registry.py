"""Decision provider registry: offline default, closed vendor surface."""
from __future__ import annotations

import pytest

from app.config import Settings
from app.decisioning.providers.fake import FakeDecisionProvider
from app.decisioning.providers.registry import build_decision_provider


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
def test_unverified_typesafe_is_a_configuration_error_not_an_adapter(name: str) -> None:
    with pytest.raises(ValueError, match="contract has not been verified"):
        build_decision_provider(Settings(decision_provider=name))
