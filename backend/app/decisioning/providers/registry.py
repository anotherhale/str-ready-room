"""Single composition point for concrete decision providers."""
from __future__ import annotations

from ...application.ports.decisioning import DecisionProvider
from ...config import Settings
from .fake import FakeDecisionProvider

_DISABLED = {"none", "off", ""}

#: Names reserved for a vendor whose service contract has not been verified.
#: Selecting one is a configuration error, never a silent fallback and never an
#: invented endpoint.
_UNVERIFIED_VENDORS = {"typesafe", "typesafe_jev", "typesafe-jev", "systemone", "system_one"}


def build_decision_provider(settings: Settings) -> DecisionProvider | None:
    """Build the configured provider; the default is offline and deterministic."""
    name = settings.decision_provider.strip().lower()
    if name in _DISABLED:
        return None
    if name == "fake":
        return FakeDecisionProvider()
    if name in _UNVERIFIED_VENDORS:
        raise ValueError(
            "TypeSafe JEV decision provider is not implemented: its authoritative service "
            "contract has not been verified. See docs/decision-intelligence/README.md."
        )
    raise ValueError(f"unknown decision provider: {name!r}")


__all__ = ["build_decision_provider"]
