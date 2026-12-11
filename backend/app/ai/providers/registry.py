"""Single composition point for concrete Jev providers."""
from __future__ import annotations

from ...application.ports.ai import JevProvider
from ...config import Settings
from .fake import FakeJevProvider
from .openhands import OpenHandsJevProvider

_OPENHANDS_NAMES = frozenset({"openhands", "openhands_sdk", "openhands-sdk"})


def build_jev_provider(settings: Settings) -> JevProvider | None:
    """Build the configured provider; the default is offline and deterministic."""
    name = settings.jev_provider.strip().lower()
    if name in {"none", "off", ""}:
        return None
    if name == "fake":
        return FakeJevProvider()
    if name in _OPENHANDS_NAMES:
        return _build_openhands_provider(settings)
    raise ValueError(f"unknown Jev provider: {name!r}")


def _build_openhands_provider(settings: Settings) -> JevProvider:
    model = settings.jev_model.strip()
    if not model.startswith("openhands/"):
        raise ValueError(
            "READY_ROOM_JEV_MODEL must use the 'openhands/' provider prefix"
        )
    key = settings.jev_openhands_api_key
    # A missing key is not fatal: the provider is constructed unavailable, so
    # ASK GOOSE reports the reason and falls back to deterministic analysis
    # without attempting a live call.  A bare model id remains a hard error
    # because it could route a credential to an unchosen host.
    return OpenHandsJevProvider(
        model=model,
        api_key=key.get_secret_value() if key is not None else None,
        timeout_seconds=settings.jev_timeout_seconds,
        max_output_tokens=settings.jev_max_output_tokens,
        reasoning_effort=settings.jev_reasoning_effort,
    )
