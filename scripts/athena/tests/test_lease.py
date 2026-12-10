"""Tests for the ATHENA coordinator single-writer lease (issue #182).

Each test maps to one of the owner's required safeguards: simultaneous
acquisition, renewal, expiry, stale-holder fencing, release, crash recovery, and
cross-context contention. The shared atomic store is simulated by two
``CoordinatorLease`` instances over one ``InMemoryRefStore``; the real adapter
(``GitHubRefStore``) has the same create-only contract and is covered by the
wingman coordination suite.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from athena.lease import (
    CoordinatorLease,
    LeaseLost,
    LeaseOutcome,
    LeaseSuperseded,
    NotLeaseOwner,
    _utcnow,
)
from wingman.coordination import InMemoryRefStore, RefExists


class Clock:
    """A controllable UTC clock for expiry tests."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 10, 4, 30, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now = self.now + timedelta(**kwargs)


def make(store: InMemoryRefStore, run_id: str, clock: Clock, *, owner: str = "anotherhale") -> CoordinatorLease:
    return CoordinatorLease(store, run_id, owner, lease=timedelta(minutes=25), clock=clock)


def test_first_acquire_succeeds_at_epoch_one() -> None:
    clock = Clock()
    lease = make(InMemoryRefStore(), "run-a", clock)
    result = lease.acquire(activity="starting")
    assert result.outcome is LeaseOutcome.ACQUIRED
    assert result.state.epoch == 1
    assert result.state.holder is not None
    assert result.state.holder.run_id == "run-a"


def test_simultaneous_acquisition_is_exclusive() -> None:
    # Two independent contexts (separate lease objects) hit one shared store.
    store = InMemoryRefStore()
    clock = Clock()
    first = make(store, "run-a", clock)
    second = make(store, "run-b", clock)

    result_a = first.acquire()
    result_b = second.acquire()

    assert result_a.outcome is LeaseOutcome.ACQUIRED
    assert result_b.outcome is LeaseOutcome.HELD_BY_OTHER
    assert result_b.state.holder is not None
    assert result_b.state.holder.run_id == "run-a"
    # Exactly one holder across the shared store.
    holders = {state.holder.run_id for state in (first.state(), second.state()) if state.holder}
    assert holders == {"run-a"}


def test_losing_a_creation_race_reports_holder_not_acquired() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    winner = make(store, "run-a", clock)
    loser = make(store, "run-b", clock)

    # Winner claims epoch 1, then the loser tries the same epoch and loses the create.
    assert winner.acquire().outcome is LeaseOutcome.ACQUIRED
    lost = loser.acquire()
    assert lost.outcome is LeaseOutcome.HELD_BY_OTHER
    assert lost.state.epoch == 1


def test_acquire_twice_by_same_run_is_already_held() -> None:
    clock = Clock()
    lease = make(InMemoryRefStore(), "run-a", clock)
    lease.acquire()
    again = lease.acquire()
    assert again.outcome is LeaseOutcome.ALREADY_HELD


def test_renewal_extends_the_expiry_and_records_activity() -> None:
    clock = Clock()
    lease = make(InMemoryRefStore(), "run-a", clock)
    lease.acquire()
    clock.advance(minutes=20)
    renewal = lease.renew(activity="still working")
    assert renewal.activity == "still working"
    state = lease.state()
    assert state.holder is not None
    assert state.expires_at == renewal.expires_at
    # The lease is live again for another full TTL from the renewal instant.
    assert state.held(clock())
    assert state.expires_at == (clock.now + timedelta(minutes=25)).isoformat()


def test_expiry_is_reported_and_never_automatically_free() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    holder = make(store, "run-a", clock)
    holder.acquire()
    clock.advance(minutes=26)
    assert holder.state().expired(clock())

    contender = make(store, "run-b", clock)
    result = contender.acquire()
    assert result.outcome is LeaseOutcome.HELD_EXPIRED
    # Still not acquired: recovery must be explicit after inspection.
    assert contender.state().holder is not None
    assert contender.state().holder.run_id == "run-a"


def test_superseded_holder_cannot_renew_or_release() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    old = make(store, "run-a", clock)
    old.acquire()
    clock.advance(minutes=26)

    new = make(store, "run-b", clock)
    assert new.recover(inspect="checked branch, commits, PR").outcome is LeaseOutcome.ACQUIRED

    with pytest.raises(LeaseSuperseded):
        old.renew()
    with pytest.raises(NotLeaseOwner):
        old.release()


def test_non_owner_cannot_release() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    holder = make(store, "run-a", clock)
    holder.acquire()
    intruder = make(store, "run-b", clock)
    with pytest.raises(NotLeaseOwner):
        intruder.release()


def test_release_frees_the_lease_and_next_acquire_takes_next_epoch() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    first = make(store, "run-a", clock)
    first.acquire()
    first.release()
    assert first.state().available()

    second = make(store, "run-b", clock)
    result = second.acquire()
    assert result.outcome is LeaseOutcome.ACQUIRED
    assert result.state.epoch == 2


def test_release_is_idempotent() -> None:
    clock = Clock()
    lease = make(InMemoryRefStore(), "run-a", clock)
    lease.acquire()
    lease.release()
    # A second release is a no-op, not an error.
    state = lease.release()
    assert state.available()


def test_renew_after_release_is_lost() -> None:
    clock = Clock()
    lease = make(InMemoryRefStore(), "run-a", clock)
    lease.acquire()
    lease.release()
    with pytest.raises(LeaseLost):
        lease.renew()


def test_live_lease_is_never_preempted_by_recovery() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    holder = make(store, "run-a", clock)
    holder.acquire()
    contender = make(store, "run-b", clock)
    result = contender.recover(inspect="too early")
    assert result.outcome is LeaseOutcome.NOT_EXPIRED
    assert contender.state().holder is not None
    assert contender.state().holder.run_id == "run-a"


def test_only_one_concurrent_recovery_wins() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    old = make(store, "run-a", clock)
    old.acquire()
    clock.advance(minutes=26)

    contender_one = make(store, "run-b", clock)
    contender_two = make(store, "run-c", clock)
    first = contender_one.recover(inspect="inspected")
    second = contender_two.recover(inspect="inspected")

    # Exactly one contender takes over; the other is told the lease is live.
    assert first.outcome is LeaseOutcome.ACQUIRED
    assert second.outcome is not LeaseOutcome.ACQUIRED
    final = contender_one.state()
    assert final.holder is not None
    assert final.holder.run_id == "run-b"
    assert final.epoch == 2


class _LosingStore(InMemoryRefStore):
    """Simulates losing the epoch create race: another contender wins first."""

    def __init__(self) -> None:
        super().__init__()
        self.armed = False

    def create(self, ref, payload) -> None:  # type: ignore[override]
        if self.armed and ref.endswith("/claims/e2"):
            self.armed = False
            rival = dict(payload, run_id="run-rival", owner="anotherhale")
            super().create(ref, rival)
            raise RefExists(ref)
        super().create(ref, payload)


def test_recovery_lost_when_another_contender_creates_the_epoch_first() -> None:
    store = _LosingStore()
    clock = Clock()
    old = make(store, "run-a", clock)
    old.acquire()
    clock.advance(minutes=26)

    contender = make(store, "run-c", clock)
    store.armed = True  # the rival creates e2 between our state read and our create
    result = contender.recover(inspect="inspected")

    assert result.outcome is LeaseOutcome.RECOVERY_LOST
    holder = contender.state().holder
    assert holder is not None
    assert holder.run_id == "run-rival"


def test_recovery_records_provenance_and_increments_fencing_token() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    old = make(store, "run-a", clock)
    old.acquire()
    clock.advance(minutes=26)
    new = make(store, "run-b", clock)
    new.recover(inspect="checked branch, commits, PR")
    holder = new.state().holder
    assert holder is not None
    assert holder.recovered_from == "run-a"
    assert holder.inspection == "checked branch, commits, PR"
    assert holder.epoch == 2  # the fencing token advanced monotonically
    assert holder.attempt_number == 2


def test_crash_before_release_leaves_lease_recoverable() -> None:
    # A crashed holder never released; after expiry another run can recover it.
    store = InMemoryRefStore()
    clock = Clock()
    crashed = make(store, "run-a", clock)
    crashed.acquire()
    clock.advance(minutes=26)
    survivor = make(store, "run-b", clock)
    assert survivor.acquire().outcome is LeaseOutcome.HELD_EXPIRED
    assert survivor.recover(inspect="crashed holder").outcome is LeaseOutcome.ACQUIRED


def test_shared_store_blocks_a_second_context_without_coordination() -> None:
    # Even with no in-process coordination, the create-only store serialises writers.
    store = InMemoryRefStore()
    clock = Clock()
    contexts = [make(store, f"run-{index}", clock) for index in range(5)]
    results = [context.acquire() for context in contexts]
    acquired = [result for result in results if result.outcome is LeaseOutcome.ACQUIRED]
    assert len(acquired) == 1
    assert acquired[0].state.holder is not None


def test_default_clock_is_utc_now() -> None:
    store = InMemoryRefStore()
    lease = CoordinatorLease(store, "run-a", "anotherhale")
    result = lease.acquire()
    assert result.outcome is LeaseOutcome.ACQUIRED
    assert result.state.holder is not None
    # The default clock must produce a timezone-aware UTC instant.
    expires = datetime.fromisoformat(result.state.holder.expires_at)
    assert expires.tzinfo is not None
    assert expires > _utcnow() - timedelta(seconds=1)
