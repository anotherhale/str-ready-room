# ADR-008: Agent identity, delegation, and approval binding

- **Status:** Proposed — awaiting owner acceptance ([#10](https://github.com/anotherhale/str-ready-room/issues/10))
- **Date:** 2026-12-10 (UTC)
- **Supersedes:** none
- **Related:** ADR-004 (role and permission matrix), ADR-005 (data isolation),
  ADR-006 (task scope and ownership), ADR-009 (Jev provider and context),
  ADR-013 (decision intelligence)
- **Reconciled against:** `main` at `ae47c3d7cc666da73b2dc3542148ed9cf1362d1e`
- **Revision:** r2 (2026-12-10 UTC) — answers the independent THEMIS review of
  `1afa5e6`; adjudicated by ZEUS `ZEUS-2026-12-10-U66-01`
  (`docs/WINGMAN/DECISIONS.md` C-011)

## Context

Humans, agents, and delegated authority are three different things
(`docs/SQUADRON_PLATFORM_EXPANSION.md` §10). A human principal acts with a role
and a scope. An agent is a registered, versioned actor that holds **no** role. A
delegation is an explicit, revocable, expiring grant that lets a named agent act
for a named human, for a named purpose, within a bounded capability set.

No agent runtime exists today. What does exist, and constrains this decision:

| Existing element | Where | What it fixes |
|---|---|---|
| `Principal(id, display_name, timezone, roles, attributes)` | `domain/identity/principal.py` | Identity answers *who*; it carries no actor-kind marker today (§2.1 adds one) |
| `AuthorizationPolicyService.decide()` | `domain/authorization/authorization_service.py` | Ordered, short-circuiting check: `ACTIVE` membership → permission → resource scope when `context.scope` is set, else the legacy ownership check |
| `ResourceScope` | `domain/authorization/authorization_service.py` | `personal`, `shared`, `team`, `squadron`, `duty_position` |
| Permission catalog | `domain/authorization/permissions.py` | Already includes `agents:*`, `delegations:*`, `approvals:*`, `workflows:*` |
| Role grants | `domain/authorization/policies.py` | `AGENTS_MANAGE` is admin-only; `AGENTS_READ`/`DELEGATIONS_*` are held by `officer` and `squadron_admin`, never by `team_lead` or `member` |
| Denial codes | `domain/authorization/authorization_service.py` | Emits `forbidden`, `forbidden_membership`, `forbidden_scope`, `forbidden_ownership` |
| `approval_required` | ADR-004 §4 (denial code) and §6 (approval gate), stated in `AGENTS.md`; **no code emits it today** | The approval gate this ADR adds must be the first emitter |
| Advisory AI ports | ADR-009, ADR-013 | A provider receives no principal, permission, repository, or connection string |

Two facts make this decision necessary rather than cosmetic. First, `decide()`
resolves permissions from the principal's **roles**. An agent holds no roles, so a
role-less principal is denied today only because `permissions_for()` returns the
empty set — a convention, not a structure, since nothing stops an agent principal
being constructed with a role. §2.1 makes that guarantee structural with an
explicit actor kind. Second, `AGENTS.md` already states the outcome — "Agents hold
**no** roles… They act only through explicit, revocable delegation and may never
perform a human-accountability action" — but no record defines the records, the
check order, or the approval binding that make that sentence testable.

## Decision

### 1. Three records, three lifetimes

| Record | Lifetime | Owned by |
|---|---|---|
| `AgentIdentity` | Long-lived registration; versioned | A human with `agents:manage` at squadron scope |
| `Delegation` | Short-lived; expires or is revoked | A human with `delegations:grant` at the delegation's scope |
| `Approval` | Single-use; bound to one canonical action | A human with `approvals:decide` at the action's scope |

An agent is **not** a role, a scope, a team, or a duty position. It never appears
in `RoleGrant`, and no policy maps an agent to permissions.

### 2. `AgentIdentity`

| Field | Rule |
|---|---|
| `agent_id` | Stable, opaque, server-assigned. Never derived from a name. |
| `name` | Human label. Not unique-keyed and never used for a decision. |
| `version` | Monotonic integer, bumped on any capability or behaviour change. Recorded on every action so history is never reinterpreted. |
| `declared_capabilities` | A set of `Permission` values the agent's code may request. A **declaration**, not a grant. |
| `registrar_id` | The human principal that registered it. Accountability, not authority. |
| `squadron_id` | Tenant key (ADR-005). An agent belongs to exactly one squadron. |
| `enabled` | Operator switch. A disabled agent is denied before any delegation is read. |

`declared_capabilities` is a ceiling on what any delegation to that agent may
contain. It never grants anything on its own.

### 2.1 Actor kind and agent authentication

Identity must distinguish a human actor from an agent actor structurally, not by
the accident that an agent has no roles.

- `Principal` gains `actor_kind ∈ {human, agent}`. The default is `human`, so
  existing callers are unchanged. The value is set only when the principal is
  resolved, never from a request field (ADR-005).
- Role resolution rejects `actor_kind == agent` **before** permission lookup:
  `permissions_for()` returns the empty set for an agent principal regardless of
  any role string it carries. An agent can therefore never be admitted by a role,
  and the guarantee is testable, not conventional. A separate `AgentPrincipal`
  type is rejected: it forks identity across every port without adding a guarantee.
- An agent authenticates with its own credential type, never a human session,
  token, or cookie. The credential is issued at registration, rotatable, and
  revoked on disable or deregistration; it resolves to an agent principal
  (`actor_kind == agent`, `agent_id`, `version`). An agent credential presented on
  a human endpoint is rejected and recorded as a detection event. That is what
  makes "credential reuse is detectable" testable rather than aspirational.

### 3. `Delegation`

| Field | Rule |
|---|---|
| `delegation_id` | Stable, server-assigned. |
| `agent_id` | The delegate. Must be registered, enabled, same squadron. |
| `issued_by` | A human principal holding `delegations:grant` at the delegation's scope. Never an agent. |
| `purpose` | A short enumerated purpose code, not free text. The action class must match it. |
| `capabilities` | A set of `Permission` values. Must be a subset of the agent's `declared_capabilities` **and** of a fixed delegation ceiling (§4). |
| `scope` | One `ResourceScope` plus the concrete ids it applies to (team, duty position, or squadron). A **bound**, enforced at decision time (§5, §6 step 6), not a label. |
| `resource_bounds` | Optional narrowing: task ids, series ids, or a count cap. Empty means "any resource inside `scope`". |
| `issued_at`, `expires_at` | `expires_at` is mandatory and bounded (default 24 h, maximum 30 days). |
| `revoked_at`, `revoked_by` | Set by a human with `delegations:revoke`. Revocation is immediate and irreversible for that record. |

A delegation is **attenuated by construction**: it can only ever narrow authority.

### 4. The delegation ceiling

The ceiling is **the complement of the union of ADR-004 §6's "Never delegable"
class and every permission `policies.py` marks `_ADMIN_ONLY`**. ADR-004 is the
source of truth for the class; enumerating it here a second time lets the two
records drift, and they did — the first draft of this ADR omitted `members:invite`
and `settings:update`, both of which ADR-004 §6 lists and `policies.py` marks
`_ADMIN_ONLY`. Taking the union closes one gap the two sources have today:
`tasks:delete` is `_ADMIN_ONLY` in `policies.py` but absent from ADR-004 §6's
list, so "complement of ADR-004 §6" alone would wrongly make it delegable. That
ADR-004 §6 omission is recorded for a separate correction; this ADR does not amend
ADR-004. For readability the class is:

- `*:manage` (including `squadron:manage`, `members:manage`, `agents:manage`,
  `workflows:manage`, `categories:manage`, `duty_positions:manage`, `teams:manage`);
- `members:invite`, `settings:update` — membership and configuration changes;
- `approvals:decide` — approval is a human-accountability action;
- `tasks:acknowledge`, `turnover:acknowledge` — human accountability;
- `audit:read` and `delegations:*` — authority over the authority system itself;
- `demo:*` — demo-only verbs;
- `tasks:delete` — destructive, and already admin-only.

The ceiling is a constant in code, not configuration. Adding a permission to it
is an amendment to this ADR. When ADR-004 §6 or `_ADMIN_ONLY` changes, this
ceiling changes with it; a test asserts the ceiling equals `Permission` minus the
union of the ADR-004 §6 class and `_ADMIN_ONLY`.

### 5. Effective authority is the intersection, evaluated live

For an agent action, the effective capability set is:

```
effective = delegation.capabilities
          ∩ agent.declared_capabilities
          ∩ delegation_ceiling
          ∩ delegator's permissions at decision time
```

The last term is evaluated **on every request**, not cached at grant time. If the
delegator is suspended, removed, or loses a permission, the delegation loses it in
the same instant. Authority never widens silently and never survives its source.

Capability is only half of attenuation; **reach** is the other half. An action is
allowed only if the target resource is inside the delegation's `scope` **and** the
delegator's `ActorContext`:

```
reach = inside(resource, delegation.scope + delegation.ids)
      ∧ inside(resource, delegator's ActorContext)
      ∧ (resource_bounds is empty ∨ resource ∈ resource_bounds)
```

`inside` is deterministic: the resource's `ResourceScope` equals the delegation's
scope **and** its concrete id (team, duty position, or squadron) is in the
delegation's id set; a `personal` scope matches only resources owned by the
delegator. A delegation that must span scopes is issued as one delegation per
scope. This is what makes acceptance scenario 10 ("an agent cannot access data
outside its delegated scope, even if prompted to") testable, and it satisfies
ADR-004 §6 ("a delegation is a subset of the delegator's effective permissions
*and* scope") and ADR-006 §5.

### 6. Authorization check order for an agent action

The order extends the existing `decide()` sequence; it does not replace it. Each
step short-circuits and returns a typed denial.

1. **Agent resolved and enabled.** Unknown, disabled, or cross-squadron agent →
   `forbidden`. The credential must be an agent credential (§2.1).
2. **Delegator membership `ACTIVE`.** Evaluated before any capability is read,
   reusing the existing `forbidden_membership` code. Suspension or removal
   **revokes** every delegation the human issued, terminally: re-admission never
   revives a revoked delegation, and only a new delegation restores authority.
3. **Delegation live.** Not revoked, not expired, same squadron → otherwise
   `forbidden`.
4. **Purpose match.** The requested action class must equal the delegation's
   purpose → otherwise `forbidden`.
5. **Capability.** The requested `Permission` must be in `effective` (§5) →
   otherwise `forbidden`.
6. **Resource scope and delegation reach.** The target must be inside **both** the
   **delegator's** assembled `ActorContext` (squadron, teams, duty positions) and
   the delegation's `scope` + ids (§5). An agent never holds a scope of its own, so
   it can never act wider than the human who delegated, nor wider than the
   delegation. Denials reuse `forbidden_scope`.
7. **Resource relationship and `resource_bounds`.** Applies the resource's own
   relationship rule, then narrows to the bound ids if present.
8. **Approval gate.** If the action class is consequential (ADR-004 §6's
   always-approval-gated class), a matching approved `Approval` must exist (§7) →
   otherwise `approval_required`.
9. **Audit.** The action is recorded with initiating human, agent id and version,
   delegation id, capability, target, and result.

Steps 2-3 are the agent equivalent of the existing membership check. The agent
path adds delegation resolution, delegation reach, and the approval gate; it does
not fork the policy. **Scope and relationship are reused from the ADR-006
`TaskAccessPolicy`, once it exists — not from today's `_decide_scope`.** Today's
`SHARED` branch admits any same-squadron actor (pinned by
`test_shared_scope_requires_squadron_membership`), which is not ADR-006's shared
scope; building the agent path on it would inherit an over-broad decision. Until
the ADR-006 policy lands, the agent path is gated on it rather than on the
placeholder.

### 7. Approval binding

An `Approval` binds one human decision to one exact action.

| Field | Rule |
|---|---|
| `approval_id` | Stable, server-assigned. Single-use. |
| `action_type` | Enumerated. Not free text. Each `action_type` has a **canonical parameter schema** (field names, types, normalization) defined beside the action catalog. `parameters_hash` is computed only after the parameters validate against that schema. |
| `parameters_hash` | SHA-256 over a canonical JSON encoding of the action's parameters (sorted keys, no insignificant whitespace, no floats, no nulls) under the `action_type`'s schema. Two encodings of the same action must hash identically or the binding is not testable. |
| `proposed_by` | Principal that proposed it: a human, or an agent plus its `run_id`. |
| `required_permission` | The capability the action needs, recorded for the audit. |
| `requested_at`, `expires_at` | Approval expires; an expired approval is not usable. |
| `decided_by`, `decided_at`, `state` | `decided_by` must be a human principal. `state ∈ {pending, approved, rejected, expired, invalidated}`. |

**Invalidation.** Any of the following invalidates an approval; the action then
requires a new one:

- any change to a parameter that feeds `parameters_hash`;
- a different target resource;
- expiry;
- revocation of the delegation the proposal was made under;
- execution by a **different agent** than the one that proposed it, or under a
  **different delegation**;
- a change to the agent's **version** (the approved action was reviewed against a
  specific agent build);
- the approver losing `approvals:decide` at the action's scope.

**Consequential action.** An action class is consequential when it is in ADR-004
§6's always-approval-gated class (`approvals:decide`-equivalent outcomes,
destructive verbs, and any verb ADR-004 §6 marks as requiring a human decision).
The class is read from ADR-004, not re-listed here.

**Separation of duties.** An agent can never satisfy an approval: `decided_by`
must be a human principal, and it must not be the agent. A human may approve a
proposal their own delegation produced — the approver is accountable for the
*decision*, which is distinct from a task's accountable owner (ADR-006) — and the
approval records `proposed_by` and `decided_by` separately so the relationship is
always visible. A human may never approve an action they proposed themselves.

### 8. Prohibited by design

- Agents hold no roles and are never a `Principal.roles` entry.
- Agents never reuse, hold, or present a human session credential, token, or cookie.
- No agent-to-agent delegation chains. A delegation's `issued_by` is always human.
- No self-approval, and no agent satisfying a human-approval requirement.
- No unrestricted shell, filesystem, SQL, HTTP, or generic CRUD tool. Tools are a
  fixed, enumerated catalog with a declared risk class.
- A model's output never selects a tool, a query, a filter, or an identity
  (ADR-009, ADR-013). The model proposes; the application authorizes.

### 9. Audit

Every agent action, every delegation grant and revocation, and every approval
decision is recorded append-only with: initiating human (when applicable), agent
id and version, `run_id`, delegation id, capability, **tool name and version**,
target, before/after summary, result, and correlation id. Denials are recorded
too, with their denial code. No secret, credential, or raw provider payload is
stored. The tool name and version are recorded because "no unrestricted tool" is
only auditable if the record names the tool that ran.

The agent-action audit is its **own** squadron-scoped append-only table. Per
ADR-005 it carries both `squadron_id` (tenant) and `owner_id` (the initiating
human, when there is one); per ADR-005's documented exception it is not
`decision_audit_records`, which deliberately stores no principal identifier.
Every read is tenant-filtered in SQL.

## Consequences

- The permission catalog needs no new verbs; `agents:*`, `delegations:*`,
  `approvals:*`, and `workflows:*` already exist.
- `AuthorizationPolicyService` gains a delegation-aware entry point, or a thin
  `AgentAuthorizationService` composes it. Either way the scope and ownership
  logic is reused from the ADR-006 `TaskAccessPolicy`, not duplicated; the agent
  path must not fork the policy, and must not build on today's `_decide_scope`
  `SHARED` placeholder.
- New tables: `agents`, `delegations`, `approvals`, all squadron-scoped with
  `squadron_id` and `owner_id` (ADR-005). Delegations and approvals are
  append-oriented; a revocation or decision is a new state, never a rewrite of
  history.
- Every agent action costs one extra read (delegation + delegator permissions)
  and one audit write. That is the price of attenuation; it is not negotiable.
- `AGENTS.md` gains an agent-runtime section **when this ADR is accepted**, not
  before. Until acceptance the existing invariant ("agents hold no roles; they act
  only through explicit, revocable delegation") stands alone.
- The frontend gains nothing from this ADR. It may display an approval inbox, but
  it never decides authorization.

## Alternatives considered

| Alternative | Rejected because |
|---|---|
| Give agents a synthetic role | Collapses identity and authority, and lets a role grant outlive its delegator. A role cannot attenuate or expire per action. |
| Let the agent inherit the initiating human's session | Explicitly forbidden by §10; it makes every agent action indistinguishable from the human's own and defeats audit. |
| Cache effective authority at delegation time | A delegation would survive the delegator's suspension or a permission change. Live intersection is stricter and simpler to reason about. |
| Bind approvals to a free-text description | A changed parameter would not invalidate the approval. The hash binding is what makes "the human approved *this*" testable. |
| Let an agent approve its own proposal | Removes the human accountability the whole model exists to preserve. |

## Unresolved questions (confirmable defaults, non-blocking)

1. **Default delegation lifetime.** Proposed: 24 h default, 30 days maximum.
2. **Approval expiry.** Proposed: 72 h, then `expired`.
3. **Denial audit volume.** Proposed: record all denials; revisit if volume
   becomes a problem.
4. **Delegation ceiling review cadence.** Proposed: reviewed whenever a permission
   is added to `Permission`.

Each has a working default and can be amended without changing the model.

## Validation

Documentation only; no code, schema, or migration changed. Checked against
`main` at `ae47c3d`:

- The check order in §6 extends the order implemented in
  `domain/authorization/authorization_service.py` (`membership → permission →
  scope → ownership`): it inserts agent resolution, delegation liveness, purpose
  match, and delegation reach before the existing steps, and the approval gate
  after them. It contradicts nothing.
- The capability sets in §3-§5 reference only existing `Permission` values in
  `domain/authorization/permissions.py`.
- The ceiling in §4 is the complement of the union of ADR-004 §6's never-delegable
  class and `_ADMIN_ONLY`, and the existing role grants are consistent with it:
  `AGENTS_MANAGE`, `MEMBERS_INVITE`, `SETTINGS_UPDATE`, and `TASKS_DELETE` are
  `_ADMIN_ONLY`, and `DELEGATIONS_*` are held by `officer` and `squadron_admin` in
  `policies.py`. The one source gap — `tasks:delete` is `_ADMIN_ONLY` but not in
  ADR-004 §6's list — is closed by the union and recorded for a separate ADR-004
  correction.
- Scope and relationship are taken from the ADR-006 `TaskAccessPolicy`, not from
  today's `_decide_scope`: its `SHARED` branch admits any same-squadron actor
  (`test_shared_scope_requires_squadron_membership`), which is broader than
  ADR-006's shared scope.
- The prohibitions in §8 match the durable invariants already stated in
  `AGENTS.md` and ADR-009 / ADR-013.
- Sections 10-13 of `docs/SQUADRON_PLATFORM_EXPANSION.md` are each
  addressed: 10 → §1-§6, 11 → §2, §7, §9, 12 → §5-§7, 13 → §9.

### Acceptance scenarios this ADR makes testable

The ADR is the contract behind issue #10's acceptance scenarios; each maps to a
concrete, falsifiable check:

| # | Scenario | Contract |
|---|---|---|
| 10 | An agent cannot reach data outside its delegated scope, even if prompted to | §5 `reach`, §6 step 6 |
| 11 | An agent action with no live delegation is denied before any capability is read | §6 steps 2-3 |
| 12 | A consequential action without a matching approval returns `approval_required` | §6 step 8, §7 |
| 13 | A changed parameter, target, agent, delegation, or agent version invalidates an approval | §7 invalidation |

These are assertions for P5-01/P5-02/P5-04 to implement; this documentation change
does not add them. The literal issue #10 criterion ("P5-01..P5-04 and P5-08 can
implement directly") is covered here for P5-01, P5-02, and P5-04; P5-03 is tracked
by ADR-010 (#12) and P5-08 by P5-07 (#80). Closing #10 on this ADR requires
recording that split on the issue; this ADR does not claim the deferral as done.

### Scope of issue #10 coverage

This ADR specifies the agent, delegation, and approval records that P5-01, P5-02,
and P5-04 implement, and it is the contract P5-08's approval gate binds to. It does
**not** specify two things the issue's criterion also names, and it does not claim
to:

- **P5-03 (durable workflow run state machine).** `run_id` appears here only as a
  correlation field. The run record, status set, retries, cancellation, and
  recovery belong to ADR-010 (#12), which is still Pending.
- **P5-08 (tool gateway budgets, rate limits, idempotency, execution contract).**
  §8 fixes the tool catalog and the prohibition on unrestricted tools; the
  execution contract and budgets come from the capability catalog (P5-07) and
  `docs/SQUADRON_PLATFORM_EXPANSION.md`.

## References

- `docs/SQUADRON_PLATFORM_EXPANSION.md` §10 (agent identity, authentication,
  delegation), §11 (agentic workflows), §12 (authorization), §13 (audit)
- `AGENTS.md` — identity and authorization invariants
- `docs/adr/ADR-004-role-permission-matrix.md`
- `docs/adr/ADR-005-data-isolation-migration.md`
- `docs/adr/ADR-006-task-scope-sharing.md`
- `docs/adr/ADR-009-jev-provider-context.md`
- `docs/adr/ADR-013-decision-intelligence.md`
- Superseded draft PRs #136 (conflicting branch, closed by the owner 2026-12-09)
