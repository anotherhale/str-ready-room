"""Single composition point for concrete decision providers."""
from __future__ import annotations

from ...application.ports.decisioning import DecisionProvider
from ...config import LIVE_DECISION_PROVIDERS, Settings
from .fake import FakeDecisionProvider
from .systemone import DEFAULT_ENDPOINT, DEFAULT_MODEL, SystemOneDecisionProvider

_DISABLED = {"none", "off", ""}


def build_decision_provider(settings: Settings) -> DecisionProvider | None:
    """Build the configured provider; the default is offline and deterministic.

    Selecting the live TypeSafe/System One service without a credential is a
    configuration error that fails at startup.  There is no silent fallback to
    the offline provider: a missing key must never look like a working decision
    path.
    """
    name = settings.decision_provider.strip().lower()
    if name in _DISABLED:
        return None
    if name == "fake":
        return FakeDecisionProvider()
    if name in LIVE_DECISION_PROVIDERS:
        api_key = (settings.decision_systemone_api_key or "").strip()
        if not api_key:
            raise ValueError(
                "the TypeSafe/System One decision provider requires an API key; "
                "refusing to start without one"
            )
        return SystemOneDecisionProvider(
            endpoint=(settings.decision_systemone_endpoint or DEFAULT_ENDPOINT).strip(),
            api_key=api_key,
            model=(settings.decision_systemone_model or DEFAULT_MODEL).strip(),
        )
    raise ValueError(f"unknown decision provider: {name!r}")


__all__ = ["build_decision_provider"]
