# Decision intelligence

Decision intelligence is a second, independent ASK GOOSE capability alongside
the conversational provider. It returns a bounded, typed judgment (a choice, a
score, a confidence, or an explicit abstention) over a deliberately small,
classified context envelope. It is **advisory**: the application owns
authorization, acceptance, and every state change.

See [ADR-013](../adr/ADR-013-decision-intelligence.md) for the decision and
[INSPECTION_REPORT.md](INSPECTION_REPORT.md) for what was reused, added, and
deferred.

## Layout

| Layer | Module | Responsibility |
|---|---|---|
| Domain | `app/domain/decisioning/context.py` | `ContextEnvelope`, `ContextField`, `ContextHash`, classification, caps, withholding |
| Domain | `app/domain/decisioning/decision.py` | `DecisionKind`, `Decision`, `DecisionRequest`, `AbstentionReason`, validation |
| Application | `app/application/ports/decisioning.py` | `DecisionProvider` protocol |
| Application | `app/application/dto/decisioning.py` | `DecisionPolicy`, `DecisionEvaluation`, `DecisionProvenance` |
| Application | `app/application/services/decision_service.py` | Disabled/unsupported handling, provider call, validation, confidence gate, timing |
| Application | `app/application/services/jev_decisions.py` | First use case: authorized intent routing + deterministic fallback |
| Application | `app/application/services/decision_audit.py` | Append one audit record per completed provider evaluation; authorized, tenant-scoped reads |
| Application | `app/application/dto/decision_audit.py` | `DecisionAuditRecord`, `AuditWriteResult`, bounded failure codes |
| Application | `app/application/ports/decision_audit.py` | `DecisionAuditPort` (append + scoped reads) |
| Infrastructure | `app/decisioning/providers/{base,fake,registry}.py` | Deterministic offline adapter and registry |
| Infrastructure | `app/adapters/persistence/sqlalchemy/` | `decision_audit_records` table, mapper, append-only repository, migrations v3-v4 |

The decision core does not import authorization, persistence, FastAPI,
SQLAlchemy, or any vendor SDK. `tests/architecture/test_decisioning_boundaries.py`
enforces that statically.

## Configuration

Decisioning is **off by default**. The conversational provider is configured
separately and is unaffected.

| Variable | Default | Meaning |
|---|---|---|
| `READY_ROOM_DECISION_ENABLED` | `false` | Master switch. Off means every request abstains with `DISABLED`. |
| `READY_ROOM_DECISION_PROVIDER` | `fake` | `fake` (deterministic), `none`/`off`/empty (disabled). Unknown names are a configuration error. `typesafe`/`typesafe_jev`/`systemone` fail with "contract has not been verified". |
| `READY_ROOM_DECISION_POLICY_VERSION` | `1.0` | Recorded on every decision. Bump when thresholds or acceptance rules change. |
| `READY_ROOM_DECISION_MIN_CONFIDENCE` | `0.5` | Default acceptance threshold. A provider result below it abstains with `LOW_CONFIDENCE`. |
| `READY_ROOM_DECISION_THRESHOLDS` | `{}` | JSON object keyed by decision kind, e.g. `{"intent_routing": 0.7}`. Overrides the default per kind. |
| `READY_ROOM_DECISION_TIMEOUT_SECONDS` | `20` | Per-request deadline, bounded to `0 < t ≤ 120`. A bad value fails at startup. |

Provider confidence is **uncalibrated**. Do not treat the default threshold as
evidence of quality; establish per-kind thresholds with an evaluation set before
claiming production readiness.

`DecisionPolicy.supported_kinds` is deny-by-default and contains only
`intent_routing`. Defining a new `DecisionKind` does not enable it; the use case
must opt its kind into the policy.

## API

- `POST /api/jev/decisions/intent` — `{ "question": "..." }` → routing with
  provenance, or an abstention plus the deterministic fallback.
- `POST /api/jev/ask` — unchanged conversational answer, plus an optional
  `routing` object.
- `GET /api/jev/decisions/status` — availability, provider name/version/kind,
  and detail. Requires `JEV_READ`; returns no secrets.
- `GET /api/jev/decisions/audit` — recent durable audit records for the
  caller's squadron, newest first. Requires `AUDIT_READ` and an ACTIVE
  membership; `limit` is bounded to 200. Each record's `provenance` includes the
  chosen option id (`chosen_value`, a closed-set candidate id or `null`) and the
  provider-reported, uncalibrated `score` (or `null`, distinct from `0.0`). Never
  returns question text, raw context, or principal identifiers.

`routing.audit` reports the write outcome for the evaluation: `persisted`,
`audit_id`, and a bounded `failure` code when the record was not stored. It is
`null` when no provider evaluation occurred (decisioning disabled or no provider
configured). A failed audit never changes the decision.

## Durable audit

Every completed provider evaluation — accepted decisions, abstentions, and
provider timeouts/errors — is submitted for append to an immutable,
squadron-scoped `decision_audit_records` row. The one case with no attempt is a
disabled or unconfigured provider (`provider_name == "none"`): no provider
evaluation occurred, so there is nothing to record and `routing.audit` is
`null`. A write that cannot be persisted is reported as
`audit.persisted = false`, never claimed as durably audited. The record wraps
the already-bounded
`DecisionProvenance`; it stores no question text, raw context value, withheld
value, secret, permission, or principal id. It additionally stores the chosen
option id (`chosen_value`) for a choice decision and the provider-reported,
uncalibrated `score` for a score decision. Both are nullable and additive
(migration v4); a v3 row adopts them as `NULL`. `chosen_value` is a closed-set
identifier validated against the request's offered candidates, and an abstention
or provider error records no `chosen_value`. `score` absence is distinct from a
reported `0.0`. Tenant scope comes from the principal's ACTIVE membership, never
a request field, and reads are tenant-filtered in SQL.

Writes are append-only: the adapter exposes no update path.
`append` is idempotent on `audit_id` and refuses to overwrite an existing id
with different content. Failure semantics are explicit and documented in
[AUDIT-WRITE-FAILURE-SEMANTICS.md](AUDIT-WRITE-FAILURE-SEMANTICS.md); the
short version is that a persistence failure is reported as
`audit.persisted = false` and never alters acceptance or authority. Records are
retained indefinitely by default; the only destructive control is an explicit,
authorized `purge_before` (`squadron:manage`) that deletes whole expired
records and never rewrites provenance.

## Enforcement and accepted behaviours

The write invariant — a decided choice records `chosen_value` and no score, a
decided score records `score` and no chosen value, an abstention records
neither — is defined once (`validate_decision_audit_invariant`) and called from
both `DecisionAuditRecord.create()` and the append-only repository's `append()`,
so no write path can persist an inconsistent new row. `append` re-checks it only
when inserting a new row, never on read or an idempotent re-append. These are
accepted, deliberate behaviours:

- **A legacy decided row with a null `chosen_value` still reads.** A pre-v4 row
  never stored the chosen value, so the row mapper and the direct constructor
  read it back with `chosen_value = NULL`; the stricter "decided ⇒ non-null" rule
  applies only to new writes.
- **`DecisionProvenance` validation runs on read.** An out-of-band row with an
  unknown `decision_type` or an `outcome` other than `decided`/`abstained` fails
  to read. Rows this application writes always satisfy it, so a decision-kind
  rename is a data migration, not just a code change.
- **A v3-shaped table with no v3 ledger row fails closed** at v3 adoption
  (`MigrationSchemaMismatchError`): migration 3 verifies the adopted table against
  the current model, which now includes the v4 columns. The normal upgrade path
  is unaffected because the runner ledgers v3 when it creates the table.
- **No SQL `CHECK` constraint.** The migration policy is forward-only and
  data-preserving, and a `CHECK` would reject existing legacy rows with a decided
  outcome and a `NULL` `chosen_value`, so enforcing it in the schema would
  require rewriting rows. The code boundary is the enforcement point.
- **Closed-candidate membership is enforced at the write boundary.** Each choice
  kind's fixed closed set lives once in `application/dto/decisioning.py`
  (`CHOICE_CLOSED_SETS`), the single source of truth that `INTENT_CANDIDATES`
  also reads. The shared validator rejects a decided choice whose `chosen_value`
  is not a member of that set, at both `DecisionAuditRecord.create()` and
  `append()`, so a directly constructed record cannot store free text. A choice
  kind with no defined closed set fails closed (the row is rejected).
  `DecisionEvaluation.provenance()` remains the production writer and keeps its
  own check against the offered candidates.

## Context minimization

The intent-routing use case sends only the current question, classified
`INTERNAL`, bounded by the field cap. It does not send history, squadron
context, task rows, or documents. A question over the cap is withheld and named
(`OVER_CAP`), not truncated. Withheld fields are named with a reason; their
values are never hashed or recorded. `RESTRICTED` cannot be a ceiling.

## Deadlines

Every `DecisionRequest` carries `timeout_seconds`. An adapter must bound its own
connection and read time to that deadline. Independently, `DecisionService`
enforces the deadline for the caller: `decide` runs in a daemon worker and the
service waits at most the configured deadline, so a blocking provider cannot hang
the request. A worker that outlives the deadline cannot change the completed
evaluation; its answer is discarded as `PROVIDER_ERROR`. Concurrency is capped
(four in-flight calls by default) so a hanging provider cannot spawn unbounded
workers. The deadline used is recorded in provenance as `timeout_seconds`.
Adapters may be invoked from a worker thread and must be thread-safe.

## Limitations

- Only one decision use case is wired: intent routing. Work classification,
  candidate relevance, ranking, and completeness assessment have contract kinds
  but no API yet.
- The `fake` provider is deterministic and useful for tests and local demos; it
  is not an analyser and its confidence is a fixed input.
- There is no evaluation harness or calibration data yet.
- Provenance is append-only evidence: each completed provider evaluation is
  submitted for append to the audit store and read back through
  `GET /api/jev/decisions/audit`. A disabled or unconfigured provider performs
  no evaluation, so nothing is attempted. A write that cannot be persisted is
  reported as `audit.persisted = false`; it is never claimed as durable. The
  store is evidence only and never an authorization input. There is no
  retention job or cryptographic ledger; both are explicit non-goals for this
  release.
- TypeSafe JEV is **not implemented**. The authoritative service contract,
  authentication, and integration mechanism are unverified. Do not invent an
  OpenAI-compatible endpoint for it.

## Tests

```bash
cd backend && python -m pytest -q
```

New coverage: domain contracts and envelope (including deadline bounds), decision
service failure/abstention and late-answer paths, a recording provider proving
above-ceiling context never reaches the wire, fake adapter and registry,
architecture/security boundaries (including a structural check that the decision
contract has no authority field), and an end-to-end API test proving ASK GOOSE
still answers when decisioning is disabled, unconfigured, or failing.
