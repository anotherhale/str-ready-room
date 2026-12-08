"""The structured decision provider port.

A decision provider is a *judgment* service: it is asked a bounded, typed
question and returns a bounded, advisory answer.  It is deliberately not a chat
port.  A chat port hands a model an open instruction and returns free-form text
the caller must interpret; this port hands over a typed question with enumerated
candidates and returns a typed answer the application validates before use.

The port is one method wide so an adapter cannot grow an escape hatch.  It must
not raise for a business condition: a provider that cannot answer returns an
abstention.  The application service still guards against a raised exception,
because a third-party client can always fail in a way its adapter did not
anticipate.

The request carries ``timeout_seconds``.  An adapter must bound its own
connection and read time to that deadline; the service additionally enforces the
deadline by invoking ``decide`` in a daemon worker and discarding an answer that
arrives late, so a provider that ignores the deadline cannot turn a slow
response into a stale decision.  Adapters may therefore be called from a worker
thread and must be thread-safe; they must not depend on caller thread-local
state.
"""
from __future__ import annotations

from typing import Protocol, runtime_checkable

from ...domain.decisioning.decision import Decision, DecisionRequest


@runtime_checkable
class DecisionProvider(Protocol):
    """Returns structured judgments.  Never grants authority."""

    @property
    def name(self) -> str:
        """Stable provider identifier recorded in telemetry, e.g. ``fake``."""
        ...

    @property
    def version(self) -> str:
        """Provider version recorded in telemetry."""
        ...

    def decide(self, request: DecisionRequest) -> Decision: ...


__all__ = ["DecisionProvider"]
