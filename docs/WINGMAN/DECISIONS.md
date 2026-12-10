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


### C-011 — ADR-008 contract shape: scope bound, ceiling complement, actor kind, terminal revocation

**Context.** PR #217 proposes ADR-008 (agent identity, delegation, approval
binding) for issue #10. On head `1afa5e6` the independent THEMIS review returned
`REJECT` with eight findings. Four change the shape of the proposed contract and
need adjudication; the other four are mechanical once those are settled. The
question is what the contract must say, not whether to accept ADR-008 (acceptance
is the owner's decision).

**Decision (ZEUS, `ZEUS-2026-12-10-U66-01`): `DECIDED`, within delegated authority.**
The ADR is a *proposed* record. Correcting it to match accepted ADRs and to make
its own guarantees structural is architecture adjudication inside approved
boundaries; it changes no accepted ADR, gate, or authority.

1. **Delegation scope is a first-class bound.** THEMIS finding 1 is upheld. §3
   defines `Delegation.scope`, but §5's `effective` set intersected capabilities
   only, and §6 step 6 read the *delegator's* scope, never the delegation's. An
   implementer following the text would ship a scope-escalation hole. The revision
   makes "resource inside the delegation" a term in §5 and §6 step 6: the requested
   resource must fall inside **both** the delegator's `ActorContext` and the
   delegation's `scope` + ids, with `resource_bounds` as further narrowing.
   Containment is deterministic: same `ResourceScope` value and an id in the
   delegation's id set; `personal` matches only the delegator's own resources. A
   delegation that must span scopes is issued as one delegation per scope. This
   follows ADR-004 §6 ("a delegation is a subset of the delegator's effective
   permissions *and* scope") and ADR-006 §5.
2. **The ceiling is the complement of the union of ADR-004 §6's never-delegable
   class and `_ADMIN_ONLY`.** THEMIS finding 2 is upheld. The enumerated list
   omitted `members:invite` and `settings:update`, both `_ADMIN_ONLY` in
   `policies.py` and both in ADR-004 §6's never-delegable list. Replacing the
   enumeration with a complement keeps the records from drifting. The union is
   required, not just §6: `tasks:delete` is `_ADMIN_ONLY` but absent from ADR-004
   §6, so "complement of §6" alone would make it delegable. That ADR-004 §6
   omission is recorded for a separate correction; this ADR does not amend
   ADR-004. The ADR still lists the class explicitly for readability.
3. **An explicit actor kind replaces the "denied by construction" claim.**
   THEMIS finding 3 is upheld. `Principal` carries no agent marker and `decide()`
   denies a role-less principal only because `permissions_for()` returns the empty
   set — a convention, not a structure. The contract requires
   `Principal.actor_kind` with values `human`/`agent` (default `human` for existing
   callers), with role resolution rejecting `agent` before permission lookup. This
   is a backward-compatible field addition for the P5-01 implementation; it is
   specified here, not implemented by this docs-only PR. A separate
   `AgentPrincipal` type was rejected: it forks identity across every port for no
   additional guarantee.
4. **Suspension or removal revokes delegations terminally.** THEMIS finding 4 is
   upheld. The draft invalidated delegations only *while* the delegator was
   non-`ACTIVE`, so a delegation could revive on re-admission. The revision states
   that suspension or removal revokes every delegation the human issued and
   reactivation never revives one; only a new delegation does. This matches
   `AGENTS.md` ("removal is terminal for access") and ADR-003.

**Mechanical follow-ons (findings 5-8, also addressed in the revision).** A
per-`action_type` canonical parameter schema; invalidation on an agent-version
change and on execution by a different agent or delegation; "consequential"
defined by ADR-004 §6's always-approval-gated class; a specified agent
authentication mechanism with a distinct credential; explicit acceptance-scenario
10-13 checks; and the ADR-006 `TaskAccessPolicy` dependency, replacing the claim
that today's `_decide_scope` (whose SHARED branch admits any same-squadron actor)
is sufficient.

**Not decided here.** Acceptance of ADR-008 remains the owner's decision, and so
does any amendment to issue #10's acceptance criterion (finding 7: P5-03 and P5-08
are deferred to ADR-010 and the capability catalog). This record changes neither.
It waives no check; APOLLO and THEMIS must still review the revised head SHA
independently.

**Consequence.** ATHENA applies the revision as append-only commits on
`athena/adr-008-agent-identity` and dispatches fresh APOLLO and THEMIS reviews at
the new SHA. PR #217 stays `Proposed` and unmerged pending owner acceptance.


### C-012 — ADR-008 revision 3: per-grant scope ceiling, allow-list ceiling, delegator-approval bar, grant at squadron scope

**Context.** PR #217 at `a943df84f1f7b4dd0fdca6536a9e4d417d19ac70`. Fresh
independent reviews: APOLLO returned `VERIFIED_WITH_GAPS` (five gaps, G1-G5) and
THEMIS returned `REJECT` (one blocking B1, three major M1-M3, seven minor m1-m7),
while confirming that all eight findings from the `1afa5e6` round were resolved in
intent. This is the third remediation cycle on ADR-008.

**Decision (ZEUS, `ZEUS-2026-12-10-U66-02`): `DECIDED`, within delegated
authority.** Revision 3 must state:

1. **B1 upheld - per-grant scope ceiling.** Every capability in
   `delegation.capabilities` is bounded by that permission's ADR-004 section 4
   scope ceiling, at grant time and at decision time. A delegation whose `scope`
   is wider than any listed capability's ceiling is rejected at grant; the
   decision-time reach check adds the capability ceiling as a term. A falsifiable
   test is required: an officer holding `tasks:create` with a `team` ceiling
   cannot issue a `squadron`-scoped delegation.
2. **M1 upheld - allow-list, not complement.** The ceiling is the union of
   ADR-004 section 6's three delegable classes. A permission that no accepted ADR
   classifies is not delegable. The implementing ticket adds an exhaustiveness
   test over the `Permission` enum that fails when a permission is unclassified.
3. **M2 upheld - no delegator self-approval.** Where approval is required, the
   human who issued the delegation may not approve a proposal produced under it.
   Non-consequential actions need no approval, so the bar costs nothing there.
   `proposed_by` and `decided_by` stay separately recorded, and the section cites
   ADR-004 section 6 as the reconciled rule.
4. **M3 upheld - grant at squadron scope.** `delegations:grant` is exercised at
   its ADR-004 ceiling (`sq-only`); `delegation.scope` is a narrowing field on
   the record, never a grant-time scope requirement.
5. **Minor findings adopted as written.** m1: `delegations:read` is delegable.
   m2: scenario 13 is audit history, and spec section 11 is deferred to ADR-010.
   m3: audit summaries are field-level minimized per ADR-013's envelope rules.
   m4: the row holds current state; history is a separate append-only transition
   table. m5: `purpose`, `action_type`, and the `resource_bounds` count cap are
   enumerated by the capability catalog (#80/P5-07), and the ADR says so. m6: a
   C-series ordering note. m7: date and read count. APOLLO's G1-G5 are adopted
   too, including P5-08 = #81 (P5-07/#80 is its dependency).
6. **Remediation bound.** One further bounded revision is authorized because
   every remaining item is fully specified and no open design question remains.
   If the resulting SHA draws another `REJECT` without a new technical question,
   ATHENA escalates to the owner instead of iterating.

**Not decided here (owner-reserved).** ADR-008 acceptance: the document stays
`Proposed`, and whether landing a `Proposed` ADR constitutes acceptance is the
owner's call. The issue #10 acceptance-criteria amendment for P5-03/P5-08 is also
the owner's (C-011).

**Consequence.** ATHENA applies revision 3 as append-only commits on
`athena/adr-008-agent-identity` and dispatches fresh APOLLO and THEMIS reviews at
the new SHA. PR #217 stays unmerged. C-009 and C-010 live on PR #216's branch;
C-011 and this entry assume that PR lands first. If #217 merges first, the
missing entries are added by the next checkpoint PR without renumbering.
