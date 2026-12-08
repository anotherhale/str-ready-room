"""Classified context assembly for outbound decisions.

A decision provider is a third party.  The conversational path already assembles
a broad, authorised envelope, but that authorisation does not automatically
extend to a different capability.  This module is the one place that decides
*which* fields may cross the boundary for a structured decision.

The load-bearing rule is that a hash is not a declassification.  A SHA-256 of a
secret is still a fingerprint of it, so a field above the envelope's ceiling is
omitted from the canonical form entirely: it cannot influence the digest and it
cannot appear in the approved state.  Its *name* is recorded as withheld, so an
audit reader can tell "we asked with less than we held" from "there was nothing
else".  No withheld value is retained here.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from enum import StrEnum

from ..shared.errors import ValidationError

CONTEXT_SCHEMA_VERSION = "1.0"

#: A field name is a stable, aggregate-able identifier, not free text.
_FIELD_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{0,63}$")

#: A field's value is a reference (an id, a kind, a short label), never a
#: document.  The cap is what stops "just hash the whole record" from fitting.
MAX_FIELD_VALUE_LENGTH = 200
MAX_FIELDS = 32

#: Derived bound on the rendered approved state.  It stays above the largest
#: legal envelope so raising a field bound cannot silently produce an unbounded
#: outbound payload.
MAX_APPROVED_STATE_LENGTH = 16 * 1024

_CONTEXT_HASH_RE = re.compile(r"^[0-9a-f]{64}$")
_STATE_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")

_MINT = object()


class DataClassification(StrEnum):
    """How far a piece of context may travel.

    Ordered from least to most sensitive; the ordering is what the envelope
    compares a field against the ceiling.
    """

    PUBLIC = "public"
    INTERNAL = "internal"
    CONFIDENTIAL = "confidential"
    RESTRICTED = "restricted"

    @property
    def rank(self) -> int:
        return _RANK[self]


_RANK: dict[DataClassification, int] = {
    DataClassification.PUBLIC: 0,
    DataClassification.INTERNAL: 1,
    DataClassification.CONFIDENTIAL: 2,
    DataClassification.RESTRICTED: 3,
}

#: Default ceiling: internal context may inform a decision, the subject's
#: confidential material may not.  RESTRICTED can never be a ceiling.
DEFAULT_CEILING = DataClassification.INTERNAL


class WithholdingReason(StrEnum):
    """Why a context field was held back from an outbound decision.

    ``ABOVE_CEILING`` is the control working as designed.  ``OVER_CAP`` means the
    value could not be represented at all, which is the thinner-than-expected
    signal worth watching.
    """

    ABOVE_CEILING = "above_ceiling"
    OVER_CAP = "over_cap"


def _validate_field_name(name: object) -> str:
    if not isinstance(name, str) or not _FIELD_NAME_RE.match(name):
        raise ValidationError(
            "a context field name must be a lowercase identifier of at most 64 characters"
        )
    return name


@dataclass(frozen=True, slots=True)
class WithheldField:
    """A field name withheld from the digest, with the reason it was withheld.

    Names only: keeping the value would leave raw subject text in memory one
    refactor away from the canonical form, which is what withholding prevents.
    """

    name: str
    reason: WithholdingReason

    def __post_init__(self) -> None:
        _validate_field_name(self.name)
        if not isinstance(self.reason, WithholdingReason):
            raise ValidationError("a withheld field requires a WithholdingReason")


@dataclass(frozen=True, slots=True)
class ContextField:
    """One named, classified piece of context."""

    name: str
    classification: DataClassification
    value: str

    def __post_init__(self) -> None:
        _validate_field_name(self.name)
        if not isinstance(self.classification, DataClassification):
            raise ValidationError("a context field requires a DataClassification")
        if not isinstance(self.value, str):
            raise ValidationError("a context field value must be a string")
        if len(self.value) > MAX_FIELD_VALUE_LENGTH:
            raise ValidationError(
                f"a context field value may be at most {MAX_FIELD_VALUE_LENGTH} characters"
            )


class ContextHash(str):
    """A context digest that only an envelope may mint."""

    __slots__ = ()

    def __new__(cls, digest: str, *, _token: object | None = None) -> ContextHash:
        if _token is not _MINT:
            raise ValidationError(
                "a ContextHash may only be minted by a ContextEnvelope; "
                "construct the envelope and read its context_hash"
            )
        if not isinstance(digest, str) or not _CONTEXT_HASH_RE.fullmatch(digest):
            raise ValidationError("a context hash must be a lowercase 64-character hex digest")
        return super().__new__(cls, digest)

    @classmethod
    def _mint(cls, digest: str) -> ContextHash:
        return cls(digest, _token=_MINT)

    @property
    def digest(self) -> str:
        return str.__str__(self)


class ApprovedState(str):
    """The rendered, outbound form of an envelope's included fields.

    It is derived from the included fields only, bounded, and one line per
    field, so the digest and the state cannot disagree about what travelled.
    """

    __slots__ = ()

    def __new__(cls, text: str, *, _token: object | None = None) -> ApprovedState:
        if _token is not _MINT:
            raise ValidationError(
                "an ApprovedState may only be minted by a ContextEnvelope; "
                "construct the envelope and read its approved_state"
            )
        if not isinstance(text, str):
            raise ValidationError("an approved state must be a string")
        if len(text) > MAX_APPROVED_STATE_LENGTH:
            raise ValidationError(
                f"an approved state may be at most {MAX_APPROVED_STATE_LENGTH} characters"
            )
        return super().__new__(cls, text)

    @classmethod
    def _mint(cls, text: str) -> ApprovedState:
        return cls(text, _token=_MINT)

    @property
    def text(self) -> str:
        return str.__str__(self)


def _by_name(field: ContextField) -> str:
    return field.name


def _outbound_value(field: ContextField) -> str:
    """The value as the provider receives it: control characters are spaces."""
    return _STATE_CONTROL_CHARS.sub(" ", field.value)


def _canonical(fields: tuple[ContextField, ...]) -> str:
    """Canonical JSON of the *included* fields only.

    Sorted by name and compact so the digest is reproducible across processes.
    Only name and the normalized outbound value enter it: the classification is
    not part of the content's identity, and the digest must describe what
    actually travelled.
    """
    payload = [
        {"name": field.name, "value": _outbound_value(field)}
        for field in sorted(fields, key=_by_name)
    ]
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


@dataclass(frozen=True, slots=True)
class ContextEnvelope:
    """The classified inputs to one outbound decision, and their shared digest."""

    fields: tuple[ContextField, ...]
    ceiling: DataClassification = DEFAULT_CEILING
    #: Names withheld because their value exceeded MAX_FIELD_VALUE_LENGTH.
    withheld_field_names: tuple[str, ...] = ()
    schema_version: str = CONTEXT_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.ceiling, DataClassification):
            raise ValidationError("the ceiling must be a DataClassification")
        if self.ceiling is DataClassification.RESTRICTED:
            raise ValidationError("restricted context may never leave the process")
        if not isinstance(self.schema_version, str) or not self.schema_version.strip():
            raise ValidationError("a context schema version must be a non-empty string")
        if len(self.fields) > MAX_FIELDS:
            raise ValidationError(f"an envelope may hold at most {MAX_FIELDS} fields")
        present = {field.name for field in self.fields}
        for name in self.withheld_field_names:
            _validate_field_name(name)
            if name in present:
                raise ValidationError(f"a field cannot be both included and withheld: {name!r}")
        if len(set(self.withheld_field_names)) != len(self.withheld_field_names):
            raise ValidationError("withheld field names must not repeat")
        if len(self._render_state()) > MAX_APPROVED_STATE_LENGTH:
            raise ValidationError(
                f"the approved state of this envelope exceeds {MAX_APPROVED_STATE_LENGTH} characters"
            )

    @classmethod
    def from_fields(
        cls,
        fields: tuple[ContextField, ...] | list[ContextField],
        *,
        ceiling: DataClassification = DEFAULT_CEILING,
        schema_version: str = CONTEXT_SCHEMA_VERSION,
    ) -> ContextEnvelope:
        """Build an envelope, refusing duplicate field names."""
        materialised = tuple(fields)
        seen: set[str] = set()
        for field in materialised:
            if not isinstance(field, ContextField):
                raise ValidationError("an envelope holds only ContextField values")
            if field.name in seen:
                raise ValidationError(f"duplicate context field name: {field.name!r}")
            seen.add(field.name)
        return cls(fields=materialised, ceiling=ceiling, schema_version=schema_version)

    @classmethod
    def from_candidates(
        cls,
        candidates: (
            tuple[tuple[str, DataClassification, str], ...]
            | list[tuple[str, DataClassification, str]]
        ),
        *,
        ceiling: DataClassification = DEFAULT_CEILING,
        schema_version: str = CONTEXT_SCHEMA_VERSION,
    ) -> ContextEnvelope:
        """Build an envelope from record-derived values that may exceed the cap.

        An over-cap value is withheld rather than raising: "the title is long"
        must not deny a read the caller is entitled to.  Its name is recorded so
        the audit trail still says the input existed.
        """
        included: list[ContextField] = []
        withheld: set[str] = set()
        for name, classification, value in candidates:
            _validate_field_name(name)
            if not isinstance(classification, DataClassification):
                raise ValidationError("a context field requires a DataClassification")
            if not isinstance(value, str):
                raise ValidationError("a context field value must be a string")
            if len(value) > MAX_FIELD_VALUE_LENGTH:
                withheld.add(name)
                continue
            included.append(ContextField(name=name, classification=classification, value=value))
        envelope = cls.from_fields(included, ceiling=ceiling, schema_version=schema_version)
        return replace(envelope, withheld_field_names=tuple(sorted(withheld)))

    def _is_included(self, field: ContextField) -> bool:
        return field.classification.rank <= self.ceiling.rank

    @property
    def included_fields(self) -> tuple[ContextField, ...]:
        return tuple(field for field in self.fields if self._is_included(field))

    @property
    def excluded_field_names(self) -> tuple[str, ...]:
        """Names withheld from the digest, for honest audit without values."""
        by_classification = {field.name for field in self.fields if not self._is_included(field)}
        return tuple(sorted(by_classification | set(self.withheld_field_names)))

    @property
    def withheld_fields(self) -> tuple[WithheldField, ...]:
        over_cap = set(self.withheld_field_names)
        withheld = [
            WithheldField(name=field.name, reason=WithholdingReason.ABOVE_CEILING)
            for field in self.fields
            if not self._is_included(field) and field.name not in over_cap
        ]
        withheld.extend(
            WithheldField(name=name, reason=WithholdingReason.OVER_CAP)
            for name in self.withheld_field_names
        )
        return tuple(sorted(withheld, key=lambda field: field.name))

    @property
    def over_cap_field_names(self) -> tuple[str, ...]:
        return tuple(sorted(self.withheld_field_names))

    @property
    def context_hash(self) -> ContextHash:
        """SHA-256 over the included fields only, minted by this envelope."""
        digest = hashlib.sha256(_canonical(self.included_fields).encode("utf-8")).hexdigest()
        return ContextHash._mint(digest)

    def _render_state(self) -> str:
        return "\n".join(
            f"{field.name}: {_outbound_value(field)}"
            for field in sorted(self.included_fields, key=_by_name)
        )

    @property
    def approved_state(self) -> ApprovedState:
        return ApprovedState._mint(self._render_state())


__all__ = [
    "CONTEXT_SCHEMA_VERSION",
    "DEFAULT_CEILING",
    "MAX_APPROVED_STATE_LENGTH",
    "MAX_FIELDS",
    "MAX_FIELD_VALUE_LENGTH",
    "ApprovedState",
    "ContextEnvelope",
    "ContextField",
    "ContextHash",
    "DataClassification",
    "WithheldField",
    "WithholdingReason",
]
