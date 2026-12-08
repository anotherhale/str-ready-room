# ATHENA Coordination Checkpoint

Durable recovery state for the continuous ATHENA engineering coordinator.
This file is the authoritative handoff between scheduled runs. Read it first.

## How to resume

1. Read this checkpoint completely. It may live only on the open checkpoint PR
   branch, not on `main` — check both before doing anything else.
2. Verify repository identity and state (see "Recovery verification" below).
3. Reconcile GitHub issues/PRs/CI against the recorded state.
4. Continue from "Exact next safe action". Do not restart completed work.

## Current checkpoint

- **Timestamp:** 2026-12-08T20:09Z (run `05226dab-7ca9-4ed7-b9be-4c69eab615bc`, unit U5)
- **main SHA at start:** `dd46db92c26701689228da192007fe7d8ede4806` (unchanged
  since the previous checkpoint)
- **Active branch:** `athena/issue-166-decision-audit-contract`, head `77ff879`
- **Active PR:** #169 (draft, #166 slices 1–4: contract, port, adapter,
  migration) — CI green at `77ff879`; awaiting APOLLO + THEMIS; ATHENA does not
  merge.
- **Also open:** #168 (this docs-only checkpoint bootstrap)
- **GitHub state recorded:** Issue #166 status comment
  (`#issuecomment-7529028877`)
- **Current issue / task ID:** #166 — Persist advisory decision provenance in an append-only audit record
- **Coordinator:** ATHENA (skill: `.agents/skills/athena-coordination/SKILL.md`)

## PR #169 readiness decision (U5, owner-visible)

**Decision: keep #169 as a draft. Do not mark it ready, do not merge.**

Reason: head `77ff879` is a working increment, not a complete implementation of
#166. Still missing on that branch:

1. `DecisionService` wiring — `audit_status`, bounded retry, strict-mode
   `audit_unavailable` abstention.
2. `audit:read` squadron-scoped retrieval path (cross-squadron -> `404`).
3. ADR-013 addendum.

Marking it ready would present an incomplete slice as reviewable-for-merge and
invite a merge that leaves #166 half-specified. THEMIS has not reviewed any SHA
on this branch, and ATHENA must not substitute its own assessment for an
independent verdict.

**Owner action when the time comes:** merge is the owner's call. ATHENA will
report merge readiness on this issue once slices 4–7 land, APOLLO has produced
evidence, and THEMIS has returned `APPROVE` or `APPROVE_WITH_NOTES` on the exact
head SHA.

## Unit log (most recent last)

| Unit | Started (UTC) | Result | Safe continuation |
|---|---|---|---|
| U1 | 2026-12-08T17:36Z | PR #167 verified merged; automation configured; #166 design gate recorded | start #166 contract slice |
| U2 | 2026-12-08T19:43Z | #166 contract slice implemented, tested, committed, pushed; PR #169 opened draft | slices 3–7 of #166 |
| U3 | 2026-12-08T20:05Z | **Duplicate work detected and reverted.** See "U3 reconciliation" below. | #166 persistence adapter on PR #169's branch |
| U4 | 2026-12-08T20:55Z | #166 slice 3 landed on PR #169 head `1be48f9`: table, mapper, squadron-scoped append-only repository, 10 adapter tests. Full suite + ruff + mypy green locally. | #166 slices 4–7: migration entry, service wiring, scoped retrieval, docs |
| U5 | 2026-12-08T20:09Z | #166 slice 4 landed on PR #169 head `77ff879`: forward-only migration version 3 (`decision_audit_records`, checkfirst) + 3 fixture tests (row survival, idempotency, pre-existing table). 453 tests / ruff / mypy green; CI green in 49 s. | #166 slices 5–7: `DecisionService` wiring, `audit:read` scoped retrieval, ADR/docs |

## Scheduling configuration (verified)

- **Automation:** `d08f2cc2-60c6-401e-b3f3-d89a58a15df2` — renamed `🏛️ATHENA Automation`
- **Trigger:** cron `*/30 * * * *`, `America/Denver` (every 30 minutes)
- **State:** ACTIVE / enabled
- **Timeout:** raised `600s → 1800s` so a 20–25 minute unit plus validation,
  issue/PR updates, and checkpoint persistence fits inside one run. At 600s a
  compliant unit of work was impossible.
- **Prompt:** the owner-supplied ATHENA directive (unchanged).
- **Decision:** the pre-existing WINGMAN automation was repurposed rather than
  duplicating it. Two 30-minute coordinators on one repository would race on the
  same branch and violate the no-duplicate-work rule. There is exactly one
  coordinator loop for this repository.
- **Re-verification note (U5):** the automation service was queried from this
  run at `http://localhost:18001` (port 8001 is unavailable in this sandbox) and
  echoed `enabled: true`, `state: ACTIVE`, trigger `*/30 * * * *`
  (`America/Denver`), `timeout: 1800`. **Four automations exist on the server;
  exactly one is an active coordinator for this repository:** ATHENA (ACTIVE,
  `anotherhale/str-ready-room`). `🧑‍✈️WINGMAN Automation` still holds an
  identical STR Ready Room directive and is INACTIVE — it is the repurposed
  predecessor and must stay off, or two coordinators will race. `📝ICS
  Automation` and `🧬Orynth Automation` are ACTIVE but serve other projects (no
  `str-ready-room` reference; Orynth targets `anotherhale/orynth`), so they are
  not duplicates. Run history also shows U4's run (`604b4e38`) hit the outer
  3600 s run timeout even though its work landed and CI passed, and the 18:30Z
  run failed transiently with `All connection attempts failed`. Keep each unit
  bounded: land a small slice early, then checkpoint. Do not change the schedule
  or enable WINGMAN without an owner decision.

## Prerequisite verification — PR #167 (COMPLETE)

- PR #167 `chore(agents): import Pantheon skills and configure ATHENA coordination`
  is **MERGED** into `main` at `dd46db9` (owner-merged 2026-12-08T17:25Z).
  The directive said "do not merge"; the owner merged it. Nothing to action.
- Verified on `main`:
  - All nine skill files present: `athena-coordination`, `themis-independent-pr-review`,
    `metis-planning`, `hephaestus-engineering`, `apollo-verification`,
    `hermes-integration`, `argus-observability`, `mnemosyne-memory`,
    `prometheus-research` (each has `SKILL.md`).
  - Catalog present: `.agents/skills/orynth-pantheon/README.md` — lists the
    coordinator, reviewer, and seven specialists.
  - `AGENTS.md` §"Pantheon agent and skill system" and §"Continuous ATHENA
    coordination" present (lines ~393–426).
  - `docs/architecture/AGENT-AND-SKILL-ARCHITECTURE.md` resolves.
  - Orynth scope is explicitly excluded by the AGENTS.md "Project-specific
    precedence" clause; no Orynth roadmap assumption is imported.

## Backlog reconciliation (as of this checkpoint)

- Open PRs at U2: 19 total = 2 current (#168 checkpoint, #169 #166 contract
  slice) + 17 stale WINGMAN/WINGMAN-doc PRs from the prior coordination system
  (#130, #134–#136, #140, #143–#144, #147, #149–#153, #155–#156, #158, #163).
  **Not touched** in U1 or U2. They must be triaged (merge / close / supersede)
  before they become noise, but they are not blocking #166.
- Issue #166 is the only P1-high, non-WINGMAN, unblocked implementation ticket.
  Its stated dependencies are satisfied: PR #165 (decision-intelligence
  foundation) is merged and `backend/app/decisioning/`, `domain/decisioning/`,
  `application/ports/decisioning.py`, and ADR-013 are all on `main`.
- WINGMAN-labelled issues (#121, #123–#128, #142, #157) belong to the previous
  coordination system and are out of scope for ATHENA until the owner decides
  their disposition.

## Issue #166 — design gate (MANDATORY, RESOLVED)

### Audit-write failure semantics (decision record)

A decision evaluation has three states that must never be conflated:

1. **Provider response received** — advisory, untrusted.
2. **Application evaluation accepted** — validated, policy-applied
   (`DecisionEvaluation`).
3. **Audit record durably persisted**.

**Chosen semantics — "honest surface, fail closed toward abstention":**

- The audit append happens in the request lifecycle, **after** evaluation is
  finalized, through the application-owned `DecisionAuditPort`. It is wrapped so
  it can never raise into the decision path.
- **An audit failure must never alter authority or outcome.** It must not turn
  an abstention into a decision, promote confidence, grant/deny permission, or
  mutate task state. The evaluated `Decision` returned to the caller is
  identical with or without a successful write.
- **Failures are surfaced, never silent.** The evaluation carries an explicit
  audit status: `PERSISTED` (with `audit_record_id`), `FAILED` (with a bounded
  error code), or `SKIPPED_DISABLED`. The API must not claim `audited: true`
  when persistence failed.
- **Strict mode resolves the "every evaluation is durable" criterion.** With
  `READY_ROOM_DECISION_AUDIT_REQUIRED=false` (default) a failed write is
  recorded as `FAILED` and emitted as telemetry. With it set to `true`, an audit
  failure **downgrades the result to an abstention** with a dedicated reason
  (`audit_unavailable`) — it never returns an unaudited decision, and it still
  never grants authority. Failing closed here means "no decision", not "allow".
- **Idempotent append.** Each record carries a stable `decision_id` with a unique
  constraint; a retried/duplicate append returns the existing row instead of
  duplicating. One bounded retry on transient error.
- **Append-only at the application boundary.** No update-in-place path. Retention
  is a separate maintenance path that deletes whole expired records (never
  mutates), configurable in days, and itself logged.
- **Tenant scope and authorization.** Every record carries `squadron_id`; reads
  filter in SQL via `ScopeCriteria` built from the resolved principal; reads
  require `audit:read`; cross-squadron read returns `404`.
- **No sensitive data.** Persist only `DecisionProvenance` fields plus withheld
  field *names and reasons*; never raw context, prompts, secrets, credentials,
  or principal identifiers.

Rationale: the audit subsystem records evidence and must never become an
availability dependency of ASK GOOSE nor a path to authority. Surfacing failure
honestly plus strict mode satisfies the acceptance criteria without letting a
storage fault change a judgment or a permission.

### Implementation plan (bounded slices)

1. Domain: immutable `DecisionAuditRecord` (frozen dataclass) in
   `domain/decisioning/`.
2. Port: `DecisionAuditPort` in `application/ports/` (append + scoped read +
   retention), technology-independent.
3. Adapter: SQLAlchemy append-only repository + `DecisionAuditRow` mapper,
   `squadron_id`-leading indexes.
4. Migration: forward-only version 3 (new table only; no row rewrite).
5. Service wiring: `DecisionService` audit write with the semantics above;
   `DecisionEvaluation` gains `audit_status`/`audit_record_id`/`audit_error`.
6. Auth: `audit:read` permission + scope-checked read endpoint if required.
7. Tests: tenant isolation, append-only, idempotency, sensitive-data exclusion,
   failure semantics (injected failing port), architecture boundary checks.
8. Docs: ADR-013 addendum + `docs/decision-intelligence/README.md` lifecycle.

## U3 reconciliation — duplicate work, detected and reverted

U3 started by reading only the workspace prompt, which did not name the
in-flight branch. It built a **second, parallel** implementation of slices 1–2
(its own `application/ports/audit.py`, its own `DecisionAuditRecord` shape, a
`decision_audit_records` table it had not yet added) and pushed it as
`feat/166-decision-audit-persistence` (`1ab73b3`).

That was wrong: U2's work already existed on `athena/issue-166-decision-audit-contract`
(PR #169, CI green). Two record shapes for one issue is precisely the duplicate
source of truth this coordinator must prevent.

Correction taken in U3:

- Read the checkpoint **first** (it existed on `athena/checkpoint-init`, not on
  `main` — that is why the first pass missed it). Lesson recorded: a run must
  read `docs/ATHENA-CHECKPOINT.md` from **both** `main` and the open checkpoint
  PR branch before writing code.
- Deleted the duplicate branch locally and on `origin` (never merged, no PR,
  authored in this run, so deletion is safe). No competing PR was opened.
- Discarded the duplicate files. PR #169's contract is strictly better: it
  validates `decision_type`/`outcome`/abstention consistency, enforces 64-hex
  context hashes, and rejects `RESTRICTED` ceilings. U3's `DECISION-AUDIT.md`
  and its ADR-013/AGENTS.md rewrites would have created a second documentation
  source of truth and described a store that does not exist yet; both were dropped.
- Verified on U3's checkout of `main` (`dd46db9`): `455 passed` — U3's branch
  files were never merged, so `main` is untouched.

No issue or PR was closed, relabelled, or re-scoped by the error.

## Completed work

- U1: verified PR #167 prerequisite (merged; contents confirmed); reconciled
  backlog; configured the single ATHENA coordinator automation; resolved and
  documented the Issue #166 audit-write design gate.
- U2 (Issue #166 contract slice, PR #169):
  - `backend/app/domain/decisioning/audit.py` — frozen, slotted
    `DecisionAuditRecord` with full validation (naive-UTC time, 64-hex
    `context_hash`, known kind/outcome, withheld names = excluded names,
    `RESTRICTED` never a ceiling).
  - `backend/app/application/ports/decision_audit.py` — `DecisionAuditPort`
    (`append`, scoped `list`/`count`, `delete_recorded_before`), no update verb.
  - `backend/app/application/dto/decision_audit.py` —
    `audit_record_from_provenance(...)`.
  - `AbstentionReason.AUDIT_UNAVAILABLE` for the recorded strict mode.
  - `docs/decision-intelligence/README.md` failure semantics aligned with the
    gate (PERSISTED / FAILED / SKIPPED_DISABLED, bounded transient retry,
    strict-mode abstention, logged retention).
  - Architecture checks: record is append-only (no mutator, frozen), port
    imports no SQLAlchemy, `application` never imports an adapter.
  - `backend/tests/unit/domain/test_decision_audit.py` — adversarial record
    tests incl. a guard that fails if a raw-context/identity field is added.
  - `AGENTS.md` — durable decision-audit invariant/boundary.

- U4 (Issue #166 slice 3, PR #169 head `1be48f9`) — persistence adapter:
  - `backend/app/adapters/persistence/sqlalchemy/models.py` —
    `DecisionAuditRecordRow` (`decision_audit_records`), `decision_id` primary
    key, `squadron_id`-leading index, **no** owner/principal/prompt/context
    column. Withheld context is stored as field names + reasons only.
  - `backend/app/adapters/persistence/sqlalchemy/mappers.py` —
    `decision_audit_to_row` / `row_to_decision_audit`.
  - `backend/app/adapters/persistence/sqlalchemy/repositories.py` —
    `SqlAlchemyDecisionAuditRepository` (`append` idempotent on `decision_id`,
    refuses a cross-squadron reuse of an id, scoped `list`/`count` filtered in
    SQL, `delete_recorded_before` deleting whole records, naive-UTC cutoff
    enforced, driver errors translated to `DecisionAuditError`).
  - `backend/app/application/ports/persistence.py` — `decision_audit` on
    `DatabasePort`; `database.py` constructs and exposes it.
  - `backend/tests/integration/test_decision_audit_adapter.py` — 10 tests:
    full-field round trip, idempotent append, cross-squadron id refusal,
    per-squadron isolation of reads/counts, newest-first paging, retention
    confined to one squadron, timezone-aware cutoff rejection, absence of
    sensitive columns **and** of a sentinel value in the stored row, schema
    re-init idempotency, port conformance.

- U5 (Issue #166 slice 4, PR #169 head `77ff879`) — forward-only migration:
  - `backend/app/adapters/persistence/sqlalchemy/migrations.py` — version 3
    recorded in `schema_migrations`; `TABLE_MIGRATIONS` creates
    `decision_audit_records` from the mapped table with `checkfirst=True`, so an
    existing deployment (table already present via `metadata.create_all`, or an
    older schema without it) is marked migrated without dropping, rewriting, or
    re-creating a row. Migration loop remains one transaction per version and
    returns the applied changes.
  - `backend/tests/integration/test_decision_audit_migration.py` — 3 fixture
    tests: table + index creation with legacy task row survival, idempotency
    across repeated runs (ledger = versions 1, 2, 3), and a pre-existing audit
    table with a row marked migrated and left untouched.
  - `backend/tests/integration/test_squadron_persistence.py` — ledger count
    assertion updated from 2 to 3 for the new ordered version.

## In-progress work

- None mid-flight. PR #169 is a **draft** and covers slices 1–4 of #166.
  Slices 5–7 are not started.

## Validation evidence

- U5, Python 3.13.15 / SQLAlchemy 2.1.10, `backend/.venv` (created by `uv`),
  branch head `77ff879`:
  - `uv run --extra dev ruff check app tests` → **All checks passed!**
  - `uv run --extra dev python -m pytest -q --junit-xml=/tmp/athena-166-u5.xml`
    → **453 tests, 0 failures, 0 errors, 0 skipped**.
  - `uv run --extra dev mypy app` → **Success: no issues found in 116 source
    files**.
  - GitHub Actions `Backend tests and quality` on PR #169 head `77ff879`:
    **pass** (49 s) — independent reproduction on a clean runner.
  - Targeted run first: `test_decision_audit_migration.py`,
    `test_squadron_persistence.py`, `test_decision_audit_adapter.py` → 15
    passed.
- U4, Python 3.12 / SQLAlchemy 2.1.10, `backend/.venv`, branch head `1be48f9`:
  - `uv run --extra dev ruff check app tests` → **All checks passed!**
  - `uv run --extra dev python -m pytest -q --junitxml=/tmp/junit166-u4.xml` →
    **450 tests, 0 failures, 0 errors, 0 skipped** (7.7 s).
  - `uv run --extra dev mypy app` → **Success: no issues found in 116 source files**.
  - GitHub Actions `Backend tests and quality` on PR #169 head `1be48f9`:
    **pass** (58 s). Independent reproduction on a clean runner.
- U2, Python 3.12 / SQLAlchemy 2.1.10, `backend/.venv`:
  - `ruff check app tests/unit/domain/test_decision_audit.py
    tests/architecture/test_decisioning_boundaries.py` → All checks passed!
  - `python -m pytest -q --junitxml=/tmp/junit166.xml` → **440 tests,
    0 failures, 0 errors, 0 skipped** (7.9 s).
  - GitHub Actions `Backend tests and quality` on PR #169 head `01e0770`:
    **pass** (53 s). This is independent reproduction of the suite result on a
    clean runner, not an ATHENA claim.
- No migration entry exists yet (the table is created by `metadata.create_all`,
  the project's existing pattern for new tables), so no migration test was run.
  Do not claim one until slice 4 lands.
- U1: automation PATCH confirmed (`name`, `timeout`, `trigger`, `state` echoed
  by the API). No code changed, so no suite was run in U1.

## THEMIS verdict / APOLLO evidence

- **THEMIS:** none for `01e0770` or `1be48f9`. PR #169 is draft and partial;
  THEMIS review is reserved for the SHA presented as merge-ready. Never reuse a
  verdict after a new commit.
- **APOLLO:** none for either SHA. Request APOLLO once slices 4–7 land, because
  the acceptance criteria (service wiring, tenancy at the read endpoint,
  failure semantics, retention) cannot be verified from port + adapter alone.

## Known blockers

- None for Issue #166.
- **Environment gotcha:** this workspace is a **shallow/grafted** clone (`git log`
  shows one commit; `git merge-base` between `main` and old branches fails).
  Do not attempt to rebase the checkpoint branch onto `main`; it shares no
  visible history. Commit checkpoint updates onto its own head and push.
- 17 stale prior-generation PRs (#130, #134–#136, #140, #143–#144, #147,
  #149–#153, #155–#156, #158, #163) are cleanup debt, not blockers. Do not
  touch them until #166's PR is checkpointed.

## Next eligible backlog item

- **Issue #166** (continues) — slices 5–7: `DecisionService` audit wiring with
  the recorded failure semantics, `audit:read` scoped retrieval, ADR/docs.
  Contract, port, adapter, and migration are done and green.
- After PR #169 is merge-ready: triage the stale PR pile, then re-rank the
  remaining backlog by dependency → security/correctness → unblock value.

## Exact next safe action

1. `git fetch origin`; `git checkout athena/issue-166-decision-audit-contract`;
   `git reset --hard origin/athena/issue-166-decision-audit-contract`; confirm
   head is `77ff879` (or the recorded newer head) and `gh pr checks 169` is green.
2. Read `docs/decision-intelligence/README.md`, ADR-013, and the existing
   `DecisionService` on that branch before editing. The design gate in this
   checkpoint is authoritative: evaluation result is unchanged by audit status;
   one bounded retry on transient error; strict mode (`READY_ROOM_DECISION_AUDIT_REQUIRED=true`)
   downgrades to `AUDIT_UNAVAILABLE` abstention; default mode surfaces `FAILED`.
3. Wire the audit append for **every evaluated decision** (including
   abstentions), after evaluation is finalized, wrapped so it cannot raise into
   the decision path. Add `audit_status` / `audit_record_id` / `audit_error` to
   `DecisionEvaluation` **with defaults** so existing constructions and tests do
   not break, plus an injected failing `DecisionAuditPort` test proving the
   returned outcome/provenance are byte-identical apart from audit status, and a
   strict-mode test proving the result becomes an `AUDIT_UNAVAILABLE` abstention.
4. Add the `audit:read`, squadron-scoped retrieval path and its tests
   (cross-squadron → 404, missing permission → 403). If no audit read route is
   required by #166's acceptance criteria, stop at the scoped repository method
   and record that reasoning on the issue instead of inventing an endpoint.
5. `cd backend && uv run --extra dev ruff check app tests && uv run --extra dev
   python -m pytest -q --junit-xml=/tmp/junit166-u6.xml && uv run --extra dev
   mypy app`; record the junit counts. Then push, update PR #169, and write the
   ADR-013 addendum. Request APOLLO once slices 5–7 land, then THEMIS on the
   exact head SHA.

## Environment assumptions

- Workspaces are **per-run**: every scheduled run gets a fresh clone under
  `.../automation-runs/<run-id>/str-ready-room`. U3's was
  `.../automation-runs/5c228c2b-2547-4d2c-a523-91d97b591e02/str-ready-room`;
  U2's was `.../automation-runs/4110d22a-.../str-ready-room`. Never hard-code
  one; locate the repo from the current working directory.
- `backend/uv.lock` appears untracked after `uv run` and is **not** part of any
  change set. Leave it untracked (and delete it before handing off); do not
  commit it.
- **Pager gotcha:** `git show`/`git log` and `gh` page their output in this
  sandbox and will hang a run. Always `export GIT_PAGER=cat PAGER=cat
  GH_PAGER=cat` first.
- **Automation API port:** the agent server is on `:18001` here, not `:8001`;
  `:8001` is not listening. Use `http://localhost:18001/api/automation/v1`.
- Backend venv: `backend/.venv` (Python 3.12), driven with
  `uv run --extra dev`. `gh` is authenticated through `GITHUB_TOKEN`; the git
  remote carries the token in its URL.
- `/tmp` files (`pr-166-body.md`, `issue-166-comment.md`) are scratch only;
  nothing durable lives there.
- **Branch/stash gotcha (observed in U4):** this clone starts with HEAD on an
  `athena/issue-166-*` branch, not literally on `main`, even when `git status`
  prints `## main...origin/main` for equal SHAs. Always run
  `git rev-parse --abbrev-ref HEAD` before branching, and never `git stash` a
  checkpoint edit while switching branches — U4 lost its first checkpoint edit
  to `git stash -u` and had to `git stash pop` it back.
- `athena/issue-166-decision-audit` points at `main` and is a leftover; it
  carries one old WIP stash (`stash@{1}`). Neither is referenced by any PR. Do
  not delete the branch until the owner confirms; the stash is unreferenced
  scratch and can be ignored.

## Recovery verification

Before trusting this checkpoint: `git log --oneline -1 main`,
`gh pr view 167`, `gh pr view 169 --json headRefOid,isDraft,state`, and
`gh issue view 166` should agree with the facts above.
If `main` has advanced, re-read the diff before continuing.
