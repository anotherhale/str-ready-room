# ATHENA coordinator single-writer lease (issue #182)

The ATHENA scheduled coordinator runs every 30 minutes. When a run overruns its
slot, the next dispatch starts while the previous run is still writing shared
state. That has produced duplicate gate work, conflicting checkpoint writes, and
wasted runs (issue #182). The owner's decision is a **durable single-writer lease
that is shared across every agent-server context** — not a workspace-local lock.

`scripts/athena/lease.py` implements that lease on GitHub's create-only git refs,
reusing the proven atomic-store primitives from `scripts/wingman/coordination.py`.

## Why refs

GitHub's only atomic write is *creating* a ref (`POST /git/refs` succeeds once; a
second creator gets `422`). Updating a ref is last-writer-wins, and conditional
requests are refused for unsafe methods. So the lease never mutates a fact: every
fact is a create-only ref and the current state is *derived* from the ref set.
Because the refs live in the repository, every context that can push to
`anotherhale/str-ready-room` sees the same lease.

```
refs/athena/coordinator/claims/e<K>                 epoch K claim (create-only => CAS)
refs/athena/coordinator/renewals/e<K>/<RUN>-<n>     renewal inside epoch K
refs/athena/coordinator/releases/e<K>               release of epoch K (idempotent)
refs/athena/coordinator/recoveries/e<K>/<RUN>-<n>   advisory recovery intent (never a lock)
```

The **epoch is the fencing token**. It increases monotonically, and a new epoch
is created only by an explicit `recover` of an *expired* lease.

## How a run uses it

A run must acquire the lease **before any shared-state mutation or specialist
dispatch** — checkpoint edits, branch writes, review dispatches, merges. If
acquisition does not succeed, the run is read-only and exits without writing.

```bash
# 1. acquire (exit 0 = acquired; exit 1 = held by another/expired; exit 2 = error)
python3 -m athena.lease --run-id "$RUN_ID" acquire --activity "startup"

# 2. heartbeat while working (keeps the lease live; records activity)
python3 -m athena.lease --run-id "$RUN_ID" renew --activity "implementing #182"

# 3. release only after work has stopped (idempotent)
python3 -m athena.lease --run-id "$RUN_ID" release --activity "unit complete"

# inspect the current holder at any time
python3 -m athena.lease status
```

`PYTHONPATH=scripts` is required (or run from a checkout where `scripts/` is on
the path). The token comes from `GITHUB_TOKEN`/`GH_TOKEN`; the repo defaults to
`anotherhale/str-ready-room` (override with `--repo` / `$READY_ROOM_REPO`).

`--run-id` must be **unique per context** (a conversation UUID plus a nonce). Two
contexts that share a run id both believe they hold the lease, so never reuse one.
Renew as a heartbeat well inside the TTL (e.g. every ~10 minutes): `renew`
**refuses an expired lease**, so an overrunning run must `recover` (with an
inspection) rather than silently extend a lease another run is entitled to take.
The `refs/athena/` namespace is append-only and must never be deleted — epoch
monotonicity depends on prior claim refs persisting.

## Required safeguards (all covered by `scripts/athena/tests/test_lease.py`)

1. **Exclusive acquisition.** Two contenders create the same `claims/e<K>`; the
   create-only ref means exactly one wins. The loser gets `HELD_BY_OTHER`.
2. **Renewal.** `renew` extends the expiry and records activity, then re-reads the
   epoch and raises `LeaseSuperseded` if a newer epoch (or a recovery intent for
   the next epoch) now exists — a holder superseded mid-renewal is never told it
   still owns the lease.
3. **Expiry.** A lease past its expiry is reported `HELD_EXPIRED`; it is **not**
   automatically free. Expiry is sticky for the holder: `renew` refuses an
   expired lease, so an overrunning run must `recover`.
4. **Stale-holder fencing.** A superseded holder cannot `renew` or `release`; the
   run-id/epoch check raises `LeaseSuperseded` / `NotLeaseOwner`, so a stale
   holder can never overwrite a newer holder's state.
5. **Release.** `release` creates one release event; it is idempotent for the run
   that owns the current epoch, and the next acquire takes the next epoch. A
   superseded holder's release raises `NotLeaseOwner` instead of silently
   no-opping, and the CLI reports the epoch released and whether it is current.
6. **Crash recovery.** `recover` takes over only an *expired* lease, records
   provenance (`recovered_from`, `inspection`), and is compare-and-swap: two
   contenders create the same `e<K+1>` and only one wins (`RECOVERY_LOST` for the
   other). An empty `inspection` is refused, and expiry is re-validated
   immediately before the `e<K+1>` create, so a holder that renews during the
   window is not preempted.
7. **Cross-context contention.** The lease is shared through the repository, so
   independent agent-server contexts contend on the same refs.
8. **Fail closed.** A missing renewal only shortens the visible expiry; it never
   makes a held lease look free. Store read/create failures propagate as
   `StoreError` rather than being read as "free"; `recover` confirms its create
   by reading the new epoch back, like `acquire`.

## What is deliberately not in this change

- **CI coverage.** `backend-ci.yml` triggers on `backend/**` only, so this
  `scripts/**` change runs no workflow. The path-filter exemption is recorded on
  the PR. Adding `scripts/**` to CI is a workflow change and is owner-gated
  (issue #178).
- **Wiring into the automation prompt and `AGENTS.md`.** Requiring every ATHENA
  run to acquire the lease is a change to agent authority/process and is
  owner-gated (issue #178). This change provides the mechanism and the runbook;
  the enforcement point is a separate owner-approved change.
