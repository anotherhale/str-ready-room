import pytest

from app.ai.providers.fake import FakeJevProvider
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
