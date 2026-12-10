"""Single composition point for concrete decision providers."""
from __future__ import annotations

from ...application.ports.decisioning import DecisionProvider
from ...config import LIVE_DECISION_PROVIDERS, Settings
from .fake import FakeDecisionProvider
from .systemone import DEFAULT_MODEL, SystemOneDecisionProvider

_DISABLED = {"none", "off", ""}


def build_decision_provider(settings: Settings) -> DecisionProvider | None:
    """Build the configured provider; the default is offline and deterministic.

    The live TypeSafe/System One service requires both a credential and an
    explicit https endpoint, and fails at startup without either.  There is no
    silent fallback to the offline provider and no vendor default endpoint: a
    missing key or endpoint must never look like a working decision path, and a
    key is never sent to a host the operator did not choose.

    The cross-field checks live here, not in a pydantic model validator, so a
    configuration error is a message-only ``ValueError``.  A model-level pydantic
    error would embed the whole merged settings input — including the API key and
    the CalDAV/IMAP passwords — in ``exc.errors()``.
    """
    name = settings.decision_provider.strip().lower()
    api_key = (
        settings.decision_systemone_api_key.get_secret_value().strip()
        if settings.decision_systemone_api_key is not None
        else ""
    )

    if name in LIVE_DECISION_PROVIDERS:
        if not api_key:
            raise ValueError(
                "decision_provider selects the TypeSafe/System One service but "
                "READY_ROOM_DECISION_SYSTEMONE_API_KEY is not set"
            )
        endpoint = (settings.decision_systemone_endpoint or "").strip()
        if not endpoint:
            raise ValueError(
                "decision_provider selects the TypeSafe/System One service but "
                "READY_ROOM_DECISION_SYSTEMONE_ENDPOINT is not set; an explicit "
                "https endpoint is required"
            )
        if not endpoint.lower().startswith("https://"):
            raise ValueError("decision_systemone_endpoint must be an https URL")
        return SystemOneDecisionProvider(
            endpoint=endpoint,
            api_key=api_key,
            model=(settings.decision_systemone_model or DEFAULT_MODEL).strip(),
        )

    if api_key:
        raise ValueError(
            "a System One API key is configured but decision_provider is not "
            "typesafe/systemone; set READY_ROOM_DECISION_PROVIDER=typesafe or unset the key"
        )
    if name in _DISABLED:
        return None
    if name == "fake":
        return FakeDecisionProvider()
    raise ValueError(f"unknown decision provider: {name!r}")


__all__ = ["build_decision_provider"]
