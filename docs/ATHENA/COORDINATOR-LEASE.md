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

## Required safeguards (all covered by `scripts/athena/tests/test_lease.py`)

1. **Exclusive acquisition.** Two contenders create the same `claims/e<K>`; the
   create-only ref means exactly one wins. The loser gets `HELD_BY_OTHER`.
2. **Renewal.** `renew` extends the expiry and records activity.
3. **Expiry.** A lease past its expiry is reported `HELD_EXPIRED`; it is **not**
   automatically free.
4. **Stale-holder fencing.** A superseded holder cannot `renew` or `release`; the
   run-id/epoch check raises `LeaseSuperseded` / `NotLeaseOwner`, so a stale
   holder can never overwrite a newer holder's state.
5. **Release.** `release` creates one release event; it is idempotent, and the
   next acquire takes the next epoch.
6. **Crash recovery.** `recover` takes over only an *expired* lease, records
   provenance (`recovered_from`, `inspection`), and is compare-and-swap: two
   contenders create the same `e<K+1>` and only one wins (`RECOVERY_LOST` for the
   other).
7. **Cross-context contention.** The lease is shared through the repository, so
   independent agent-server contexts contend on the same refs.
8. **Fail closed.** A missing renewal only shortens the visible expiry; it never
   makes a held lease look free.

## What is deliberately not in this change

- **CI coverage.** `backend-ci.yml` triggers on `backend/**` only, so this
  `scripts/**` change runs no workflow. The path-filter exemption is recorded on
  the PR. Adding `scripts/**` to CI is a workflow change and is owner-gated
  (issue #178).
- **Wiring into the automation prompt and `AGENTS.md`.** Requiring every ATHENA
  run to acquire the lease is a change to agent authority/process and is
  owner-gated (issue #178). This change provides the mechanism and the runbook;
  the enforcement point is a separate owner-approved change.
