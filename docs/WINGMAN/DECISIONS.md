# WINGMAN Decisions

Coordination and engineering decisions that are not already captured in an ADR or
in `AGENTS.md`. ADRs live in `docs/adr/`; `AGENTS.md` holds durable repository
invariants. This file records *how the coordinator works* and *why*.

## Architecture decision records

| ADR | Title | Status | Issue |
|---|---|---|---|
| [ADR-001](../adr/ADR-001-deployment-classification.md) | Deployment, classification, data handling | **Accepted and merged** (`90decc5`); Q1–Q7 defaults adopted, formal confirmation outstanding | #3 |
| [ADR-002](../adr/ADR-002-authentication-session.md) | Authentication provider, session storage, cookies | **Accepted and merged** (PR #109, `f594bb7`) | #4 |
| ADR-003 | Squadron bootstrap, invitation, membership lifecycle | READY | #5 |
| [ADR-004](../adr/ADR-004-role-permission-matrix.md) | Role and scoped-permission matrix | **Accepted and merged** (PR #108, `af31b65`) | #6 |
| [ADR-005](../adr/ADR-005-data-isolation-migration.md) | Data isolation, owner migration, schema evolution | **Accepted and merged** (PR #111, `dc98f8d`) | #7 |
| ADR-006 | Task scope, sharing, accountable ownership | READY | #8 |
| ADR-007 | Shared recurrence, duty routing, occurrence exceptions | Blocked on #8 | #9 |
| ADR-008 | Agent identity, delegation, approval binding | READY | #10 |
| ADR-009 | Jev provider, context assembly, failure strategy | READY | #11 |
| ADR-010 | Workflow persistence, retries, cancellation, idempotency | READY | #12 |
| ADR-011 | Notification channels/preferences and audit retention | READY | #13 |

## Coordination decisions

### C-001 — The WINGMAN instruction's "Issue #100 / ADR-1" is stale

**Decision:** treat **#3 (ADR-001)** as the initial ticket. #100 in this repository
is a frontend Notes/references view ticket, and the ADR set is #3–#13.

**Why:** the instruction's intent is "start with the first architecture decision".
The backlog is authoritative for what that ticket is. Executing #100 instead would
have skipped the prerequisite the spec calls for.

**Consequence:** when the instruction and the backlog disagree about identifiers,
the backlog wins and the discrepancy is recorded here.

### C-002 — ADRs precede application code in Phase 0

**Decision:** do not implement identity, squadron, task-sharing, Jev, or agent
runtime code until the ADR that governs it is accepted.

**Why:** each of those changes what data the system may hold and who may see it.
The spec makes classification and authorization prerequisites, not follow-ups.

**Consequence:** Phase 0 work is documentation, but it is not filler — it decides
the shapes later tickets must implement.

### C-003 — Unresolved organizational questions do not block the ADR set

**Decision:** ADR-001's Q1–Q7 block *real data* and *cloud deployment*, not the
remaining ADRs. Continue with #5–#13.

**Why:** the remaining ADRs decide an unclassified, synthetic-data build. Their
answers are engineering decisions and do not depend on classification approval.
Blocking them would stall the whole backlog on an external answer.

**Consequence:** if Q1/Q2/Q3 resolve differently (for example, approved egress),
ADR-002 and ADR-009 are amended rather than restarted.

### C-004 — Readiness follows closed dependencies, not finished work

**Decision:** a ticket moves `blocked` → `ready` only when every dependency issue
is **closed**, per `docs/WINGMAN/README.md` — not when the dependency's PR is open
and validated.

**Why:** the repository's own protocol says so, and a single rule is cheaper to
follow than a judgement call per ticket. The ADR-001 content is final, so merging
PR #105 and closing #3 unblocks #4 immediately.

**Consequence:** the unblocking step is explicit in `STATE.md` so the next session
does not have to rediscover it.

### C-005 — Coordinator state is reviewed like code

**Decision:** state artifacts are committed on a branch and opened as a PR, never
pushed to `main`.

**Why:** WINGMAN's git rules forbid direct pushes to `main`, and a reviewed state
file is a check on false claims of progress.

**Consequence:** until the state PR merges, GitHub issues are the recovery source
of truth. `CHECKPOINT.json` is written to be self-sufficient for that case.

### C-006 — Answer the ADR-001 organizational questions with adopted defaults

**Decision:** on 2026-11-24 the product owner directed that every open ADR-001
question be answered with a recommended default rather than left open. The
defaults adopted are:

| # | Default |
|---|---|
| Q1 | Controlled-network single host administered by unit IT; accreditation via the unit's existing security review; cloud out of scope |
| Q2 | UNCLASSIFIED only for the first release; synthetic data until confirmed |
| Q3 | No internet egress by default; internal controlled-network endpoint allowed per integration |
| Q4 | Minimal personnel fields: display name, membership, duty position, one optional work contact |
| Q5 | Retain indefinitely; explicit authorized deletion only; audit outlives its subject |
| Q6 | Operator nightly snapshot, 30-day retention, quarterly restore drill; RPO 24h / RTO 4h |
| Q7 | Env-injected secrets from an operator-managed store; never committed, logged, or returned by API |

**Why:** leaving all seven open kept the ADR in a permanent "unresolved" state and
made every downstream ADR argue from uncertainty. A recorded default gives
engineering a position to build against and gives each official a concrete
proposal to accept or overturn, which is faster than an open question.

**Boundary this decision does not cross:** these are project decisions, **not**
accreditation. No real operational or personnel data may be stored, no cloud
hosting is authorized, no default egress is permitted, and nothing here may be
cited as an authorization to operate. Each row is reversible by its named owner,
and overturning one is an amendment to ADR-001 — not silent configuration drift.

**Consequences:** #4 (ADR-002) unblocked and promoted to the front of the queue;
#11 (ADR-009) must default to a local/internal provider; #13 (ADR-011) can close
on Q5's basis; #104's profile fields are bounded by Q4.

### C-007 — The test harness must not pre-authorize the ADR-004 role matrix

**Context.** P0-12 (#14) introduces a multi-principal test harness while the
ADR-004 permission matrix is still unimplemented: today's `PolicyAuthorizer`
knows only the demo grants for `operator` and `viewer`.

**Decision.** `TestMember.principal()` maps only roles that have a live grant
(`squadron_admin` → `operator`, `read_only` → `viewer`). `member`, `officer`
and `team_lead` resolve as their pure ADR-004 roles and therefore hold no
permission yet.

**Why.** Mapping a future role onto `operator` would let tests pass against
permissions the role will never have, and would make the ADR-004 implementation
look complete before it exists. A red test that says "this role has no grant
yet" is truthful; a green test built on a borrowed grant is not.

**Consequence.** Feature tickets that need a `member` or `team_lead` grant
(#19, #34, #37, #46) become executable when #18 lands the matrix; the fixtures
inherit it with no change. `test_team_lead_has_no_demo_grant_until_adr_004_lands`
pins this and must be deleted by #18.


### C-008 — "Regenerating the index twice produces no diff" scopes to `EXECUTION_LOG.md`

**Context.** APOLLO's verification of PR #171 (#157) returned `VERIFIED_WITH_GAPS`
because a second `coordination.py index` run still changes `RUNS.md`: its header
carries the wall-clock render time and its rows carry `{age}m ago`, so the
generated registry snapshot moves on every run. #157's acceptance criterion reads
"Regenerating the index twice produces no diff."

**Decision (ZEUS, `ZEUS-2026-12-10-D01`).** In #157 "the index" is
`EXECUTION_LOG.md`, exactly as the issue's own scope text defines it —
"`coordination.py index` regenerates `EXECUTION_LOG.md` as an index of the
per-run log files". Idempotency is required of `EXECUTION_LOG.md`, and it holds
byte-for-byte. `RUNS.md` is the generated snapshot of the live registry, not the
index; its wall-clock content is intentional and pre-existing, and #157 lists
log-schema and historical-rewrite changes as out of scope, so changing its
rendering is a separate ticket rather than a defect in this one.

**Why not the other way.** Freezing `RUNS.md` would delete the relative-age
signal that makes the registry snapshot useful, and would change pre-existing
behaviour under a ticket that excludes it — a scope expansion disguised as
making a criterion pass.

**Consequence.** G1 is not an unmet acceptance criterion for #157. A determinism
requirement for `RUNS.md` needs its own ticket and its own acceptance wording.
This decision interprets an existing criterion; it waives no check, and APOLLO
and THEMIS still gate PR #171 on its own exact SHA.


### C-009 — Issue #179 (merge-gate hardening) needs owner authorization, not a routine dispatch

**Context.** #179 collects four residual items APOLLO and THEMIS declared
non-blocking on PR #175: (1) no frontend CI workflow, so a frontend-only PR has an
empty required-check set; (2) the required-check trigger text names
`.github/workflows/**` while the real filter is `backend-ci.yml`; (3) the gate names
no base branch and no approved merge method; (4) THEMIS's verdict vocabulary has no
ownership clause like APOLLO's. Issue #178 asks the owner whether PRs that change
the merge gate, agent authority, or CI require explicit owner approval, and is
undecided.

**Decision (ZEUS, `ZEUS-2026-12-10-U62-01`).** #179 changes the normative merge-gate
text in `AGENTS.md` and the `athena-coordination` skill, and item 1 adds a workflow
that changes the required-check set. Those are the changes #178 reserves to the
owner, so #179 requires owner authorization and is not dispatched. ATHENA may not
widen, narrow, or redefine its own delegation, and ZEUS may interpret the gate but
may not amend it.

**Why not dispatch the "safe" items alone.** Item 2 looks like wording, but it
changes the fail-closed rule for a workflow file that does not trigger itself: that
is gate semantics, not prose. Splitting items 2–4 out as "documentation" would
amend the gate through the back door while #178 is open.

**Consequence.** #179 stays open and undispatched until the owner decides #178. The
owner can unblock in two independent steps: approve a frontend CI workflow (item 1
is a capability addition whose only gate effect is to add a required check), and
decide #178. This classification is recorded so later runs do not re-derive it. It
waives no check and changes no gate.

### C-010 — PR #216 checkpoint: one bounded sixth review cycle, then owner escalation

**Context.** PR #216 is a documentation-only checkpoint carrying the U62-U64 handoff
blocks. Five independent review cycles (`9a899f4`, `3eb9eb0`, `028a858`, `ed3a16b`,
`9a361a0`) were run. Four failed on the same class — a statement about GitHub state
that was true when drafted and false when reviewed; cycle 2 (`3eb9eb0`) failed
instead on a broken-markdown regression (APOLLO G1) and head movement during
verification (APOLLO G2), with THEMIS `APPROVE_WITH_NOTES`. Cycle 5's blocking finding, named
identically by APOLLO (comment `7572866245`) and THEMIS (comment `7572872097`), is a
single mislabelled verdict word: the U63 block called APOLLO's `922a057f` report
(comment `7572548510`) `NOT_VERIFIED` when its verdict is `VERIFIED_WITH_GAPS`. U63's
own next-action note says that if the next cycle failed on the same class, ATHENA
should escalate instead of iterating.

**Decision (ZEUS, `ZEUS-2026-12-10-U64-01`).** Correct the cited findings and run one
further (sixth) review cycle on the same branch, then stop. The remaining defect is a
documentation-accuracy error whose fix is a single verdict word that the reviewers
themselves located and quoted; no architectural, interface, security, or gate
question is open. Escalating a one-word typo in a handoff document would spend owner
attention on a routine technical question, which the coordination contract reserves
for decisions genuinely beyond delegated authority. The larger operational risk runs
the other way: the durable handoff for five runs stays off `main` while the PR waits,
so a future run recovers from a stale checkpoint.

**Why not iterate indefinitely.** The authority to iterate is bounded here. If cycle 6
returns anything short of APOLLO `VERIFIED` plus THEMIS `APPROVE` or
`APPROVE_WITH_NOTES` with no blocking condition, PR #216 is escalated to the owner
with a decision brief and ATHENA stops. This decision is recorded precisely so a later
run cannot read the deviation as an open-ended licence to keep cycling.

**Consequence.** No gate condition is waived: cycle 6 is reviewed on its exact head by
independent APOLLO and THEMIS, and the nine-condition gate still governs any merge.
The four rules now written into the U64 block (quote verdict, comment id, and SHA
together; no live head in a block; freeze before review; reviews are PR comments)
remove the mechanism that produced the recurring failure class. If the fix is wrong, the gate
fails closed and the PR escalates; nothing merges on this decision alone.

### C-013 — PR #216: bounded documentation correction of the reviewer-named defects

**Context.** The owner's 03:57Z instruction on PR #216 directs ATHENA to reconcile the
live head and resolve the two THEMIS SHOULD-FIX findings and APOLLO's blocking finding
"only if an authorized, bounded correction is approved; any new commit invalidates both
reports and requires a fresh pair on the new final SHA." The live head was
`4a2f7e308f17bc7fe5de61a2ef97f765db463d12`. The reports bound to that exact SHA were:
APOLLO `NOT_VERIFIED` (comment `7573216791`), rejecting on one factual inaccuracy — the
U64 block and C-010 claim "all five" failed cycles failed on the same class, which the
`3eb9eb0` cycle falsifies; and THEMIS `APPROVE_WITH_NOTES` (comment `7573243182`),
"Blocking conditions: None," with two SHOULD-FIX findings (the same "all five" claim;
and a present-tense "reports are posted" for a head with no report) and three NITs.

**Decision (ZEUS, `ZEUS-2026-12-10-U67-01`).** Approve a bounded, documentation-only
correction of exactly the reviewer-named items: the "all five cycles" claim in the U64
block and in C-010 (restate as "four of the five," naming cycle 2's actual basis); the
present-tense "reports are posted" wording (make it forward-looking); and the three
NITs (freeze-break timing, "not resolvable" → "not independently verifiable", and the
cycle-4/cycle-5 antecedent split). This approval is the "authorized, bounded correction"
the owner's instruction requires. It is within delegated authority: a documentation-
accuracy disposition in a handoff document, with no architectural, interface, security,
or gate question open.

**Why bounded.** The change touches only historical prose in three documentation files;
it adds no claim about live state, rewrites no correct history, and expands no scope.
Every corrected item is a defect the two independent reviewers themselves named and
quoted.

**Consequence.** No gate condition is waived or created. Any commit to the branch
invalidates both `4a2f7e3` reports, so fresh independent APOLLO and THEMIS reports are
required on the new final SHA, and the nine-condition gate still governs any merge. This
decision authorizes the correction only; it authorizes no merge and no waiver.



