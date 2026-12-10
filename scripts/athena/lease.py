"""ATHENA coordinator single-writer lease on immutable git refs.

The ATHENA scheduled coordinator runs every 30 minutes. When a run overruns its
slot the next dispatch starts while the previous run is still writing shared
state (checkpoint, branches, review dispatches), producing duplicate gate work
and conflicting checkpoint writes (issue #182). The owner's decision is a durable
single-writer lease that is shared across every agent-server context that can run
this coordinator.

Why immutable refs: GitHub's only atomic write is *creating* a ref
(``POST /git/refs`` succeeds once; a second creator gets ``422``). Updating a ref
is last-writer-wins and conditional requests are refused for unsafe methods. So
no lease fact is ever mutated: every fact is a create-only ref, and current state
is *derived* from the set of refs. This reuses the proven ``RefStore`` primitives
from ``wingman.coordination``.

    refs/athena/coordinator/claims/e<K>                 epoch K claim (create-only => CAS)
    refs/athena/coordinator/renewals/e<K>/<RUN>-<n>     renewal inside epoch K
    refs/athena/coordinator/releases/e<K>               release of epoch K (idempotent)
    refs/athena/coordinator/recoveries/e<K>/<RUN>-<n>   advisory recovery intent (never a lock)

Consequences pinned by tests:

* Two contenders for the same ``e<K>`` name race on one create; exactly one wins.
* The epoch is the fencing token. A superseded holder's ``renew``/``release`` is
  refused because it no longer owns the current epoch, so a stale holder can
  never overwrite a newer holder's state.
* An expired lease is *not* automatically free; ``acquire`` reports
  ``HELD_EXPIRED`` and recovery must be an explicit ``recover`` after inspection.
* Recovery is compare-and-swap: two contenders create the *same* ``e<K+1>`` and
  only one succeeds.
* Partial failures fail closed: a missing renewal only shortens the visible
  expiry; it never makes a held lease look free.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass, field, fields, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from wingman.coordination import (
    InMemoryRefStore,
    RefExists,
    RefStore,
    StoreError,
    build_store,
)

CLAIM_PREFIX = "refs/athena/coordinator/claims/"
RENEWAL_PREFIX = "refs/athena/coordinator/renewals/"
RELEASE_PREFIX = "refs/athena/coordinator/releases/"
RECOVERY_PREFIX = "refs/athena/coordinator/recoveries/"

DEFAULT_LEASE = timedelta(minutes=25)
MAX_APPEND_ATTEMPTS = 3


class LeaseOutcome(StrEnum):
    ACQUIRED = "ACQUIRED"
    ALREADY_HELD = "ALREADY_HELD"
    HELD_BY_OTHER = "HELD_BY_OTHER"
    HELD_EXPIRED = "HELD_EXPIRED"
    RECOVERY_IN_PROGRESS = "RECOVERY_IN_PROGRESS"
    NOT_EXPIRED = "NOT_EXPIRED"
    RECOVERY_LOST = "RECOVERY_LOST"
    RELEASED = "RELEASED"


class LeaseError(RuntimeError):
    """Base class for lease failures."""


class LeaseLost(LeaseError):
    """This run holds no lease; it must stop writing shared state."""


class LeaseSuperseded(LeaseError):
    """A newer epoch was claimed; this run's epoch is fenced off."""


class NotLeaseOwner(LeaseError):
    """Another run owns the current lease; this run may not act on it."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _payload(record: Any) -> dict[str, Any]:
    return {name: getattr(record, name) for name in (f.name for f in fields(record))}


def _filtered(cls: type, payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {f.name for f in fields(cls)}
    return {key: value for key, value in payload.items() if key in allowed}


def _epoch_from(ref: str, prefix: str) -> int | None:
    suffix = ref[len(prefix):]
    head = suffix.split("/", 1)[0]
    if head.startswith("e") and head[1:].isdigit():
        return int(head[1:])
    return None


@dataclass(frozen=True)
class LeaseRecord:
    """The claim of one epoch. ``epoch`` is the monotonically increasing fencing token."""

    run_id: str
    owner: str
    epoch: int
    acquired_at: str
    expires_at: str
    current_activity: str = ""
    branch: str = ""
    worktree: str = ""
    attempt_number: int = 1
    recovered_from: str = ""
    inspection: str = ""

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> LeaseRecord:
        return cls(**_filtered(cls, payload))

    def to_payload(self) -> dict[str, Any]:
        return _payload(self)

    def expired(self, now: datetime) -> bool:
        return _parse(self.expires_at) <= now


@dataclass(frozen=True)
class Renewal:
    run_id: str
    epoch: int
    renewed_at: str
    expires_at: str
    activity: str = ""
    seq: int = 1

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> Renewal:
        return cls(**_filtered(cls, payload))

    def to_payload(self) -> dict[str, Any]:
        return _payload(self)


@dataclass
class LeaseState:
    epoch: int
    holder: LeaseRecord | None
    last_claim: LeaseRecord | None
    released_at: str | None
    expires_at: str | None
    renewals: list[Renewal] = field(default_factory=list)
    recovery_intents: list[dict[str, Any]] = field(default_factory=list)

    def expired(self, now: datetime) -> bool:
        return self.holder is not None and self.holder.expired(now)

    def held(self, now: datetime) -> bool:
        return self.holder is not None and not self.holder.expired(now)

    def available(self) -> bool:
        return self.holder is None

    def describe(self, now: datetime) -> str:
        if self.holder is None:
            return "no active lease"
        if self.holder.expired(now):
            return (
                f"lease held by {self.holder.run_id} at epoch {self.epoch} "
                f"expired at {self.expires_at}; recover only after inspection"
            )
        return f"lease held by {self.holder.run_id} at epoch {self.epoch} until {self.expires_at}"


@dataclass
class LeaseResult:
    outcome: LeaseOutcome
    state: LeaseState
    detail: str

    @property
    def acquired(self) -> bool:
        return self.outcome in (LeaseOutcome.ACQUIRED, LeaseOutcome.ALREADY_HELD)

    def to_dict(self) -> dict[str, Any]:
        return {
            "outcome": str(self.outcome),
            "detail": self.detail,
            "epoch": self.state.epoch,
            "holder": self.state.holder.run_id if self.state.holder else None,
            "expires_at": self.state.expires_at,
        }


class CoordinatorLease:
    """Durable single-writer lease for the ATHENA coordinator.

    The lease is a singleton (not per-ticket). Construct one per run, then call
    ``acquire`` before any shared-state mutation or specialist dispatch. If the
    acquisition does not succeed the run must become read-only and exit without
    branch writes, checkpoint edits, review dispatches, or merges.
    """

    def __init__(
        self,
        store: RefStore,
        run_id: str,
        owner: str,
        *,
        lease: timedelta = DEFAULT_LEASE,
        clock: Any = _utcnow,
    ) -> None:
        self._store = store
        self.run_id = run_id
        self.owner = owner
        self._lease = lease
        self._clock = clock

    def state(self) -> LeaseState:
        return self._state()

    def _state(self) -> LeaseState:
        claims: dict[int, LeaseRecord] = {}
        for ref, payload in self._store.list(CLAIM_PREFIX).items():
            epoch = _epoch_from(ref, CLAIM_PREFIX)
            if epoch is not None:
                claims[epoch] = LeaseRecord.from_payload(payload)
        releases: dict[int, dict[str, Any]] = {}
        for ref, payload in self._store.list(RELEASE_PREFIX).items():
            epoch = _epoch_from(ref, RELEASE_PREFIX)
            if epoch is not None:
                releases[epoch] = payload

        epoch = max([*claims, *releases], default=0)
        last_claim = claims.get(epoch)
        released_at = releases.get(epoch, {}).get("released_at")

        renewals = [
            Renewal.from_payload(payload)
            for ref, payload in self._store.list(RENEWAL_PREFIX).items()
            if _epoch_from(ref, RENEWAL_PREFIX) == epoch
        ]
        effective = last_claim
        if last_claim is not None and renewals:
            newest = max(renewals, key=lambda renewal: (_parse(renewal.renewed_at), renewal.seq))
            effective = replace(
                last_claim,
                expires_at=newest.expires_at,
                current_activity=newest.activity or last_claim.current_activity,
            )
        expires_at = None
        if effective is not None and not released_at:
            moments = [_parse(effective.expires_at)] + [_parse(r.expires_at) for r in renewals]
            expires_at = _iso(max(moments))
        intents = [
            payload
            for payload in self._store.list(RECOVERY_PREFIX).values()
            if payload.get("target_epoch") == epoch + 1
        ]
        return LeaseState(
            epoch=epoch,
            holder=None if released_at else effective,
            last_claim=effective,
            released_at=released_at,
            expires_at=expires_at,
            renewals=renewals,
            recovery_intents=intents,
        )

    def acquire(self, *, activity: str = "", branch: str = "", worktree: str = "") -> LeaseResult:
        now = self._clock()
        state = self._state()
        if state.holder is not None:
            if state.holder.run_id == self.run_id:
                return LeaseResult(LeaseOutcome.ALREADY_HELD, state, "already held by this run")
            if state.expired(now):
                return LeaseResult(
                    LeaseOutcome.HELD_EXPIRED,
                    state,
                    f"{state.describe(now)}; run `recover` only after inspecting branch, commits and PR",
                )
            if state.recovery_intents:
                return LeaseResult(
                    LeaseOutcome.RECOVERY_IN_PROGRESS,
                    state,
                    f"{state.describe(now)}; a recovery intent already targets epoch {state.epoch + 1}",
                )
            return LeaseResult(LeaseOutcome.HELD_BY_OTHER, state, state.describe(now))

        epoch = state.epoch + 1
        record = LeaseRecord(
            run_id=self.run_id,
            owner=self.owner,
            epoch=epoch,
            acquired_at=_iso(now),
            expires_at=_iso(now + self._lease),
            current_activity=activity or "acquired the coordinator lease",
            branch=branch,
            worktree=worktree,
            attempt_number=len(state.recovery_intents) + 1,
        )
        try:
            self._store.create(f"{CLAIM_PREFIX}e{epoch}", record.to_payload())
        except RefExists:
            return self._conflict(now)
        return self._confirm(epoch)

    def _conflict(self, now: datetime) -> LeaseResult:
        state = self._state()
        if state.holder is None:
            return LeaseResult(
                LeaseOutcome.HELD_BY_OTHER, state, "lease state changed during acquisition; re-read before acting"
            )
        if state.holder.run_id == self.run_id:
            return LeaseResult(LeaseOutcome.ALREADY_HELD, state, "already held by this run")
        if state.expired(now):
            return LeaseResult(
                LeaseOutcome.HELD_EXPIRED, state, f"{state.describe(now)}; run `recover` only after inspection"
            )
        return LeaseResult(LeaseOutcome.HELD_BY_OTHER, state, state.describe(now))

    def _confirm(self, epoch: int) -> LeaseResult:
        payload = self._store.read(f"{CLAIM_PREFIX}e{epoch}")
        held = LeaseRecord.from_payload(payload) if payload else None
        if held is None or held.run_id != self.run_id or held.epoch != epoch:
            raise StoreError(f"lease epoch {epoch} was not confirmed for {self.run_id}")
        return LeaseResult(LeaseOutcome.ACQUIRED, self._state(), f"lease acquired and verified at epoch {epoch}")

    def renew(self, *, activity: str | None = None) -> Renewal:
        state = self._state()
        if state.holder is None:
            raise LeaseLost("no active lease; stop modifying shared state and checkpoint")
        if state.holder.run_id != self.run_id:
            raise LeaseSuperseded(
                f"lease is held by {state.holder.run_id} at epoch {state.epoch}; this run's epoch was "
                "superseded - stop modifying shared state"
            )
        now = self._clock()
        prefix = f"{RENEWAL_PREFIX}e{state.epoch}/"
        existing = self._store.list_names(prefix)
        for attempt in range(MAX_APPEND_ATTEMPTS):
            seq = len(existing) + 1 + attempt
            candidate = Renewal(
                run_id=self.run_id,
                epoch=state.epoch,
                renewed_at=_iso(now),
                expires_at=_iso(now + self._lease),
                activity=activity or state.holder.current_activity,
                seq=seq,
            )
            try:
                self._store.create(f"{prefix}{self.run_id}-{seq}", candidate.to_payload())
                return candidate
            except RefExists:
                existing = self._store.list_names(prefix)
        raise StoreError(f"could not append a renewal at epoch {state.epoch} after {MAX_APPEND_ATTEMPTS} attempts")

    def release(self, *, activity: str = "") -> LeaseState:
        """Create one release event for the current epoch (idempotent).

        Call only after this run has stopped writing shared state. A crash before
        the create leaves the lease held (recoverable); a crash after leaves it
        available with the work already stopped.
        """
        now = self._clock()
        state = self._state()
        if state.holder is None:
            if state.released_at is not None:
                return state  # idempotent
            raise LeaseLost("no active lease; nothing to release")
        if state.holder.run_id != self.run_id:
            raise NotLeaseOwner(
                f"lease is held by {state.holder.run_id}; {self.run_id} may not release it"
            )
        try:
            self._store.create(
                f"{RELEASE_PREFIX}e{state.epoch}",
                {
                    "run_id": self.run_id,
                    "owner": self.owner,
                    "epoch": state.epoch,
                    "released_at": _iso(now),
                    "activity": activity or "released the coordinator lease",
                },
            )
        except RefExists:
            pass  # idempotent release
        return self._state()

    def recover(self, *, activity: str = "", inspect: str = "") -> LeaseResult:
        """Take over an expired lease by creating the next epoch (compare-and-swap).

        Only an *expired* lease may be recovered, and only after the caller has
        inspected the previous holder's branch, commits and PR (``inspect`` is
        recorded as provenance). Two contenders create the same ``e<K+1>`` and
        exactly one wins.
        """
        now = self._clock()
        state = self._state()
        if state.holder is None:
            if state.released_at is not None:
                return self.acquire(activity=activity)
            raise LeaseLost("no active lease to recover")
        if state.holder.run_id == self.run_id:
            return LeaseResult(LeaseOutcome.ALREADY_HELD, state, "already held by this run")
        if not state.expired(now):
            return LeaseResult(
                LeaseOutcome.NOT_EXPIRED, state, f"{state.describe(now)}; a live lease is never preempted"
            )
        previous = state.holder
        epoch = state.epoch + 1
        self._record_recovery_intent(epoch, inspect)
        record = LeaseRecord(
            run_id=self.run_id,
            owner=self.owner,
            epoch=epoch,
            acquired_at=_iso(now),
            expires_at=_iso(now + self._lease),
            current_activity=activity or f"recovered expired lease from {previous.run_id}",
            attempt_number=previous.attempt_number + 1,
            recovered_from=previous.run_id,
            inspection=inspect,
        )
        try:
            self._store.create(f"{CLAIM_PREFIX}e{epoch}", record.to_payload())
        except RefExists:
            return LeaseResult(
                LeaseOutcome.RECOVERY_LOST,
                self._state(),
                f"another contender recovered epoch {epoch} first",
            )
        return LeaseResult(LeaseOutcome.ACQUIRED, self._state(), f"recovered lease at epoch {epoch}")

    def _record_recovery_intent(self, target_epoch: int, inspect: str) -> None:
        prefix = f"{RECOVERY_PREFIX}e{target_epoch}/"
        existing = self._store.list_names(prefix)
        for attempt in range(MAX_APPEND_ATTEMPTS):
            seq = len(existing) + 1 + attempt
            try:
                self._store.create(
                    f"{prefix}{self.run_id}-{seq}",
                    {
                        "run_id": self.run_id,
                        "target_epoch": target_epoch,
                        "recorded_at": _iso(self._clock()),
                        "inspection": inspect,
                    },
                )
                return
            except RefExists:
                existing = self._store.list_names(prefix)
        raise StoreError(f"could not record a recovery intent for epoch {target_epoch}")


def _print(value: Any) -> None:
    json.dump(value, sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


def _build_store(repo: str | None, token: str | None, *, in_memory: bool) -> RefStore:
    if in_memory:
        return InMemoryRefStore()
    resolved_repo = repo or os.environ.get("READY_ROOM_REPO", "anotherhale/str-ready-room")
    resolved_token = token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not resolved_token:
        raise SystemExit("no GitHub token in GITHUB_TOKEN/GH_TOKEN (or pass --token)")
    return build_store(resolved_repo, resolved_token)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="athena.lease", description="ATHENA coordinator single-writer lease")
    parser.add_argument("--repo", default=None, help="owner/name (default: $READY_ROOM_REPO or the canonical repo)")
    parser.add_argument("--token", default=None, help="GitHub token (default: $GITHUB_TOKEN/$GH_TOKEN)")
    parser.add_argument("--run-id", default=os.environ.get("ATHENA_RUN_ID", ""), help="this run's unique id")
    parser.add_argument("--owner", default=os.environ.get("ATHENA_OWNER", "anotherhale"), help="the accountable owner")
    parser.add_argument("--ttl-minutes", type=float, default=DEFAULT_LEASE.total_seconds() / 60)
    parser.add_argument("--in-memory", action="store_true", help="use a throwaway in-memory store (local demo only)")
    sub = parser.add_subparsers(dest="command", required=True)

    acquire = sub.add_parser("acquire", help="acquire the lease if free")
    acquire.add_argument("--activity", default="")
    acquire.add_argument("--branch", default="")
    acquire.add_argument("--worktree", default="")

    renew = sub.add_parser("renew", help="renew a held lease")
    renew.add_argument("--activity", default=None)

    release = sub.add_parser("release", help="release a held lease")
    release.add_argument("--activity", default="")

    recover = sub.add_parser("recover", help="take over an expired lease after inspection")
    recover.add_argument("--activity", default="")
    recover.add_argument("--inspect", default="")

    sub.add_parser("status", help="print the current lease state")

    args = parser.parse_args(argv)
    if not args.run_id:
        parser.error("--run-id (or $ATHENA_RUN_ID) is required")

    store = _build_store(args.repo, args.token, in_memory=args.in_memory)
    lease = CoordinatorLease(store, args.run_id, args.owner, lease=timedelta(minutes=args.ttl_minutes))

    try:
        if args.command == "acquire":
            result = lease.acquire(activity=args.activity, branch=args.branch, worktree=args.worktree)
            _print(result.to_dict())
            return 0 if result.acquired else 1
        if args.command == "renew":
            _print(_payload(lease.renew(activity=args.activity)))
            return 0
        if args.command == "release":
            state = lease.release(activity=args.activity)
            _print(
                {
                    "outcome": "RELEASED",
                    "epoch": state.epoch,
                    "released_at": state.released_at,
                    "available": state.available(),
                }
            )
            return 0
        if args.command == "recover":
            result = lease.recover(activity=args.activity, inspect=args.inspect)
            _print(result.to_dict())
            return 0 if result.acquired else 1
        state = lease.state()
        _print(
            {
                "epoch": state.epoch,
                "holder": state.holder.run_id if state.holder else None,
                "expires_at": state.expires_at,
                "released_at": state.released_at,
                "renewals": len(state.renewals),
            }
        )
        return 0
    except (LeaseError, StoreError) as error:
        _print({"error": type(error).__name__, "detail": str(error)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
