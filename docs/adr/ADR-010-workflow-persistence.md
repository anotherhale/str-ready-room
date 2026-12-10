# ADR-010: Workflow persistence, retries, cancellation, and idempotency

- **Status:** Proposed — awaiting owner acceptance ([#12](https://github.com/anotherhale/str-ready-room/issues/12))
- **Date:** 2026-12-10 (UTC)
- **Supersedes:** the closed draft PR #147 (stale against `main`; superseded test-double fix landed in PR #138)
- **Related:** ADR-004 (role and permission matrix), ADR-005 (data isolation and schema evolution),
  ADR-006 (task scope and ownership), ADR-007 (recurrence: mutable state plus append-only history),
  ADR-008 (agent identity, delegation, approval binding — **Proposed**, PR #217),
  ADR-009 (Jev provider and context), ADR-011 (notification channels and audit retention — pending),
  ADR-013 (decision intelligence)
- **Reconciled against:** `main` at `0b0364e03ef020ca547d8dcf4e6f2fe8d0e75a8f`
- **Revision:** r17 (2026-12-10 UTC) - applies ZEUS adjudication `D-053` and every r16 APOLLO and
  THEMIS finding: a `task_id` naming a `personal`-scope task is rejected at creation (`422`), which
  makes §7's `forbidden_scope` correct for every task-bound row and keeps §2.1's "no personal-scope
  task data" claim literally true (THEMIS MEDIUM-1); §11 now states one mechanism per path — the list
  applies the class predicate in SQL, the single-row read and cancel apply the squadron predicate in
  SQL and then the same policy — so §7's `403` is reachable and §11/§12 agree (THEMIS MEDIUM-2); the
  idempotency key is unique on `(squadron_id, owner_id, idempotency_key)` with `workflow_type` and
  `input_digest` compared in the replay match, so the rule is enforced atomically and a retry after a
  catalog bump is not a false conflict (THEMIS LOW-4, LOW-5, LOW-6, APOLLO G3); each catalog step
  carries `timeout_seconds`, so the `step_failed` branch has a defined trigger (THEMIS LOW-1); the
  stranded `output_json` disposition is recorded as W10 (THEMIS LOW-2); the §7 class enumeration names
  the `squadron` aggregate (THEMIS LOW-3); `## References` cites `D-052` (THEMIS LOW-7, APOLLO G2);
  and the record-accuracy and wording nits are corrected (THEMIS LOW-9, NIT-1-NIT-5, APOLLO G4, G5).
  No code, schema, route, or migration change.
- **Revision:** r16 (2026-12-10 UTC) - applies ZEUS adjudication `D-052` and the r15 THEMIS MEDIUMs
  plus r15 THEMIS LOW-1, LOW-2, and LOW-3 and the r15 APOLLO `action_type` gap: the §5 uniqueness
  tuple adds `workflow_type` (the replay match also compared `workflow_version` at r16; superseded in
  r17, see `D-053`), with a different type stated as `409` (THEMIS MEDIUM-3); cancellation is
  evaluated in ADR-004 §4's order and names the class's own denial code (THEMIS MEDIUM-2 and
  MEDIUM-1); §2.1 explains why a task reference is validated at `422` while an `owner`-scoped
  `source_id` is denied with the scope code, and states that creation authority does not imply
  readership of a team-scope run (THEMIS LOW-1 and LOW-2); the per-step exit is named (THEMIS LOW-3);
  and the `## Validation` range is current. No code, schema, route, or migration change.
- **Revision:** r15 (2026-12-10 UTC) - applies ZEUS adjudication `D-051` and the r14 APOLLO and
  THEMIS findings: the `## Validation` decision-record range is current (APOLLO F1 / THEMIS
  LOW-7); `D-050` no longer calls the Proposed ADR-008 an accepted ADR (APOLLO F2 / THEMIS LOW-6);
  the §2.1 obligation now names the change that must make it true (THEMIS LOW-1); cancellation
  states the predicate-before-no-op precedence (APOLLO F9 / THEMIS LOW-4), applies the per-class
  reachability predicate (THEMIS NIT-1), and documents the owner-not-`ACTIVE` lifecycle (THEMIS
  LOW-3); a task-bound reference resolves under the caller's visibility so creation confirms no
  out-of-scope existence (THEMIS LOW-5); a step runs under a timeout bounded by the remaining
  `deadline_at` (THEMIS LOW-8); the §3 attempts-exhausted row names `step_failed` (APOLLO F11);
  and §12's list row names the §11 per-class predicate (APOLLO F10 / THEMIS LOW-2). No code,
  schema, route, or migration change.
- **Revision:** r14 (2026-12-10 UTC) - applies ZEUS adjudication `D-050` and the r12/r13 THEMIS findings:
  `approval_rejected` is now in the §3 terminal `error_code` enumeration and the suspension arithmetic
  names all four `waiting_approval` exits (r12 MEDIUM / r13 F1); the §2.1 cross-ADR sentence becomes a
  checkable obligation (r12 LOW); §11 names cancellation as an owner-scoped entry point with the same
  `403`/`404` split and stops naming ADR-006 §8 for the `owner`-scoped case (r12 LOWs); the artifact
  enum cardinality, the approval-sweep finding label, and the `trigger` wording are corrected (r12/r13
  NITs). No code, schema, route, or migration change.
- **Revision (previous):** r13 (2026-12-10 UTC) - closes the r12 APOLLO gap **G1**: the `## Validation` narrative
  still said "each of the three `waiting_approval` exits", contradicting the four-exit statement in
  the same section and the §3 table and §8 sweep. It now says four and names approval
  rejection/invalidation in §8. No normative text changed from r12; no code, schema, route, or
  migration change.
- **Revision (previous):** r12 (2026-12-10 UTC) - applies the r10 THEMIS MEDIUMs **M-1** (cross-ADR series scope:
  §2.1 describes the current schema and requires the derivation to reconcile to ADR-007 §1's series
  `scope`/`team_id` when those land) and **M-2** (an approval that ends `rejected` or `invalidated`
  now has a named exit from `waiting_approval`), the r10 THEMIS LOWs **L-2** (owner-scoped list-path
  wording), **L-3** (the owner-scoped block reason) and **L-4** (denial layering), the r11 THEMIS
  LOWs **L1** (revision-record label) and **L2** (the r10 entry is described accurately), and nits
  **N1**/**N2**. One closed-enum value is added, `approval_rejected`. No code, schema, route, or
  migration change.
- **Revision (previous):** r11 (2026-12-10 UTC) - corrected one cross-reference inside the r10 entry
  (`§5/§12` -> `§11`, the section that actually states the squadron-scoped source lookup) and added a
  Validation paragraph for it; no normative text changed from r10, and the r10 entry is otherwise
  verbatim as first published. r11 closed the APOLLO gap on r10.
- **Revision (previous):** r10 (2026-12-10 UTC) - resolves the r9 THEMIS MEDIUMs and LOWs and the r9 APOLLO
  gap, applying ZEUS adjudication `D-049` (`ZEUS-2026-12-10-09`). **MEDIUMs:** §3 gains the missing
  `running -> failed (abandoned)` recovery row and the mid-step `approval_required` refusal row;
  §11 states one owner-scoped rule used by both the source check and the run read (list paths filter
  `owner_id` in SQL, a single-row read returns `403` `forbidden_ownership`, cross-squadron stays
  `404`), and §11 records the squadron-scoped source lookup that makes it implementable; the §1
  `scope_team_id` note names the per-type reference §2.1 defines; §12 records that run *execution*,
  not only scheduled creation, is blocked on Z-2; §5 binds idempotent replay to the owner and
  authorizes it like a fresh creation. **LOWs:** W6's "what changed" summary is process-level from
  step rows and content-level only from `output_json`; the mid-step refusal is scoped in §6; the
  `409 approval_required` action attempt is separated from the parked-run `approval_expired` exit;
  cancel-versus-last-step precedence is stated; D-047 §07a carries a supersession pointer; and the
  Validation/References sections cite `D-045`-`D-049`.

## Context

`docs/SQUADRON_PLATFORM_EXPANSION.md` §11 asks for durable, inspectable agentic workflows with
bounded retries, cancellation, and recovery. Nothing of that exists today:

- There is no workflow table, run record, runner, or `/api/workflows` route.
- `Permission.WORKFLOWS_READ` and `Permission.WORKFLOWS_MANAGE` exist in
  `domain/authorization/permissions.py`. `WORKFLOWS_READ` is part of the read-only set every role
  holds; `WORKFLOWS_MANAGE` is in `_ADMIN_ONLY` in `domain/authorization/policies.py`, so only
  `squadron_admin` holds it and ADR-004 §6 lists it as **never delegable**.
- `approvals:decide` exists in the permission catalog and is likewise never delegable. No code
  emits `approval_required` today; ADR-008 defines the approval record shape that would.
- `AGENTS.md` already fixes the surrounding invariants: naive-UTC datetimes, `today` resolved
  through the clock port (`application/ports/clock.py`), squadron scope as a data-access boundary,
  repositories that return domain entities and never commit, one transaction per multi-step
  workflow, and a versioned forward-only migration runner recorded in `schema_migrations`.

The decision is therefore not "should workflows exist" but "what exactly is persisted, what may
change it, and what may never happen without a human". The failure modes this ADR is written
against are concrete:

1. A retried step executes twice and creates duplicate work.
2. A cancelled run keeps executing and mutates state after the operator stopped it.
3. A process restart loses in-flight work and nobody can tell what happened.
4. A model-driven step quietly acquires authority it was never granted.
5. A run record becomes a second, drifting source of truth for task or approval state.

## Decision

### 1. Two tables: the current run and its step history

`workflow_runs` holds the **current** state of one execution. `workflow_run_steps` holds one row per
**step attempt**, appended, never rewritten. This is the ADR-007 pattern applied to workflows: a
mutable head plus append-only history, so a later revision can never reinterpret what happened.

`workflow_runs`:

| Column | Type | Notes |
|---|---|---|
| `id` | text PK | opaque id (`IdGenerator`) |
| `squadron_id` | text, not null | tenant key; every index leads with it |
| `scope_team_id` | text, null | for a `team`-scope type, the team its fixed `team` scope resolved to at creation, from the validated **resource reference** §2.1 states for the type (`team_id`, or the referenced `task_id`/`rule_id`) in `input_json` (never an authority grant); indexed `(squadron_id, scope_team_id)`; `null` for a `squadron`- or `owner`-scoped artifact (§2.1, §11) |
| `primary_task_id` | text, null | the single task a task-centric type is about; indexed `(squadron_id, primary_task_id)`. It is a **resource reference**, not an ADR-006 §8 filter key: the referenced task's own visibility policy is joined into the run-content filter in SQL (§11, `ZEUS-2026-12-10-05`) |
| `owner_id` | text, not null | "whose record" (ADR-005): the accountable human whose run this is — the manual creator, or, for a scheduled run, the recorded accountable operator. Satisfies the AGENTS.md `owner_id` invariant (`ZEUS-2026-12-10-04`) |
| `workflow_type` | text, not null | catalog key (§2) |
| `workflow_version` | integer, not null | catalog version at creation |
| `trigger` | text, not null | `manual` \| `scheduled` (`event` is outside the first-release enum, §12) |
| `status` | text, not null | §3 |
| `current_step_key` | text, null | set while `running` |
| `attempt_count` | integer, not null, default 0 | retries of the current step; reset to 0 when the run advances to the next step |
| `input_json` | text, not null | validated, minimized (§9) |
| `input_digest` | text, not null | SHA-256 of the canonical serialized input |
| `output_json` | text, null | the bounded, validated proposal/output the catalog declares; written once at the terminal transition; a proposal a human must review is retained in bounded, redacted form, never reduced to a digest (§9) |
| `idempotency_key` | text, null | unique per `(squadron_id, owner_id, idempotency_key)` — one run per key per owner, enforced by the unique index; the replay match compares the stored `workflow_type` and `input_digest`, and a replay is authorized like a fresh creation and returns only a run the caller may read (§5) |
| `deadline_at` | timestamp (naive UTC), **not null** | total wall-clock budget from creation (queue wait plus execution); set at creation from the catalog's `budget_seconds` and never null; extended on leaving `waiting_approval` by the parked interval (§3/§6) |
| `waiting_since` | timestamp (naive UTC), null | set on entering `waiting_approval`, cleared on leaving it; the parked interval is added to `deadline_at` on resume (§3) |
| `cancel_requested_at` | timestamp (naive UTC), null | set by cancel, never cleared |
| `started_at` / `finished_at` | timestamp (naive UTC), null | |
| `error_code` | text, null | the terminal reason code, closed enum: `deadline_exceeded` \| `approval_expired` \| `approval_rejected` \| `abandoned` \| `step_failed` \| `denied` \| `cancelled`; null while non-terminal. `approval_rejected` covers a gated approval that ends `rejected` or `invalidated` (r10 THEMIS M-2) |
| `last_error` | text, null | the bounded, redacted human-readable message that accompanies `error_code`; never a payload dump (§9) |
| `agent_id` / `agent_version` | text, null | the executing agent when ADR-008 delegation applies |
| `created_at` / `updated_at` | timestamp (naive UTC), not null | from the clock port |

`workflow_run_steps` (append-only; a step row's `status` is updated in place from `started` to its
terminal value — "never rewritten" means the row is never deleted, reinterpreted, or repurposed):

| Column | Notes |
|---|---|
| `id`, `squadron_id`, `run_id` | `run_id` references `workflow_runs.id`; no cascade delete |
| `owner_id` | text, not null — the parent run's `owner_id`, copied at append in the same transaction, so this squadron-scoped table satisfies the AGENTS.md `owner_id` invariant without a join (`ZEUS-2026-12-10-04`) |
| `step_key`, `step_index` | catalog step identity and order |
| `attempt` | 1-based |
| `invokes` | the application use case the step calls, e.g. `task_service.list_tasks` |
| `tool_name` / `tool_version` | set only when the step is an agent tool call; `null` for a direct use case |
| `arguments_digest` | SHA-256 of the validated tool arguments; the arguments themselves are not stored |
| `status` | `started` \| `succeeded` \| `failed` \| `skipped` \| `cancelled` |
| `started_at` / `finished_at` | naive UTC, clock port |
| `error_code` / `error_message` | bounded; never a payload dump |
| `output_digest` | SHA-256 of the step output; the output itself is not stored by default |

Indexes lead with the tenant key (AGENTS.md): `(squadron_id, run_id, step_index)` for a run's steps
and `(squadron_id, status)` for the retry/sweep reads.

No `workflow_definitions` table: the catalog is code (§2). A definition row would be a second
source of truth that can drift from the executable version, and the spec explicitly defers a
workflow designer.

### 2. Workflow catalog in code, closed set

A workflow type is a code-owned catalog entry: `key`, `version`, `steps` (ordered `step_key`s, each
carrying its own `max_attempts`, default 3, and `timeout_seconds`, default 60, always clamped to the
run's remaining `deadline_at`), `trigger_kinds`, `risk` (`read_only` |
`proposes_writes`), `scope` (a fixed code-owned value, §2.1), `approval_required` (a type-level
bool) plus `approval_step_key` naming the single step it gates, `budget_seconds` (the total
wall-clock budget written to `deadline_at`, §1/§6), a typed input schema, and an
`output_schema` for the run's terminal `output_json`. `approval_required` is a property of the type,
not of an individual step: a step is gated only because its type names it in `approval_step_key`
(§3, §4). There is no user-defined workflow, no arbitrary step list, and no generic CRUD surface. A
workflow type is added by a code change, reviewed like any other behavior change.

`risk` is a fixed two-value enum (ZEUS-2026-12-10-03):

- `read_only` — the run reads through read-only use cases and produces no domain write.
- `proposes_writes` — the run produces **a proposal a human applies**; the run itself never writes
  domain state. The human applies the change through the normal use case, exactly as
  `POST /api/jev/proposals` already behaves.

`proposes_writes` is **not** a marker for a type that writes: a type that would write domain state
is **not in the catalog**. There is no third value and no "writes directly" variant.

The first catalog is exactly the spec's §11 list. Six of the seven types produce an artifact a human
applies, so they are `proposes_writes` under the definition above; only `readiness_attention_scan`
merely reports facts and is `read_only`. No first-release type writes domain state inside a step, so
none needs the pre-execution gate (`approval_required` = no for every type); the proposals are gated
through ADR-008 (§4, moment 2).

| Type | Inputs | Outputs | Risk | Scope | Artifact | Approval |
|---|---|---|---|---|---|---|
| `daily_briefing_preparation` | `local_date` | briefing draft (proposal) | `proposes_writes` | `squadron` | `squadron` aggregate | no |
| `task_capture_classification` | `source_kind` (`email`\|`calendar`), `source_id` | proposed task fields (proposal) | `proposes_writes` | `owner` | `owner`-scoped | no |
| `recurring_responsibility_preparation` | `rule_id`, `local_date` | prepared occurrence proposal | `proposes_writes` | `team` | `team` aggregate | no |
| `deadline_follow_up_draft` | `task_id` | draft message body (proposal, unsent) | `proposes_writes` | `squadron` | `task`-bound | no |
| `task_owner_recommendation` | `task_id` | ranked owner candidates with reasons | `proposes_writes` | `team` | `task`-bound | no |
| `duty_turnover_package` | `team_id`, `local_date` | turnover draft (proposal) | `proposes_writes` | `team` | `team` aggregate | no |
| `readiness_attention_scan` | `local_date` | attention items with source facts | `read_only` | `squadron` | `squadron` aggregate | no |

**`artifact` is a closed, code-owned enum with three values — `task`, `aggregate`, and `owner`, where
`aggregate` is one value qualified by its fixed scope (`squadron` or `team`)** (`ZEUS-2026-12-10-06`,
`ZEUS-2026-12-10-07a`, §11):
`task`-bound — the artifact is about exactly one task, recorded as `primary_task_id`, and is read
under that task's own ADR-006 §8 policy; `squadron`/`team` **aggregate** — the artifact is
composed from facts of exactly one task scope class, and is read by exactly the principals who
can see that class; or `owner`-scoped — the artifact is composed only from the run owner's own
`owner_id`-scoped resources and is read only by that owner. An aggregate artifact may never
contain a personal- or shared-scope fact, and a type that cannot be composed from exact-scope
facts alone is not admitted.

**The admission rule applies to every fact a type reads, not only to tasks
(`ZEUS-2026-12-10-07a`).** A mailbox or calendar source is an `owner_id`-scoped personal
resource, not a task, so a type that reads one can never be an aggregate. That is why
`task_capture_classification` is the single `owner`-scoped type (§2.1) and not a `squadron`
aggregate: a personal source fact must not reach a squadron-readable artifact. There is no
fourth value and no "readable by everyone in the squadron" variant.

Each type's ordered steps are fixed by the catalog; every step is a read-only use case or a proposal
build, and each carries its own `max_attempts` (default 3, §6):

| Type | Steps (in order) |
|---|---|
| `daily_briefing_preparation` | `collect_squadron_facts` → `compose_briefing` |
| `task_capture_classification` | `read_source` → `classify_source` → `compose_proposal` |
| `recurring_responsibility_preparation` | `read_rule` → `compose_occurrence` |
| `deadline_follow_up_draft` | `read_task` → `compose_draft` |
| `task_owner_recommendation` | `read_task` → `rank_candidates` |
| `duty_turnover_package` | `collect_team_facts` → `compose_turnover` |
| `readiness_attention_scan` | `collect_squadron_facts` → `compose_attention_items` |

### 2.1 Fixed per-type scope (ZEUS-2026-12-10-01)

Each catalog type declares a fixed, code-owned `scope`. The `scope` column above is the complete
set; the scope **kind** is a property of the type, never of a run. **`scope` is removed from run
input entirely** — a run cannot declare, narrow, or widen it, and `POST /api/workflows/runs` rejects
any `scope` field. Whatever execution principal is ultimately authorized (see §10, whose principal
class is blocked on Z-2), its read boundary is built from that constant, the installation's single
squadron (ADR-003), and — for a `team`-scope type only — the validated team *value* described
below. No other run field can narrow or widen it, and no run field can change the scope *kind*.

**How `scope_team_id` is resolved, per type (r7 MEDIUM; completed in r8 by
`ZEUS-2026-12-10-07b`).** The fixed scope *kind* is never derived from run data; the team *value*
for a `team`-scope type is. Every `team`-scope type resolves it from a **resource reference** in
its typed input, and the derivation is stated per type so an implementer never has to invent one:

| Type | Reference | Team value |
|---|---|---|
| `duty_turnover_package` | `team_id` input | that team, validated to exist in the single squadron |
| `task_owner_recommendation` | `task_id` input (`primary_task_id`) | the referenced task's `team_id`; the task's `scope` must be `team` |
| `recurring_responsibility_preparation` | `rule_id` input | the `team_id` of the series' most recent occurrence task; that occurrence's `scope` must be `team` |

In the **current** schema a recurrence rule carries no team of its own (`RecurrenceRuleRow` has no
`team_id` or `scope`); scope lives on the occurrence `TaskRow`, which the ADR-007 snapshot fixes per
occurrence. ADR-007 §1 (Accepted) specifies that the series definition gains its own `scope` and
`team_id`, and §2 has every occurrence inherit the series' scope at generation; those series fields
are **not yet implemented**. The derivation therefore reads the latest occurrence today, and a series
whose latest occurrence is `personal` or `shared` is rejected rather than promoted to a team
aggregate. **When ADR-007 §1 lands, the derivation reads the series' own `scope`/`team_id`**, not
the latest occurrence: a series narrowing "keeps existing occurrences as they were", so the latest
occurrence's scope can differ from the series' current scope, and the series' value is the one the
run must be scoped to. **Obligation (r10 THEMIS M-1, r15 THEMIS LOW-1):** the change that
implements ADR-007 §1's series `scope`/`team_id` fields must change this derivation to read them in
that same change; until then it reads the latest occurrence. That is the checkable condition, and it keeps the two ADRs from disagreeing at run
time. Every reference must
resolve inside the installation's single squadron; the resolved value is a **read predicate**,
never an authority grant. Holding `workflows:manage` is what authorizes creation; the resolved
team only narrows what the artifact may contain and who may read it (§11). A reference that does
not resolve, or whose scope is not `team`, is a `422`, not an empty artifact. A `task_id`
reference is resolved under the caller's own ADR-006 §8 visibility (r15 THEMIS LOW-5): a task
that does not exist and a task the caller cannot see both return the same `422`, so creation
never confirms an out-of-scope task's existence. A `task_id` reference must also resolve to a task
whose own scope is `shared`, `team`, or `squadron`: a `personal`-scope task is rejected at creation
with the same uniform `422` (`r17` THEMIS MEDIUM-1), because no first-release type may read
personal-scope task data and the §10 execution principal has no owner relationship to satisfy that
task's policy. That rejection is what keeps §7's `forbidden_scope` correct for every task-bound row.
A `task_id` reference is a *scope selector*, so it is
validated rather than authorized, and `422` is a validation outcome — not one of the §12 stable
denial codes. The `owner`-scoped type's `source_id` below diverges deliberately: it names the subject
of the run rather than a scope, so it is denied with the class's scope code instead of being
validated away (`r16` THEMIS LOW-1). For the team-scope `task_owner_recommendation`, creation
authority does not imply readership: the run's read predicate is the §11 conjunction of the resolved
team and the task policy, so a creator whose own visibility reaches the task but whose team does not
match the resolved `scope_team_id` may not read the run it created (`r16` THEMIS LOW-2).
`scope_team_id` is
`null` for a `squadron`- and an `owner`-scoped artifact.

**The single `owner`-scoped type (`ZEUS-2026-12-10-07a`).** `task_capture_classification` reads a
mailbox or calendar source, and `email_sources` and `calendar_events` are `owner_id`-scoped
personal resources. Its `source_id` must therefore name a source whose `owner_id` is the run's own
`owner_id`; a source owned by another user in the same squadron is a personal-scope denial and
returns `403` `forbidden_ownership` (ADR-005 §2, ADR-006 §4), while a source id in another
squadron returns `404` and never confirms existence — the same mechanism §11 states. The
run's content is readable only by that owner (§11), so no aggregate is formed and no other member
can read the derived fields. `scope_team_id` is `null` and `primary_task_id` is `null`.

No first-release type reads personal-scope *task* data, and no type declares a `personal` task
scope; the creation check above enforces it, since a `task_id` naming a `personal`-scope task is a
`422` (`r17` THEMIS MEDIUM-1). The single `owner`-scoped type reads the owner's own personal resources
and never another
user's. A type that needed personal-scope task data would require an explicit ADR-008 delegation,
which no first-release type uses. This keeps least privilege structural: a
read-only capability bound to its type's own fixed scope cannot be widened by any run field.

**Task-centric types are capped by the referenced task's own policy.** Two catalog types take a
`task_id` input and record it as `primary_task_id`: `deadline_follow_up_draft` (fixed scope
`squadron`) and `task_owner_recommendation` (fixed scope `team`). For these, the fixed `scope` is a
**ceiling only**. The run's content visibility is further bounded by the referenced task's full
ADR-006 §8 policy, joined in SQL (§11). A `squadron`-scope type therefore cannot expose a team- or
share-scoped task's draft, and the `team`-scope type cannot expose a task the team cannot see. The
fixed scope never widens the referenced task's visibility (`ZEUS-2026-12-10-05`).

An unknown `workflow_type` is a `422`; a known type at an older `workflow_version` may finish, but
new runs always use the catalog's current version.

### 3. State machine

States: `queued`, `running`, `waiting_approval`, `succeeded`, `failed`, `cancelled`.
Terminal states are `succeeded`, `failed`, `cancelled`.

| From | Event | To | Guard |
|---|---|---|---|
| `queued` | claim | `running` | status still `queued`; `deadline_at` not passed |
| `queued` | cancel | `cancelled` | `cancel_requested_at` set |
| `queued` | deadline passed | `failed` | `deadline_exceeded` |
| `running` | step succeeded, last step | `succeeded` | all steps `succeeded`/`skipped` |
| `running` | step succeeded, more steps | `running` | next step claimed |
| `running` | gated step reached | `waiting_approval` | the type sets `approval_required` and this step is its `approval_step_key` |
| `running` | step failed, attempts left | `running` | `attempt_count < max_attempts`; transient error |
| `running` | step failed, attempts exhausted | `failed` | `step_failed`; transient error (r15 APOLLO F11) |
| `running` | step denied | `failed` | `denied` for a `forbidden*` denial; `step_failed` for a validation error |
| `running` | step refused (`approval_required` discovered mid-step) | `failed` | `denied`; a consequential action found with no prior approval is a refusal, not a wait (§4) |
| `running` | recovery lease expired (heartbeat stale past the lease) | `failed` | `abandoned`, driven by the recovery pass (§8) |
| `running` | cancel observed at a step boundary | `cancelled` | `cancel_requested_at` set |
| `running` | deadline passed | `failed` | `deadline_exceeded` |
| `waiting_approval` | valid approval | `running` | moment-1 binding holds: `run_id`, `step_key`, `parameters_hash` (the gated step's action parameters), `input_digest`, `agent_id`, `agent_version` (§4) |
| `waiting_approval` | approval expired | `failed` | `approval_expired`, driven by the approval sweep (§8) |
| `waiting_approval` | approval ended `rejected` or `invalidated` | `failed` | `approval_rejected`, driven by the approval sweep (§8) |
| `waiting_approval` | cancel | `cancelled` | `cancel_requested_at` set; the cancel route moves a parked run directly (§7) |

Rules:

- A terminal run is immutable except for the `finished_at`/`updated_at` written at the transition. No
  terminal row is reopened; a re-run creates a new run.
- `cancelled` is closed but is not success. It is excluded from success metrics and is never retried
  automatically.
- `waiting_approval` is durable: it is a persisted status, not an in-memory wait. A run holds a worker
  slot only while a step executes, so it can wait for approval across a restart. A restart does not
  move it, does not mark it `abandoned`, and does not re-execute its step.
- `waiting_approval` is left only by a valid approval (→ `running`, re-entering the same step),
  cancellation (→ `cancelled`), approval expiry (→ `failed`, `approval_expired`), or an approval that
  ends `rejected`/`invalidated` (→ `failed`, `approval_rejected`). Each exit has a
  named driver, because a parked run holds no worker (§7, §8): the cancel route moves a parked run
  directly, and a bounded approval sweep fails one whose ADR-008 approval has **expired or is
  missing**, or has ended **`rejected`/`invalidated`**. Entry into `waiting_approval` is atomic
  with creation of the ADR-008 approval request (one transaction, §4/§8), so a run cannot be
  parked without a corresponding approval; if the approval is nonetheless absent at sweep time —
  never created by an earlier bug, or purged under ADR-011 retention — the run fails as
  `approval_expired` rather than parking forever, and one whose approval was decided against it
  fails as `approval_rejected` (r10 THEMIS M-2). A parked run is **never** failed by
  `deadline_at`, which is suspended while the run waits on a human (T6). **Suspension is recorded,
  not implied (r7 MEDIUM):** entering `waiting_approval` sets `waiting_since` from the clock port;
  leaving it (approval, cancel, expiry, or rejection/invalidation) adds `max(0, now - waiting_since)` to `deadline_at` and
  clears `waiting_since` in the same guarded update, so the remaining budget is exactly the
  pre-park budget. The clamp makes a backward clock step extend nothing instead of shortening the
  budget (`ZEUS-2026-12-10-07e`). A run whose `waiting_since` is set is never evaluated against
  `deadline_at`; the arithmetic is a pure function of three clock-port reads and is unit-testable
  without sleeping. Approval expiry is ADR-008's rule; ADR-010 adds no second expiry clock.
- Every state is reachable from `queued` **in the full state machine including ADR-008-gated types**,
  and every terminal state is absorbing. In the first release no type sets `approval_required`, so
  `waiting_approval` is unreachable until an ADR-008-gated type lands (§2, §4); that is a deliberate
  consequence of the closed gate, not a dead state. There is no `succeeded → running` and no
  `failed → running` transition; a retry is a new run.
- A terminal transition always writes `error_code` for a non-success terminal state
  (`deadline_exceeded`, `approval_expired`, `approval_rejected`, `abandoned`, `step_failed`,
  `denied`, `cancelled`)
  together with its bounded `last_error` message, in the same guarded update that sets the status.
  `cancelled` is a non-success terminal state and therefore carries `error_code = cancelled`
  (`ZEUS-2026-12-10-07c`). `error_code` stays null for `succeeded` and for a non-terminal run. The step table keeps its own
  `error_code`/`error_message` for the failing attempt; the run-level `error_code` is the single
  reason the run stopped, so a reader never has to infer it from the last step.
- A step named by its type's `approval_step_key` (the type sets `approval_required`) moves the run
  to `waiting_approval` before it executes; it
  never reaches a denial edge for approval. That denial applies only to a consequential action
  discovered mid-step with no prior approval, which is a genuine refusal, not a request to wait.
- Transitions are guarded in the repository by a conditional update on `(id, squadron_id, status)` so
  two workers cannot both move the same run. A lost guard raises a domain conflict, never a silent
  overwrite.

### 4. Approval binding

There are **two distinct gated moments**, and they use different mechanisms (T2,
ZEUS-2026-12-10-03):

1. **Pre-execution gate (`waiting_approval`).** Used **only** for a catalog type whose gated step
   (its `approval_step_key`) performs a consequential action before producing a result. The run parks in
   `waiting_approval` before that step executes. No first-release type needs this (§2), so the path
   is specified but unexercised.
2. **Proposal gate (ADR-008 draft → human approves → human applies).** When a run *produces a
   proposal* in `output_json`, approval of that proposal is ADR-008's ordinary draft/apply path over
   `output_json`. It does **not** use `waiting_approval` and adds **no second approval store**: the
   run has already reached `succeeded`, and the human decision is an ADR-008 approval record that
   references the `run_id` and the proposal digest. R-WF-02's approvals linkage is satisfied this
   way.

A run whose catalog entry sets `approval_required` (moment 1), or whose step is consequential under
ADR-004 §6, cannot execute that step until a valid approval exists.

- **Each moment has its own binding, stated explicitly (M2).**
  - *Moment 1 (pre-execution)* binds the exact action about to run, not merely the run's input.
    ADR-008 §7 defines `parameters_hash` as the SHA-256 of the action's canonical **parameters**, so
    the moment-1 approval record carries `parameters_hash` over the gated step's own action
    parameters. It additionally carries `run_id` (recorded in ADR-008's `proposed_by` for an agent
    proposal, not one of ADR-008 §7's invalidation conditions), `step_key`, `input_digest` (the run
    input digest), `agent_id`, and `agent_version`. Changing any of these — the step's parameters,
    the run input, the step, or the agent identity/version — invalidates the approval. ADR-008 §7
    as proposed in PR #217 defines none of `step_key`, `input_digest`, or `proposal_digest`, so **these three
    fields are required ADR-008 amendments** (see the cross-document condition below); until ADR-008
    is amended and accepted, this six-field set is ADR-010's minimum binding, and changing it is a
    change to this ADR.
  - *Moment 2 (proposal)* binds the produced output: the ADR-008 approval references `(run_id,
    proposal_digest)`, where `proposal_digest` is the SHA-256 of the canonical `output_json`.
    Without it an approved proposal could be swapped for different output before apply. This is a
    second, deliberately different binding over a different artifact, not a competing scheme over
    the same one.
- **Cross-document condition (M2, ADR-008).** Two changes to ADR-008 §7 are required before either
  ADR is accepted, and ADR-010 does not silently override ADR-008:
  1. **Binding fields.** ADR-008 §7 must add `step_key`, `input_digest`, and `proposal_digest` to its
     `Approval` record so the two moment bindings above have fields to bind. ADR-008 §7 currently
     defines `parameters_hash` but none of these three; an implementer must not assume ADR-008
     already supplies the binding.
  2. **Separation of duty.** ADR-008 §7 permits the delegating human to approve a proposal their own
     delegation produced, barring only the proposing agent. ADR-010 is stricter for moment 1:
     initiator and approver must differ when a delegated agent produced the proposal.
- Deciding an approval requires the human permission `approvals:decide`. That permission is never
  conferred by a duty position and never delegated (ADR-004 §6, ADR-008), so **no agent can decide
  an approval** — including an approval for its own run.
- The initiator and the approver must be different principals when the proposal was produced by an
  agent acting under a delegation.
- Missing, expired, or mismatched approval yields `409 approval_required`; it never degrades into
  "proceed". **Layering (r10 THEMIS L-4):** `409 approval_required` is the denial code for an *action
  attempt* that lacks a valid bound approval; `denied`, `approval_expired` and `approval_rejected` are
  run-level `error_code`s written on the run row. The two layers never substitute for each other.
- `deadline_at` does not apply to `waiting_approval` (T6). Approval expiry is ADR-008's rule; when
  the runner observes an expired approval for a parked run it moves that run to `failed` with
  `approval_expired` (§3). A run that is waiting on a human is never failed merely because the
  execution deadline passed.
- A valid approval is consumed by the runner, which moves the run from `waiting_approval` back to
  `running` at the same step. The decision itself arrives through ADR-008's approval use case; this
  ADR adds no approve route and no second approval store.
- Approval and execution are separate operations. The approval record is ADR-008's record (a human
  decision bound to a proposal), not a column added here; `workflow_runs` stores only the waiting
  status. ADR-008 is Proposed, so the approval-gated path is specified and durable here but
  unexercised in the first slice: no first-release catalog type sets `approval_required`, and the
  runner refuses to register one until ADR-008 is accepted and the approval record exists. The gate
  therefore stays closed by construction rather than by a flag someone can flip.

### 5. Idempotency

- A run created with an `Idempotency-Key` header is identified by
  `(squadron_id, owner_id, idempotency_key)`: one run per key per owner in the squadron, enforced by a
  unique index, so two concurrent requests with the same key cannot both insert (`r17` THEMIS LOW-5).
  The replay match compares the stored run's `workflow_type` and `input_digest`: the same key with the
  same type and the same digest returns the existing run (`200`), and the same key with a different
  type or a different digest is `409` — a key reused for different work is a caller bug, never a
  second run. The type is compared because two catalog types share an input shape (`r16` THEMIS
  MEDIUM-3): `daily_briefing_preparation` and `readiness_attention_scan` both take `local_date`, and
  `deadline_follow_up_draft` and `task_owner_recommendation` both take `task_id`, so key plus digest
  alone could hand a caller a run of the wrong type. `workflow_version` is deliberately **not** part
  of the match (`r17` THEMIS LOW-4): the client does not choose it, so a retry of the same request
  after a catalog bump returns the stored run unchanged, which is what idempotency means; a caller
  that wants the new version sends a new key. **A replay is authorized exactly like a fresh creation
  (`ZEUS-2026-12-10-09c`):** the `workflows:manage` check and the type's source-ownership check
  (§2.1) run *before* the idempotency lookup, and the returned run is still filtered by the §11 read
  predicate, so a replay can never hand a caller a run it could not have created or read. A creator
  who cannot read the stored run — the team-scope case §2.1 names — therefore receives the class
  denial, not `200` (`r17` THEMIS LOW-6).
- Step execution is idempotent because a step never mutates domain state: every step calls a
  **read-only** application use case or produces a proposal into `output_json`. No step calls a
  mutating use case (task completion, recurrence successor creation, capture, and the like) — a type
  that would write domain state is not in the catalog (§2). Retrying a step therefore repeats a
  side-effect-free read or proposal build, never a domain write.
- A step that is retried inside a live run is recorded as a new attempt row, so the history shows
  both attempts even when the second one is a no-op. Recovery after a crash is not a retry (§8).

### 6. Bounded retries

- `max_attempts` per step is catalog-owned (default 3), with a bounded exponential backoff
  (base 2 s, cap 30 s) and a jitter-free deterministic schedule so tests are reproducible.
- Retries are only for transient failures. A domain denial (`forbidden*`, validation error) is
  terminal for that step: it marks the run `failed` and is not retried. `approval_required` is not a
  denial outcome for the type's declared gated step; §4 moves that run to `waiting_approval`
  instead. A consequential action discovered mid-step with no prior approval is a genuine refusal and
  follows the §3 `step refused` row (`error_code = denied`).
- `attempt_count` and the step rows are the retry history; there is no separate retry table.
  `attempt_count` resets to 0 when the run advances to the next step, so it counts attempts of the
  current step only.
- Retries never outlive `deadline_at` while the run is executing. A `running` run whose deadline
  passed is failed with `deadline_exceeded`, not silently abandoned. `deadline_at` is the run's total
  budget measured from creation (queue wait plus execution); it is suspended, not consumed, while the
  run sits in `waiting_approval` (T6, §3/§4).

### 7. Cancellation

- `POST /api/workflows/runs/{id}/cancel` sets `cancel_requested_at` and, when the run is `queued` or
  parked in `waiting_approval` (neither has a worker), moves it straight to `cancelled` through the
  guarded conditional update of §3. `cancel_requested_at` is never cleared.
- Cancelling an `owner`-scoped run applies the same personal-scope predicate as reading it (§11):
  a `workflows:manage` holder that cannot read another owner's run cannot cancel it either — `403
  forbidden_ownership` in-squadron, `404` across squadrons.
- A running step is not aborted mid-transaction. The runner checks the flag at every step boundary
  and after every awaited wait; a step that already started completes or fails, then the run becomes
  `cancelled` without executing the next step. **Each step executes under a timeout bounded by the
  run's remaining `deadline_at` (r15 THEMIS LOW-8).** Because the §8 heartbeat keeps `updated_at`
  fresh, the recovery lease cannot rescue a hung step, so the bound is what makes "every
  non-terminal state has an exit" independent of a well-behaved step: each step's catalog
  `timeout_seconds` is clamped to the remaining `deadline_at`, and an overrun is a step failure that
  follows the §3 retry rule — retry while attempts remain, then `step_failed` — while a step whose
  timeout is the remaining budget itself ends the run `deadline_exceeded` (`r16` THEMIS LOW-3, made
  checkable in `r17` per THEMIS LOW-1). The timeout is derived from the remaining `deadline_at`, so
  no step can run past it.
- Cancellation never rolls back a step that already committed. Reporting therefore always describes
  what happened, not what was intended.
- **The visibility predicate is evaluated before the no-op (r15 THEMIS LOW-4).** For a run the
  caller may reach, cancelling a terminal run is a no-op returning the run unchanged (`200`),
  consistent with the idempotent-completion convention. An unreachable terminal run still returns
  `403` in-squadron carrying the class's stable code — `forbidden_ownership` for the `owner`-scoped
  row, `forbidden_scope` for a `team`-scope, `squadron`-scope, or task-bound row (ADR-004 §4,
  ADR-006 §4) — or `404` across squadrons, so the `200` never confirms a row the caller cannot read
  (`r16` THEMIS MEDIUM-1; the `squadron` aggregate named in `r17` per THEMIS LOW-3).
- **The reachability predicate applies to every class (r15 THEMIS NIT-1), inside ADR-004 §4's
  order (`r16` THEMIS MEDIUM-2).** Cancellation evaluates the same per-class predicate §11 defines
  for a read of that class — ADR-006 §8 for task-bound content, `scope_team_id` in the principal's
  team ids for a `team` artifact, `squadron_id` for a `squadron` aggregate (already implied by
  `workflows:manage`, named for completeness — `r17` THEMIS LOW-3), `owner_id = principal` for the
  `owner`-scoped type — in the fixed order
  `ACTIVE` membership, then `workflows:manage`, then that predicate, then the terminal no-op.
  `workflows:manage` decides *whether* a cancel is allowed; it never widens *which rows* the caller
  can reach, and a caller without it learns nothing about row reachability before the permission
  gate denies.
- **A run whose accountable owner is no longer `ACTIVE` (r15 THEMIS LOW-3).** An `owner`-scoped run
  is reachable only by its own owner, and only while that owner's membership is `ACTIVE`
  (`AGENTS.md`: only `ACTIVE` authorizes). When the owner is suspended or removed, no `ACTIVE`
  principal can read or cancel the run, and no role widens that predicate. That is deliberate
  fail-closed behaviour, not a stuck run: the run still reaches a terminal state with no human
  actor — a `queued` run fails `deadline_exceeded`, a `running` run whose worker is dead fails
  `abandoned` on the recovery pass (`r17` THEMIS NIT-4), and a `waiting_approval` run fails
  `approval_expired` or `approval_rejected` in the approval sweep (§8) — and the membership
  transition raises the `reassignment_required` attention item `AGENTS.md` requires. A `succeeded`
  run's `output_json` is then unreadable by every `ACTIVE` principal until the owner is reactivated:
  there is no run reassignment path (`owner_id` is immutable and §12 adds no route), so the attention
  item is informational for a run and the read disposition is recorded as W10 rather than invented
  here (`r17` THEMIS LOW-2). A metadata-only admin cancel is deliberately **not** added
  in the first release: it would be a new authorization path, so it is recorded as open question
  W9 for the owner rather than assumed here.
- **Precedence with the last step (r10 LOW).** A cancel observed at a step boundary before the final
  step's success yields `cancelled`. A run whose last step has already succeeded is `succeeded` even
  when `cancel_requested_at` is set: cancellation stops the next step, and there is no next step to
  stop.

### 8. Recovery

- A run left `running` by a process exit is not guessed at. On startup, a bounded recovery pass
  moves `running` runs whose `updated_at` heartbeat is older than a fixed lease (default 5 minutes)
  to `failed` with `error_code = abandoned`, keeping every step row. The runner refreshes
  `updated_at` while a long step is in flight, so a live run is not mistaken for an abandoned one.
- The same pass fails a `queued` run whose `deadline_at` has passed with `deadline_exceeded`, so a
  run that was never claimed cannot linger indefinitely.
- The recovery pass touches `running` and aged `queued` runs only. A `waiting_approval` run is never
  abandoned: it is waiting on a human, not on a dead worker, and it must survive any number of
  restarts.
- **A separate, bounded approval-expiry sweep drives the parked-run expiry and rejection exits (r6 THEMIS M4).** On the same
  startup-plus-interval schedule as the recovery pass but as a distinct pass, the runner scans
  `waiting_approval` runs whose ADR-008 approval has **expired or is missing** and moves each to
  `failed` with `approval_expired`, and those whose approval ended **`rejected` or `invalidated`** and
  moves each to `failed` with `approval_rejected` (r10 THEMIS M-2). A decided-against approval is
  neither expired nor missing, so without this the parked-run guarantee below would have a hole. A
  "missing" approval — one never created, or purged under ADR-011 retention — is treated exactly
  like an expired one, so a parked run can never become permanently stuck. The transition into
  `waiting_approval` is atomic with creation of the ADR-008 approval request (one transaction,
  §3/§4), so the missing case is a defence against an earlier fault or a purge, not an expected
  state. The sweep never abandons a run for age alone and never touches a run whose approval is
  still valid. With the cancel route (§7) this gives every `waiting_approval` exit a named actor
  even though the run holds no worker.
- Recovery never resumes a step automatically: resuming could double-execute a side effect whose
  commit status is unknown. The operator re-runs deliberately, which creates a new run.
- Recovery is bounded (a page of runs per pass), logged, and never blocks API readiness.

### 9. Payload minimization

- `input_json` holds only the validated fields the catalog declares. Unknown keys are rejected, not
  stored.
- Sensitive values (a message body, a note body) are stored as a digest plus a source reference
  (`email_sources.id`, `calendar_events.id`), never as text. A digest is not declassification: a
  hash of a restricted field stays restricted (ADR-013).
- Step outputs are not stored by default; only `output_digest` is. `input_json` is the **immutable
  creation input only**: it is digest-bound and drives idempotency and the approval hash, and a later
  step never writes an intermediate output into it (T1, ZEUS-2026-12-10-03). A type whose later step
  needs an earlier output either re-reads its declared source or is **not admitted** to the catalog.
- The run's final produced proposal/output is stored in `workflow_runs.output_json`, bounded and
  validated against the catalog's declared `output_schema`. This is what makes R-WF-02's "proposed
  actions" and "outputs" durably inspectable from the run record; intermediate step outputs stay
  digest-only. Minimization is applied per field, not to the whole document: a **sensitive source
  payload** (a mailbox message body, a note body) is stored as a digest plus a source reference,
  while **the proposal a human must review** (for example `deadline_follow_up_draft`'s unsent draft
  body) is retained in bounded, redacted form. Reducing a proposal to a digest would make it
  uninspectable and defeat R-WF-02 and the human-apply workflow.
- `error_message` is a bounded, redacted string; a provider or driver exception text is not stored
  verbatim.

### 10. One runner, in-process, single-writer

- One `WorkflowRunner` per process, started from the application lifespan (`backend/app/main.py`),
  following the existing startup-task pattern.
- The runner claims a run with a conditional status update (§3), so a second process cannot execute
  the same run even if one is started by mistake. There is no distributed queue, no broker, and no
  new infrastructure.
- A run executes its steps sequentially in one asyncio task. Concurrency is capped by a fixed
  semaphore (default 4) so a burst cannot starve request handling.
- The runner holds no authority of its own. Each step calls the same use case the API calls, and
  every authorization decision is re-evaluated server-side on the trusted actor context of that
  call. The runner never constructs a principal from run data.

#### Execution principal for non-request-initiated runs

> **BLOCKED on owner decision ZEUS-2026-12-10-02 (Z-2), issue #12.** The principal class below
> requires a bounded `system` principal kind in ADR-004. ADR-004 has no such class, and ZEUS may not
> create one or amend accepted governance. The text is retained as the **recommended design
> (option O-1)**, not as a decision; §12's scheduler sentence depends on it. Nothing here authorizes
> implementation until the owner answers Z-2.

- A background or scheduled step has no live request, so the runner executes it under a dedicated
  `WorkflowSystemPrincipal` built once by the composition root at startup — the same single place
  request principals are resolved — not per run and not from `owner_id`. It has kind
  `system`, holds no role and no human permission, and its capability set is fixed at construction
  to the catalog's `read_only` and proposal-producing use cases. It can never invoke a mutating use
  case, so a model-driven step cannot acquire write authority.
- `owner_id` is an accountability record only. The runner never impersonates the
  owner and never inherits the owner's permissions, which keeps agent steps inside ADR-004
  ("agents hold no roles") and spec §10 ("agent permission is not automatically equivalent to the
  initiating user's permission").
- **Fixed per-type scope — decided (ZEUS-2026-12-10-01).** Whatever execution principal the owner
  authorizes under Z-2, its read boundary is built once from the installation's single squadron
  (ADR-003), the catalog type's fixed `scope` constant, and — for a `team`-scope type — the team
  value derived from the validated `input_json` **resource reference** (§2.1). The scope *kind*
  is never run input and no run field can widen it; only the team *value* is resolved from a
  reference, and it can only narrow the read. The scope is a data-access boundary, not an
  authority grant: it can only narrow what the fixed read-only capability may read. No
  first-release type reads personal-scope *task* data.
- **This decision does not create the principal.** Z-1 fixes the scope rule; it does not resolve
  whether a `system` principal class exists at all. The construction site of the `ScopeCriteria`
  cannot be finalised until Z-2 is answered, because it is the principal (Z-2) that owns it. This is
  why the execution-principal text above stays blocked.

### 11. Persistence and schema evolution

- `WorkflowRunRepository` and `WorkflowRunStepRepository` are structural protocols returning domain
  entities. Reads take application-owned criteria built once from the resolved principal, and are
  filtered by `squadron_id` in SQL — never post-fetch.
- **Run content follows task visibility, and the filter is SQL-expressible (T3, M3,
  ZEUS-2026-12-10-03, ZEUS-2026-12-10-05).** `input_json` and `output_json` describe tasks — or, for
  the single `owner`-scoped type, the owner's own captured sources — so a read of run content is
  returned only through the **same one-pure-policy, SQL-filtered mechanism** as every other task read
  path (ADR-006 §8 for task-bound content; the `owner_id = principal` predicate for the `owner`-scoped
  type).
  Squadron filtering in SQL is necessary but not sufficient: a `read_only` member must not read
  run content describing tasks outside its visibility. The **list** paths build the criteria once from
  the resolved principal and apply the one pure policy in the SQL `WHERE`; nothing is filtered in Python
  after fetch. The **single-row** paths (detail and cancel) apply the `squadron_id` predicate in SQL
  and then evaluate that same one pure policy on the returned row, so an in-squadron scope denial is a
  `403` carrying the class's stable code and an absent row is a `404` (`r17` THEMIS MEDIUM-2; §12
  states the same mechanism). No second visibility path is added: the one policy supplies both the
  SQL filter keys and the single-row decision.
  - *Aggregate content is bounded by its exact scope, at generation and at read (r7 HIGH,
    ZEUS-2026-12-10-06).* An aggregate artifact is composed only from facts of exactly one scope
    class: a `squadron` artifact from tasks whose `scope = squadron` in the installation's squadron; a
    `team` artifact from tasks whose `scope = team` and `team_id = scope_team_id`. The read predicate
    is the matching class — `squadron_id` for a `squadron` artifact, `scope_team_id IN (the
    principal's team ids)` for a `team` artifact — so **every permitted reader can already see every
    fact in the artifact**. That is what reconciles the opening rule with these bullets: generation
    and read use the same class, so no reader sees in a run what it could not see on the task list. A
    personal- or shared-scope fact never enters a persisted aggregate, and a type that cannot be
    composed from exact-scope facts alone is not admitted (§2). The consequence is deliberate
    **under-disclosure**: a squadron scan or briefing covers squadron-scope work only, and a team
    turnover package covers that team's team-scope work only — the same "never over-disclose" posture
    `AGENTS.md` records for ASK GOOSE context. A later per-item visibility read model may widen a
    type's artifact class in a new revision; this ADR does not assume it.
  - *Task-bound content is capped by the referenced task (Z-4).* `primary_task_id` is a **resource
    reference, not an ADR-006 §8 filter key**. When it is set, the run-content predicate includes the
    referenced task's own full ADR-006 §8 visibility policy, applied through a SQL `EXISTS`/join
    subquery to `tasks` in the same `WHERE` clause — never post-fetch. The type's fixed scope is a
    **ceiling only**: it never widens the referenced task's visibility. A `squadron`-scope
    task-centric type (`deadline_follow_up_draft`) therefore exposes only a draft about a task the
    principal can already see under ADR-006 §8; it cannot leak a team- or share-scoped task's draft to
    every squadron member.
    *Content is bounded too, not only readership (`ZEUS-2026-12-10-07d`).* The r7 headline — every
    permitted reader can already see every fact the artifact contains — applies to a task-bound
    artifact as well. `task_owner_recommendation` therefore ranks candidates and states reasons only
    from facts visible under the referenced task's own ADR-006 §8 policy: the task itself, and a
    candidate's identity and duty/team position. It may not embed another user's task titles,
    workload counts, or due dates in a ranking reason, because the reader of the referenced task may
    not be entitled to them. A reason that cannot be sourced from that policy is omitted, not
    paraphrased.
  - *Both columns set (`task_owner_recommendation`).* When `scope_team_id` and `primary_task_id` are
    both set, the effective predicate is their **conjunction**: `scope_team_id` narrows to the type's
    team, `primary_task_id` adds the referenced task's own policy, and the narrower (task) policy
    governs. A conflict yields the intersection, never the union.
  - *Owner-scoped content (`task_capture_classification`, `ZEUS-2026-12-10-07a`).* An `owner`-scoped
    run is read by exactly one principal: the run's own `owner_id`. `squadron_id` is still applied, so
    the row never leaves its tenant, but it is not sufficient for a read: no squadron admin, officer,
    or team lead gains access to another operator's capture run through a role, because a role never
    widens the scope predicate. This is the narrowest class and exactly one type uses it.
  - *One owner-scoped rule, used everywhere (`ZEUS-2026-12-10-09a`).* The class behaves identically at
    every entry point, so a reader never has to guess which status a denial produces:
    - **List paths for an owner-scoped run** (`GET /api/workflows/runs`) add
      `owner_id = the resolved principal's user id` to the SQL `WHERE`, because a post-fetch
      filter would leak through counts, pagination, and timing (ADR-006 §8). Another owner's
      runs are simply absent from the list.
    - **Single-row reads** (`GET /api/workflows/runs/{id}`) apply the squadron predicate in SQL and
      then the personal-scope policy: another owner's run in the same squadron returns
      `403 forbidden_ownership`, and a run id in another squadron returns `404`. The `403` is
      returned only for a row the scoped read actually returned, so it never confirms a
      cross-squadron row.
    - **The source check at creation** uses the same split: a `source_id` in the same squadron owned by
      another user is `403 forbidden_ownership`; a `source_id` in another squadron is `404`. That
      requires a **squadron-scoped source lookup** — one that returns the row within the tenant and
      leaves the ownership decision to the policy — rather than the existing `owner_id`-filtered
      `get_by_id`/`get_by_message_id` reads, which cannot distinguish "another owner's row" from "no
      such row". The squadron-scoped lookup serves the source check and the single-row read and
      cancel paths below, and widens no other read path. The existing owner-scoped repository methods stay the
      default for every other caller.
    - **Cancellation** (`POST /api/workflows/runs/{id}/cancel`) applies the same personal-scope
      predicate before it mutates: a `workflows:manage` holder cancelling another owner's `owner`-scoped
      run gets `403 forbidden_ownership` inside the squadron and `404` across squadrons. Management
      authority decides *whether* a cancel is allowed; the scope predicate decides *which rows the
      caller can reach*, so `workflows:manage` never widens visibility and a squadron admin cannot
      cancel a capture run it cannot read.
- Repository methods never commit. A run transition and its step row are written in one transaction
  through the existing unit of work (`DatabasePort`).
- `save` copies every mapped column through the single mapper; no hand-written field list.
- The tables land as one ordered, idempotent migration in the existing runner, recorded in
  `schema_migrations`. Both tables are new, so there is no expand/backfill/contract phase and no
  rewrite of existing rows. A fixture test asserts row-for-row survival of existing data and
  idempotency of a second run.
- No `TaskOccurrence`-style shadow table is introduced: workflow state never duplicates task,
  recurrence, approval, or notification state.

### 12. API

| Method | Path | Permission | Notes |
|---|---|---|---|
| `GET` | `/api/workflows/types` | `workflows:read` | the catalog: key, version, steps (including each step's `max_attempts`), `output_schema`, trigger kinds, risk, fixed `scope`, and `approval_required` |
| `GET` | `/api/workflows/runs` | `workflows:read` | squadron-scoped list with the §11 per-class visibility predicate applied in the same SQL `WHERE` (ADR-006 §8 for task-bound content; `owner_id = principal` for the `owner`-scoped type); filters by status/type |
| `GET` | `/api/workflows/runs/{id}` | `workflows:read` | run plus step history, subject to the same visibility policy (§11) |
| `POST` | `/api/workflows/runs` | `workflows:manage` | create a run; `Idempotency-Key` honored |
| `POST` | `/api/workflows/runs/{id}/cancel` | `workflows:manage` | idempotent |

- Run creation and cancellation authority is `workflows:manage`, which today only `squadron_admin`
  holds and no delegation may confer. In the first release that also makes the single `owner`-scoped
  type (`task_capture_classification`) admin-only: an operator cannot classify their own captured mail
  until a non-admin create path exists (r10 nit).
- **Scheduler sentence — BLOCKED on Z-2 (ZEUS-2026-12-10-02).** The claim that "a scheduled trigger
  materialises a run … the scheduler is a system component with the bounded authority to create
  runs" depends on the execution-principal class §10 describes, which ADR-004 does not define. Until
  the owner answers Z-2, scheduled run creation has **no authorized principal** and stays
  unimplementable; scheduled triggers therefore stay off, and the only implemented path is a
  human-initiated `POST /api/workflows/runs` under `workflows:manage`.
- **Run *execution* is blocked by the same decision (`ZEUS-2026-12-10-09b`).** The runner that
  executes steps is itself a background component with no live request (§10), so *every* run's steps
  need the Z-2 execution principal; a human-initiated run does not execute inline under its creator's
  principal. Until the owner answers Z-2, the schema, catalog, repository, and the create/cancel/read
  routes are implementable, but no run can execute a step. The `owner`-scoped type is blocked with
  it, because reading the owner's mailbox or calendar source at generation time needs the execution
  principal §10 describes — a system component that "never impersonates the owner" — while its read
  predicate is defined from the *request* principal (§11); the two cannot both be satisfied until
  Z-2 is answered (r10 THEMIS L-3).
- There is no retry route. Re-running a failed or cancelled run is a new `POST` with a new run, which
  keeps terminal rows immutable and the history honest.
- An approval decision is taken on ADR-008's approval use case; the runner observes the consumed
  approval and resumes the waiting run. This ADR adds no approve route.
- Scheduled triggers are **off by default**, matching the decision-intelligence default; enabling one
  is an operator settings change.
- The first-release `trigger` enum is `manual | scheduled`. `event` is outside the first-release enum: it is also
  non-request-initiated, would need the same (blocked) execution principal, and had no producer,
  authority, or idempotency path.
- Cross-squadron reads return `404` (existence is not confirmed); an in-squadron scope denial returns
  `403`. **Mechanism:** the repository read takes the `ScopeCriteria` and filters `squadron_id` in the
  SQL `WHERE`, so a row in another squadron is never returned; the use case has no row to authorize
  and maps the absent result to `404`. A row that *is* returned — a single-row read or cancel, since
  the list path applies the class predicate in the same `WHERE` (`r17` THEMIS MEDIUM-2) — is then
  evaluated by the policy, and a denial on it maps to `403` with its stable denial code, so a `403`
  never confirms the existence of a cross-squadron row. The denial codes stay the stable set:
  `forbidden`, `forbidden_membership`, `forbidden_scope`, `forbidden_ownership`, `approval_required`.
- Route handlers stay thin: parse, call the use case, map the result. No state machine logic and no
  repository access in the handler.

### 13. What this ADR does not decide

- No generic workflow designer, DAG engine, or multi-agent orchestration.
- No new infrastructure: no broker, no external queue, no separate worker process.
- No notification or escalation behavior on failure — that is ADR-011.
- No retention or purge policy for run history — ADR-011 (audit retention).
- No UI beyond read-only run inspection.

## Requirements and acceptance mapping

| Requirement / criterion | Where it is satisfied |
|---|---|
| R-WF-01 small set of durable, inspectable workflow types | §2 catalog (seven code-owned types), §1 persisted run + step rows |
| R-WF-02 full execution record (id, initiator, agent/version, status, timestamps, inputs, proposed actions, tool invocations, approvals, outputs, errors, retry history) | §1 `workflow_runs` columns incl. `input_json`/`output_json` (proposed actions and outputs) and `agent_id`/`agent_version`; `invokes`/`tool_name`/`tool_version`/`arguments_digest` in the step table; `attempt` rows are the retry history; approvals are ADR-008 records bound per §4 |
| R-WF-03 persist state; bounded retries, cancellation, recovery | §3 transitions, §6 retries, §7 cancellation, §8 recovery |
| R-WF-04 no generic designer or large multi-agent hierarchy | §2 (code-owned catalog only), §13 non-goals |
| R-ARCH-06 architecture decision log maintained | this ADR plus the index row in `docs/adr/README.md` |
| AC1 — run record fields and state transitions specified | §1 (both tables), §3 (transition table with guards) |
| AC2 — retry, cancellation, recovery bounded and testable | §6 (`max_attempts`, deterministic backoff, deadline), §7 (step-boundary check), §8 (fixed lease, bounded page, `running` plus aged `queued` only) |
| AC3 — idempotency approach specified | §5 (idempotency key + digest, guarded transitions, side-effect-free read-only steps) |
| AC4 — approval waiting is durable | §3 `waiting_approval` as a persisted, restart-surviving state; §4 binding; §8 excludes it from recovery |
| AC5 — P5-03 and P5-10 can implement directly | §1/§2 (schema and catalog), §11 (repository, transaction, migration), §12 (routes, permissions, denial codes). **Partly blocked:** run *execution* needs the Z-2 principal (§10, §12), so AC5 holds for the schema, catalog, repository, and routes only |

Testability: the §3 table is directly parameterisable as a transition unit test (each row a case,
each illegal pair asserted to raise); §6 backoff is deterministic by construction; §8 recovery is
driven by an aged `updated_at` fixture; §5 is driven by a repeated-key fixture. No rule in this ADR
depends on wall-clock timing that a test cannot inject through the clock port.

## Consequences

**Positive.**

- A failed or cancelled workflow is inspectable after the fact: the run head plus every attempt.
- Duplicate execution is prevented at three layers: the idempotency key, the guarded transition, and
  side-effect-free read-only steps.
- Restart behavior is explicit (`abandoned`, never guessed-resumed), so a double side effect is
  structurally impossible.
- Authority stays where `AGENTS.md` puts it: humans create and cancel, humans decide approvals, agents
  execute under an explicit delegation.

**Negative / accepted costs.**

- A crashed run needs a human re-run; recovery is deliberately not automatic.
- Storing only intermediate step output digests means a debugging session may need to re-run a step to
  see its output; the run's final proposal is kept in `output_json` for inspection.
- Approval-gated types are unavailable until ADR-008 is accepted; that is a deliberate ordering, not
  an oversight.
- The in-process runner does not survive a process exit; that is accepted for a single-instance
  deployment and is visible in the run state.

## Alternatives considered

| Alternative | Why rejected |
|---|---|
| Persist only a final status per workflow | Loses attempt history; a retry and a duplicate become indistinguishable |
| A `workflow_definitions` table with user-editable steps | Second source of truth, drifts from executable code, and the spec defers a designer |
| Auto-resume `running` runs on startup | Cannot know whether the last side effect committed; risks duplicate work |
| Retry everything, including denials | Retrying a `forbidden` or `approval_required` outcome hides a real refusal |
| A durable external queue | New infrastructure with no current need; the conditional-claim design already gives single-writer safety |
| Store full step payloads | Turns the run table into a second copy of restricted data |
| Let an agent create or cancel runs | Agents hold no roles; `workflows:manage` is never delegable (ADR-004 §6) |

## Open questions (confirmable defaults, non-blocking)

| # | Question | Default proposed |
|---|---|---|
| W1 | Is the 5-minute recovery lease right for this deployment? | Yes; configurable by env var, revisited with real timing data |
| W2 | Should step outputs be retained when the catalog says the next step needs them? | No — `input_json` is immutable creation input (T1); a type that needs an earlier output re-reads its source or is not admitted |
| W3 | Should the initiator be able to cancel their own run without `workflows:manage`? | No for now; cancellation is admin-only and fail-closed |
| W4 | Should a scheduled trigger require an explicit per-type enable? | Yes; off by default |
| W5 | Where does run history retention live? | ADR-011 |
| W6 | Does the run record need a human-visible "what changed" summary? | Yes, never stored twice. The process-level summary (step keys and statuses) is derived from step rows at read time; a content-level summary can come only from `output_json`, because a step row stores `output_digest`, not output text (§1, §9) |
| W7 | Should a workflow read personal-scope data? | Personal-scope *task* data: not in the first release, and it would require an ADR-008 delegation. A type's fixed scope is `team`, `squadron`, or `owner` (§2.1); the single `owner`-scoped type reads only the owner's own mailbox/calendar resources and never another user's. The execution principal itself is blocked on Z-2 |
| W8 | How is ADR-010's stricter initiator ≠ approver rule reconciled with ADR-008 §7? | Before either ADR is accepted; ADR-010 keeps the stricter rule and does not silently override ADR-008 (§4) |
| W9 | Should a `squadron_admin` be able to cancel an `owner`-scoped run metadata-only when its owner is no longer `ACTIVE`? | Not in the first release (r15 THEMIS LOW-3). The §8 sweeps terminate such a run and `reassignment_required` surfaces it; adding an admin cancel path would be a new authorization decision for the owner |
| W10 | What is the read disposition of an `owner`-scoped run's `output_json` when its owner is no longer `ACTIVE`? | Unreadable until the owner is reactivated (`r17` THEMIS LOW-2). There is no run reassignment path in the first release, so `reassignment_required` is informational for a run; an admin read or reassignment path would be a new authorization decision for the owner, like W9 |

## Validation

This revision changes documentation only: the ADR file, one row in the ADR index, and the governing
decision records `AI-DECISIONS.md` §D-045 through §D-052. It adds no code, no schema, and no route, so
no runtime check can be exercised beyond the repository's existing suites. The r7, r8, r9, and r10
resolutions were checked mechanically where possible: every `artifact` value in §2's catalog is `task`-bound
(and then names `primary_task_id`), an exact-scope aggregate (and then names the scope class used
both at generation and in the §11 read predicate), or `owner`-scoped (and then names no aggregate
class and is read by `owner_id`), so no type falls into the r6 "non-task content" gap; every fact
source a type reads — task, recurrence rule, mailbox/calendar source, or team — was checked to
belong to the same class used at read; the
§1 column list was checked for `deadline_at` (not null), `waiting_since`, and `error_code`; §3's
suspension arithmetic was checked to use only clock-port reads; the §3 transition table was re-parsed
(every non-terminal state has an exit; each of the four `waiting_approval` exits names a driver —
valid approval in §4, cancellation in §7, approval expiry or rejection/invalidation in §8 — with no
`succeeded → running` or `failed → running` edge); §1 was checked for the `owner_id` invariant on
both tables; §4 was checked to bind the gated step's `parameters_hash` as well as
`run_id`/`step_key`/`input_digest`/agent identity; §11 was checked to join the referenced task's
ADR-006 §8 policy for task-bound runs; and
every relative link and `§N` cross-reference in this file resolves at this revision.
r14 was checked against the r12 and r13 THEMIS findings: the §3 terminal `error_code` enumeration and
the suspension arithmetic both name `approval_rejected`, so the closed enum in §1, the §3 table, the
§3 prose, and this section agree; §2.1's cross-ADR sentence states a checkable obligation rather than a
condition already satisfied; §11 lists cancellation among the owner-scoped entry points and applies
the same `403`/`404` split there; and `D-050` records the authority for the `approval_rejected` value
and for the cancel predicate.
r15 was checked against the r14 APOLLO and THEMIS reports and applies `D-051`: the `## Validation`
range now includes `D-050` and `D-051`; `D-050` describes ADR-008 as the Proposed ADR whose §7
binding this ADR depends on; §2.1's obligation names the change that must make it true and states
the task-reference creation check; §3's attempts-exhausted row names `step_failed`; §7 states the
predicate-before-no-op precedence, the per-class cancel predicate, the owner-not-`ACTIVE`
lifecycle, and the per-step deadline bound; and §12's list row names the §11 per-class predicate.
No normative state-machine rule changed: the closed `error_code` enum, the transitions, and every
denial code are the same as r14.
r16 was checked against the r15 APOLLO and THEMIS reports and applies `D-052`: the `## Validation`
range now includes `D-052`; §5's uniqueness tuple adds `workflow_type` and its replay match also
compares `workflow_version` (superseded in r17), with a same-key/different-type request stated as
`409`; §7 states the cancel evaluation in ADR-004 §4's order (membership, permission, per-class
predicate, terminal no-op) and names the class's own stable denial code (`forbidden_ownership` for `owner`, `forbidden_scope` for
`team` and task-bound rows); §2.1 explains why a task reference is validated (`422`, not a denial
code) while an `owner`-scoped `source_id` is denied with the scope code, and states that creation
authority does not imply readership of a team-scope run; and §7 names the per-step exit precisely
(`step_failed` while budget remains, `deadline_exceeded` when the timeout is the remaining budget).

r17 was checked against the r16 APOLLO (`VERIFIED_WITH_GAPS`) and THEMIS (`REJECT`) reports and
applies `D-053`: a `task_id` naming a `personal`-scope task is rejected at creation (`422`), so §7's
`forbidden_scope` holds for every task-bound row and §2.1's absolute claim stays true (§2.1, §7);
§11 states one mechanism per path (list filters in SQL, single-row read and cancel apply the squadron
predicate then the same policy), and §12 states the same, so §7's `403` is reachable (§7, §11, §12);
the idempotency key is unique on `(squadron_id, owner_id, idempotency_key)` and the replay match
compares `workflow_type` and `input_digest` but not `workflow_version` (§1, §5); each step carries a
catalog `timeout_seconds`, so the `step_failed` branch has a defined trigger (§2, §7); the stranded
`output_json` disposition is W10 (§7); and the `squadron` aggregate is named in the class
enumeration (§7). Record-accuracy corrections: `## References` cites `D-052` and `D-053`; the r16
revision note no longer puts `workflow_version` in the uniqueness tuple; the r16 `## Validation`
range correction is no longer attributed to an APOLLO gap; and `D-052` attributes the two reference
postures and the per-step exit to r15 THEMIS LOW-1/LOW-3 rather than APOLLO (THEMIS LOW-9, NIT-1).

The r10 checks (r9 THEMIS M1-M5, L1-L6, and the r9 APOLLO gap): every §8-driven transition now has a
§3 row (`queued` deadline, `running` abandoned, `waiting_approval` expiry, plus the mid-step
`approval_required` refusal), so a test generated from the §3 table no longer asserts a mandated edge
is illegal; the owner-scoped denial is stated once in §11 and used by §2.1, §5, and §12, with the
squadron-scoped source lookup named as the read path that makes a `403` possible; the §1
`scope_team_id` note names the same per-type reference §2.1 uses, so no `team`-scope type resolves to
`null`; §12 no longer claims implementability that §10 blocks, and AC5 carries the same limit; the
idempotency key is owner-scoped and a replay is authorized like a fresh creation; and the Validation
and References sections name the decision records this revision actually applies.

The r11 check (the APOLLO gap on r10): the revision header names §11, where the squadron-scoped
source lookup is stated, with §2.1 and §5 pointing to it; no normative text changed from r10.

The r12 check (r10 THEMIS M-1, M-2, L-2, L-3, L-4; r11 THEMIS L1, L2, N1, N2): §2.1 states the
current schema and the ADR-007 §1 reconciliation the derivation must adopt when those series fields
land, so the two ADRs cannot disagree at run time; §1, §3 and §8 give an approval that ends
`rejected`/`invalidated` a named exit (`approval_rejected`) from `waiting_approval`, closing the
"never permanently stuck" hole; §11 scopes the list-path `owner_id` filter to the owner-scoped class
and states the `input_json`/`output_json` generalization accurately; §12 gives the owner-scoped block
its actual reason; §4 separates the `409` action-attempt code from the run-level `error_code`s; §3
names the per-edge `error_code` for a step denial; and the revision record describes r10 and r11
accurately.

The r13 check (the r12 APOLLO gap G1): the `## Validation` narrative now says the four
`waiting_approval` exits and names approval rejection/invalidation in §8, so it no longer
contradicts the §3 table, the §8 sweep, or the four-exit sentence later in the same section. No
normative text changed from r12.

- **State machine reachability:** every state in §3 is reachable from `queued` **in the full state
  machine including ADR-008-gated types**; in the first release `waiting_approval` is unreachable
  because no type sets `approval_required` (§2, §3), which is a deliberate consequence of the closed
  gate, not a dead state. `succeeded`, `failed` and `cancelled` are absorbing; every non-terminal
  state has an exit to a terminal state, including `queued → failed` when the deadline passes, so a
  never-claimed run cannot linger; `waiting_approval` has exactly four exits (approval,
  cancellation, approval expiry, approval rejection or invalidation) and is excluded from the recovery
  pass in §8. Checked line by line against the §3 transition table, including the absence of any
  `succeeded → running` or `failed → running` edge.
- **Acceptance criteria:** each of the five criteria in issue #12 maps to a section in
  "Requirements and acceptance mapping" above; none is left to implementation inference.
- **Authority consistency:** `workflows:read`/`workflows:manage`/`approvals:decide` exist in
  `domain/authorization/permissions.py`; `workflows:manage` is in `_ADMIN_ONLY` in
  `domain/authorization/policies.py`; `workflows:manage` and `approvals:decide` appear in ADR-004
  §6's never-delegable list, while `workflows:read` is a delegable read-only grant. Verified against
  the code at the reconciled SHA.
- **Invariant consistency:** naive-UTC datetimes, clock port, squadron-scoped SQL filtering,
  repository-never-commits, one-transaction multi-step, versioned forward-only migrations, and
  append-only history all match `AGENTS.md` at the reconciled SHA.
- **No `AGENTS.md` change:** the durable invariants this ADR proposes (bounded retries, side-effect-
  free steps, guarded transitions, abandoned-not-resumed recovery) take effect when the ADR is
  accepted and implemented. Writing them into `AGENTS.md` now would assert an unaccepted decision.
- **Baseline suites:** `cd backend && python -m pytest -q && ruff check app tests && mypy` and
  `cd frontend && npm test -- --run && npm run build` are unchanged by a docs-only diff. **No workflow
  applies to this change:** the repository's only workflow, `.github/workflows/backend-ci.yml`,
  triggers on `pull_request`/`push` paths `backend/**` and `.github/workflows/backend-ci.yml` only;
  this diff touches `docs/adr/ADR-010-workflow-persistence.md`, `docs/adr/README.md`, and
  `AI-DECISIONS.md`, so `gh pr checks` reports zero check-runs. That is a recorded path-filter
  exemption, not an inferred passing run; an absent run is never treated as a passing run. APOLLO and
  THEMIS review are still required.

## References

- `AI-DECISIONS.md` §D-044 — ZEUS adjudication `ZEUS-2026-12-10-01/02/03`, the decisions this ADR
  applies. This is the canonical record; `docs/ATHENA-CHECKPOINT.md` only summarises it. Note:
  unmerged PR #216 uses a different, local "D-044" numbering that is not on `main`; the ID that
  governs this ADR is the `AI-DECISIONS.md` one.
- `AI-DECISIONS.md` §D-045 — ZEUS adjudication `ZEUS-2026-12-10-04` (Z-3: both tables carry the
  `owner_id` tenancy column) and `ZEUS-2026-12-10-05` (Z-4: task-centric run content is capped by the
  referenced task's ADR-006 §8 policy), the r6 revisions this ADR applies. D-045 authorizes no merge;
  acceptance of ADR-010 remains an owner decision.
- `AI-DECISIONS.md` §D-046 — ZEUS adjudication `ZEUS-2026-12-10-06`, the r7 revisions this ADR
  applies: the artifact-scope rule (§2, §11), the `scope_team_id` resolution rule (§2.1), the
  `waiting_since` suspension model (§1, §3), and the run-level `error_code` (§1, §3). D-046
  authorizes no merge; acceptance of ADR-010 remains an owner decision.
- `AI-DECISIONS.md` §D-047 — ZEUS adjudication `ZEUS-2026-12-10-07`, the r8 revisions this ADR
  applies: the `owner`-scoped artifact class (§2, §2.1, §11), the completed per-type team
  derivation (§2.1), `cancelled` in the `error_code` enum (§1, §3), the task-bound content bound
  (§11), and the two LOW corrections (§1, §3). D-047 authorizes no merge; acceptance of ADR-010
  remains an owner decision.
- `AI-DECISIONS.md` §D-048 — ZEUS adjudication `ZEUS-2026-12-10-08`, the r9 revisions this ADR
  applies: the §10 team-value wording (the scope *kind* is never run input; the team *value* comes
  from a validated reference), W7's `owner` scope, the owner-scoped `403 forbidden_ownership`
  alignment, and the record-hygiene corrections. D-048 authorizes no merge; acceptance of ADR-010
  remains an owner decision.
- `AI-DECISIONS.md` §D-049 — ZEUS adjudication `ZEUS-2026-12-10-09`, the r10 revisions this ADR
  applies: the one owner-scoped rule with its squadron-scoped source lookup (§2.1, §5, §11), the
  execution-principal limit on the Z-2 block (§10, §12, AC5), owner-scoped idempotent replay (§1, §5),
  and the state-machine, wording, and record corrections (§3, §6, §7, W6, D-047 §07a). D-049
  authorizes no merge; acceptance of ADR-010 remains an owner decision.
- `AI-DECISIONS.md` §D-050 — ZEUS adjudication `ZEUS-2026-12-10-10`, the r14 revisions this ADR
  applies: the `approval_rejected` closed-enum value and its terminal transition (§1, §3, §8), the
  cancel predicate for the `owner`-scoped class (§7, §11), the cross-ADR obligation wording (§2.1),
  and the wording corrections of `10d` — the closed three-value artifact enum qualified by fixed
  scope (§2), the approval-sweep finding label (§8), and the single `event` wording (§1, §12). The
  §3 `approval_rejected` omission was found independently by the r12 THEMIS MEDIUM, the r13 THEMIS
  F1, and the r13 APOLLO verification, and `D-050` records the convergent finding (r15 APOLLO F12).
  D-050 authorizes no merge; acceptance of ADR-010 remains an owner decision.
- `AI-DECISIONS.md` §D-051 — ZEUS adjudication `ZEUS-2026-12-10-11`, the r15 revisions this ADR
  applies: the cancel predicate for every class and its precedence over the terminal no-op (§7,
  §11, §12), the owner-not-`ACTIVE` lifecycle for the `owner`-scoped type with W9 (§7), the
  task-reference creation check (§2.1), the per-step deadline bound (§7), the §2.1 obligation
  wording (§2.1), the `## Validation` range and §12 list-row corrections, and the `D-050`
  record-accuracy corrections. D-051 authorizes no merge; acceptance of ADR-010 remains an owner
  decision.
- `AI-DECISIONS.md` §D-052 — ZEUS adjudication `ZEUS-2026-12-10-12`, the r16 revisions this ADR
  applied: the per-class cancel denial code and ADR-004 §4 evaluation order (§7), the idempotency
  scope and `409` rule (§5), the reference postures and creation-authority limit (§2.1), and the
  per-step exit (§7). D-052 authorizes no merge; acceptance of ADR-010 remains an owner decision.
- `AI-DECISIONS.md` §D-053 — ZEUS adjudication `ZEUS-2026-12-10-13`, the r17 revisions this ADR
  applies: the rejection of a `personal`-scope `task_id` at creation (§2.1), the one-mechanism-per-path
  read and cancel statement (§7, §11, §12), the idempotency uniqueness and replay match (§1, §5), the
  catalog `timeout_seconds` and the per-step exit (§2, §7), and W10 (§7). D-053 authorizes no merge;
  acceptance of ADR-010 remains an owner decision.
- `docs/SQUADRON_PLATFORM_EXPANSION.md` §10 (agent identity and delegation), §11 (agentic workflows),
  §13 (audit and activity history)
- `AGENTS.md` — persistence, time, authorization, and seed/reset invariants
- ADR-004 §4 (stable denial codes), §6 (approval gate, never-delegable permissions), §7 (invariants)
- ADR-005 — data isolation, `ScopeCriteria`, versioned forward-only schema evolution
- ADR-007 — mutable head plus append-only history; occurrence snapshots
- ADR-008 — agent identity, delegation, approval binding (Proposed, PR #217); its §7
  `parameters_hash` and separation-of-duties rule are reconciled with §4 above before either ADR is
  accepted. r6 adds a required ADR-008 §7 amendment: `step_key`, `input_digest`, and
  `proposal_digest` join the `Approval` record so the moment-1 and moment-2 bindings have fields
  (§4)
- ADR-009 — Jev provider and context assembly; proposals never write
- ADR-013 — decision intelligence, abstention, context minimization
- Issue [#12](https://github.com/anotherhale/str-ready-room/issues/12) — this ADR
- Issue [#40](https://github.com/anotherhale/str-ready-room/issues/40) — append-only audit entry and
  writer port (accountability record; distinct from a run record)
- Issue [#13](https://github.com/anotherhale/str-ready-room/issues/13) — ADR-011, retention
- Closed draft PR [#147](https://github.com/anotherhale/str-ready-room/pull/147) — superseded by this
  revision
