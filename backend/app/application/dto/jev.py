"""Application-owned types for the ASK GOOSE read path.

The provider never sees these classes; the conversation service serialises the
context to a bounded JSON envelope before calling it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from .decision_audit import AuditWriteResult
from .decisioning import DecisionProvenance


@dataclass(frozen=True)
class ContextItem:
    kind: str
    id: str
    title: str
    data: dict[str, Any]

    @property
    def citation_id(self) -> str:
        return f"{self.kind}:{self.id}"

    def to_envelope(self) -> dict[str, Any]:
        return {"citation_id": self.citation_id, "kind": self.kind, "title": self.title, **self.data}


@dataclass(frozen=True)
class JevContext:
    question: str
    today: date
    timezone: str
    generated_at: datetime
    squadron_id: str | None
    squadron_name: str | None
    items: tuple[ContextItem, ...]
    asker_id: str = ""
    asker_display_name: str = ""
    omitted: dict[str, int] = field(default_factory=dict)
    warnings: tuple[str, ...] = ()
    budget_chars: int = 60_000

    def item(self, citation_id: str) -> ContextItem | None:
        return next((item for item in self.items if item.citation_id == citation_id), None)

    @property
    def citation_ids(self) -> frozenset[str]:
        return frozenset(item.citation_id for item in self.items)

    @property
    def char_count(self) -> int:
        return len(self.to_json())

    def to_envelope(self) -> dict[str, Any]:
        return {
            "meta": {
                "today": self.today.isoformat(),
                "timezone": self.timezone,
                "generated_at": self.generated_at.isoformat() + "Z",
                "squadron_id": self.squadron_id,
                "squadron_name": self.squadron_name,
                "asker_id": self.asker_id,
                "asker_display_name": self.asker_display_name,
                "item_count": len(self.items),
                "omitted": dict(sorted(self.omitted.items())),
                "warnings": list(self.warnings),
                "basis": (
                    "Records are authorised task, recurrence, and roster rows. "
                    "Effort hours are planning estimates, not measured time; no time "
                    "tracking or calendar availability is present unless stated."
                ),
            },
            "items": [item.to_envelope() for item in self.items],
        }

    def to_json(self) -> str:
        import json

        return json.dumps(self.to_envelope(), sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class Citation:
    citation_id: str
    kind: str
    id: str
    title: str
    detail: str
    task_id: str | None = None


@dataclass(frozen=True)
class IntentRouting:
    """Advisory intent routing for one ASK GOOSE question.

    ``source`` is ``decision`` when the application accepted a provider answer,
    ``abstained`` when the provider produced no usable opinion (and the
    deterministic fallback was used), or ``fallback`` for a defensive fallback.
    """

    intent: str
    source: str
    confidence: float | None
    abstention_reason: str | None
    #: Structured distribution over the offered intents, when the provider
    #: supplied one.  Empty for a fallback or a provider that reports none.
    distribution: tuple[tuple[str, float], ...] = ()
    provenance: DecisionProvenance | None = None
    #: Durable audit outcome.  ``None`` means there was no provider evaluation
    #: to record (decisioning disabled or unconfigured).
    audit: AuditWriteResult | None = None


@dataclass(frozen=True)
class JevAnswer:
    answer: str
    citations: tuple[Citation, ...]
    provider: str
    provider_kind: str
    grounded: bool
    warnings: tuple[str, ...]
    context_summary: dict[str, Any]
    available: bool = True
    detail: str | None = None
    routing: IntentRouting | None = None


@dataclass(frozen=True)
class JevStatus:
    available: bool
    provider: str | None
    provider_kind: str
    detail: str | None = None


@dataclass(frozen=True)
class JevProposal:
    proposal_id: str
    kind: str
    summary: str
    change: dict[str, Any]
    rationale: str
    citations: tuple[Citation, ...]
    persisted: bool = False
    requires_approval: bool = True
