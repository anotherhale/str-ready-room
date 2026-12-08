# ATHENA Coordination Checkpoint

Durable recovery state for the continuous ATHENA engineering coordinator.
This file is the authoritative handoff between scheduled runs. Read it first.

## How to resume

1. Read this checkpoint completely.
2. Verify repository identity and state (see "Recovery verification" below).
3. Reconcile GitHub issues/PRs/CI against the recorded state.
4. Continue from "Exact next safe action". Do not restart completed work.

## Current checkpoint

- **Timestamp:** 2026-12-08T17:36Z (run `1da262c2-3c19-4988-935b-0d29baa89ddd`)
- **main SHA at start:** `dd46db92c26701689228da192007fe7d8ede4806`
- **Active branch:** `athena/checkpoint-init`
- **Active PR:** #168 (docs-only checkpoint bootstrap) — awaiting owner merge;
  ATHENA does not merge.
- **GitHub state recorded:** design gate posted on Issue #166
  (comment `7525439551`).
- **Current issue / task ID:** #166 — Persist advisory decision provenance in an append-only audit record
- **Coordinator:** ATHENA (skill: `.agents/skills/athena-coordination/SKILL.md`)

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

- Open PRs: 17 stale WINGMAN/WINGMAN-doc PRs (#130, #134–#136, #140, #143–#144,
  #147, #149–#153, #155–#156, #158, #163). These are prior-generation artifacts.
  **Not touched** in this run. They must be triaged (merge / close / supersede)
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

## Completed work

- Verified PR #167 prerequisite (merged; contents confirmed).
- Reconciled backlog (see above).
- Configured the single ATHENA coordinator automation (name + timeout).
- Resolved and documented the Issue #166 audit-write design gate.

## In-progress work

- None left mid-flight. Issue #166 implementation has not started; it begins from
  a clean `main` in the next unit.

## Validation evidence

- This run: repository state inspected; skills present; automation PATCH
  confirmed (`name`, `timeout`, `trigger`, `state` echoed back by the API).
- No code changed, so no test suite was run. Do not claim otherwise.

## THEMIS verdict / APOLLO evidence

- **THEMIS:** none yet — no implementation SHA exists to review.
- **APOLLO:** none yet — no implementation to verify.

## Known blockers

- None for Issue #166. 17 stale PRs are cleanup debt, not blockers.

## Next eligible backlog item

- **Issue #166** (continues). After its PR is open and checkpointed, reconcile
  the stale PR pile and re-rank the remaining backlog.

## Exact next safe action

1. `git fetch && git checkout main && git pull` ; confirm `main` still at or
   ahead of `dd46db9`.
2. Create branch `athena/issue-166-decision-audit`.
3. Implement slices 1–3 (domain record, port, adapter + migration v3) with tests
   for the failure semantics and tenant isolation.
4. Run `cd backend && python -m pytest -q` (plus architecture tests).
5. Open the PR, then request APOLLO verification and THEMIS review of the exact
   head SHA.

## Recovery verification

Before trusting this checkpoint: `git log --oneline -1 main`,
`gh pr view 167`, and `gh issue view 166` should agree with the facts above.
If `main` has advanced, re-read the diff before continuing.
