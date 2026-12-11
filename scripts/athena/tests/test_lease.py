"""Tests for the ATHENA coordinator single-writer lease (issue #182).

Each test maps to one of the owner's required safeguards: simultaneous
acquisition, renewal, expiry, stale-holder fencing, release, crash recovery, and
cross-context contention. The shared atomic store is simulated by two
``CoordinatorLease`` instances over one ``InMemoryRefStore`` (a genuine second
adapter that enforces the same create-only contract); fail-closed and race
behaviour is exercised with fault-injecting subclasses of that store. The
network adapter (``GitHubRefStore``) is not exercised here — it needs live
GitHub refs — so this suite asserts the contract the adapter must satisfy, not
the adapter's HTTP behaviour.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from athena.lease import (
    CoordinatorLease,
    LeaseError,
    LeaseLost,
    LeaseOutcome,
    LeaseSuperseded,
    NotLeaseOwner,
    StoreError,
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
    current = contender.state()
    assert current.holder is not None
    assert current.holder.run_id == "run-a"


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
    current = contender.state()
    assert current.holder is not None
    assert current.holder.run_id == "run-a"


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


# --- Remediation regression tests (PR #219 review: THEMIS HIGH + MEDIUMs, APOLLO gaps) ---

CLAIMS = "refs/athena/coordinator/claims/e{}"
RENEWALS = "refs/athena/coordinator/renewals/e{}"
RECOVERIES = "refs/athena/coordinator/recoveries/e{}"


def _claim_payload(run_id: str, epoch: int, acquired_at: str, expires_at: str) -> dict:
    return {
        "run_id": run_id,
        "owner": "anotherhale",
        "epoch": epoch,
        "acquired_at": acquired_at,
        "expires_at": expires_at,
    }


class _RenewSupersededStore(InMemoryRefStore):
    """Injects a recovery (new epoch) between renew's state read and its append."""

    def __init__(self, rival_expires: str) -> None:
        super().__init__()
        self.armed = False
        self._rival_expires = rival_expires

    def create(self, ref, payload) -> None:  # type: ignore[override]
        if self.armed and "/renewals/" in ref:
            self.armed = False
            super().create(
                CLAIMS.format(2),
                _claim_payload("run-b", 2, self._rival_expires, self._rival_expires),
            )
        super().create(ref, payload)


def test_renew_fails_closed_when_superseded_mid_append() -> None:
    # THEMIS HIGH: a holder superseded between renew's state read and its append
    # must never be told it still owns the lease.
    clock = Clock()
    store = _RenewSupersededStore((clock.now + timedelta(minutes=100)).isoformat())
    lease = make(store, "run-a", clock)
    lease.acquire()
    store.armed = True  # run-b recovers to epoch 2 during our renewal
    with pytest.raises(LeaseSuperseded):
        lease.renew(activity="still working")
    holder = lease.state().holder
    assert holder is not None and holder.run_id == "run-b"


def test_renew_fails_closed_when_recovery_intent_pending() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    lease = make(store, "run-a", clock)
    lease.acquire()
    # A rival records a recovery intent targeting the next epoch.
    store.create(
        RECOVERIES.format(2) + "/run-b-1",
        {"run_id": "run-b", "target_epoch": 2, "recorded_at": clock.now.isoformat(), "inspection": "x"},
    )
    with pytest.raises(LeaseSuperseded):
        lease.renew()


def test_renew_refuses_expired_lease() -> None:
    clock = Clock()
    lease = make(InMemoryRefStore(), "run-a", clock)
    lease.acquire()
    clock.advance(minutes=26)
    with pytest.raises(LeaseLost):
        lease.renew()


def test_expired_self_held_lease_can_be_recovered_by_same_run() -> None:
    # Expiry is sticky for renew, but the same run may recover its own expired
    # lease (with an inspection) rather than deadlock.
    clock = Clock()
    lease = make(InMemoryRefStore(), "run-a", clock)
    lease.acquire()
    clock.advance(minutes=26)
    result = lease.recover(inspect="inspected own stalled run; still sole holder")
    assert result.outcome is LeaseOutcome.ACQUIRED
    holder = result.state.holder
    assert holder is not None
    assert holder.run_id == "run-a"
    assert holder.epoch == 2


def test_recover_requires_nonempty_inspection() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    old = make(store, "run-a", clock)
    old.acquire()
    clock.advance(minutes=26)
    contender = make(store, "run-b", clock)
    with pytest.raises(LeaseError):
        contender.recover(inspect="   ")
    # No claim was created; the expired holder is untouched.
    current = contender.state()
    assert current.holder is not None
    assert current.holder.run_id == "run-a"


class _RecoverRenewRaceStore(InMemoryRefStore):
    """Injects a renewal by the prior holder when a recovery intent is recorded."""

    def __init__(self, renewal_expires: str, renewed_at: str) -> None:
        super().__init__()
        self.armed = False
        self._expires = renewal_expires
        self._renewed_at = renewed_at

    def create(self, ref, payload) -> None:  # type: ignore[override]
        if self.armed and "/recoveries/" in ref:
            self.armed = False
            super().create(
                RENEWALS.format(1) + "/run-a-1",
                {
                    "run_id": "run-a",
                    "epoch": 1,
                    "renewed_at": self._renewed_at,
                    "expires_at": self._expires,
                    "activity": "prior holder renewed",
                    "seq": 1,
                },
            )
        super().create(ref, payload)


def test_recover_aborts_when_holder_renews_during_window() -> None:
    # THEMIS MEDIUM: recovery must re-validate expiry before the e<K+1> create so
    # it never preempts a holder that renewed during the window.
    clock = Clock()
    store = _RecoverRenewRaceStore(
        renewal_expires=(clock.now + timedelta(minutes=100)).isoformat(),
        renewed_at=clock.now.isoformat(),
    )
    old = make(store, "run-a", clock)
    old.acquire()
    clock.advance(minutes=26)  # run-a's lease has expired
    contender = make(store, "run-b", clock)
    store.armed = True  # run-a renews while run-b is recording its intent
    result = contender.recover(inspect="inspected")
    assert result.outcome is LeaseOutcome.NOT_EXPIRED
    holder = result.state.holder
    assert holder is not None and holder.run_id == "run-a"
    # The aborted recovery leaves no poisoned intent behind.
    assert store.list_names(RECOVERIES.format(2) + "/") == []


class _AcquireLosingStore(InMemoryRefStore):
    """Simulates losing the epoch-1 claim create race (drives acquire's _conflict)."""

    def __init__(self) -> None:
        super().__init__()
        self.armed = False

    def create(self, ref, payload) -> None:  # type: ignore[override]
        if self.armed and ref == CLAIMS.format(1):
            self.armed = False
            super().create(ref, dict(payload, run_id="run-rival"))
            raise RefExists(ref)
        super().create(ref, payload)


def test_acquire_create_loss_uses_conflict_path() -> None:
    clock = Clock()
    store = _AcquireLosingStore()
    lease = make(store, "run-a", clock)
    store.armed = True
    result = lease.acquire()
    assert result.outcome is LeaseOutcome.HELD_BY_OTHER
    holder = result.state.holder
    assert holder is not None and holder.run_id == "run-rival"


def test_recovery_in_progress_blocks_acquire() -> None:
    store = InMemoryRefStore()
    clock = Clock()
    holder = make(store, "run-a", clock)
    holder.acquire()
    store.create(
        RECOVERIES.format(2) + "/run-c-1",
        {"run_id": "run-c", "target_epoch": 2, "recorded_at": clock.now.isoformat(), "inspection": "x"},
    )
    contender = make(store, "run-b", clock)
    assert contender.acquire().outcome is LeaseOutcome.RECOVERY_IN_PROGRESS


class _ReadErrorStore(InMemoryRefStore):
    def list(self, prefix):  # type: ignore[override]
        raise StoreError("simulated read failure")


class _CreateErrorStore(InMemoryRefStore):
    def create(self, ref, payload) -> None:  # type: ignore[override]
        raise StoreError("simulated create failure")


def test_fail_closed_when_store_read_errors() -> None:
    clock = Clock()
    lease = make(_ReadErrorStore(), "run-a", clock)
    with pytest.raises(StoreError):
        lease.acquire()


def test_fail_closed_when_store_create_errors() -> None:
    clock = Clock()
    lease = make(_CreateErrorStore(), "run-a", clock)
    with pytest.raises(StoreError):
        lease.acquire()


class _MissingReadbackStore(InMemoryRefStore):
    """Creates the claim ref but cannot read its payload back (drives _confirm)."""

    def __init__(self) -> None:
        super().__init__()
        self.armed = False

    def read(self, ref):  # type: ignore[override]
        if self.armed and ref == CLAIMS.format(2):
            return None
        return super().read(ref)


def test_recover_mirrors_confirm_on_missing_readback() -> None:
    # THEMIS LOW: recover must confirm the create like acquire does.
    clock = Clock()
    store = _MissingReadbackStore()
    old = make(store, "run-a", clock)
    old.acquire()
    clock.advance(minutes=26)
    contender = make(store, "run-b", clock)
    store.armed = True
    with pytest.raises(StoreError):
        contender.recover(inspect="inspected")


def test_superseded_holder_release_after_successor_release_raises() -> None:
    # THEMIS LOW / APOLLO gap: a superseded holder's release must raise, not
    # silently no-op, once a successor has released its own (later) epoch.
    store = InMemoryRefStore()
    clock = Clock()
    old = make(store, "run-a", clock)
    old.acquire()
    clock.advance(minutes=26)
    successor = make(store, "run-b", clock)
    successor.recover(inspect="inspected")
    successor.release()
    with pytest.raises(NotLeaseOwner):
        old.release()


def test_duplicate_run_id_collapses_ownership() -> None:
    # Documents the run_id uniqueness requirement: two contexts that share a
    # run_id both believe they hold the lease, so run ids must be unique.
    store = InMemoryRefStore()
    clock = Clock()
    first = make(store, "same-id", clock)
    second = make(store, "same-id", clock)
    assert first.acquire().outcome is LeaseOutcome.ACQUIRED
    assert second.acquire().outcome is LeaseOutcome.ALREADY_HELD
    assert second.acquire().acquired

