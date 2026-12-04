"""Single composition point for concrete Jev providers."""
from __future__ import annotations

from ...application.ports.ai import JevProvider
from ...config import Settings
from .fake import FakeJevProvider


def build_jev_provider(settings: Settings) -> JevProvider | None:
    """Build the configured provider; the default is offline and deterministic."""
    name = settings.jev_provider.strip().lower()
    if name in {"none", "off", ""}:
        return None
    if name == "fake":
        return FakeJevProvider()
    raise ValueError(f"unknown Jev provider: {name!r}")
