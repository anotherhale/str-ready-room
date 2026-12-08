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
| Application | `app/application/services/decision_audit.py` | Audit write after evaluation, scoped read, failure status |
| Domain | `app/domain/decisioning/audit.py` | Immutable `DecisionAuditRecord`, append-only invariants |
| Application | `app/application/ports/decision_audit.py` | `DecisionAuditPort` (append, scoped list/count, retention) |
| Infrastructure | `app/decisioning/providers/{base,fake,registry}.py` | Deterministic offline adapter and registry |
| Infrastructure | `app/adapters/persistence/sqlalchemy/repositories.py` | `SqlAlchemyDecisionAuditRepository` over `decision_audit_records` |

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

`routing.source` is `decision` (accepted) or `abstained` (no usable provider
opinion; the deterministic fallback intent is used). `routing.intent` is
always populated.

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

## Durable decision audit (Issue #166)

The audit store is evidence, not authority. It records the same bounded
provenance the API returns and has nowhere to put raw context, prompt text,
secrets, credentials, or a principal. A decision is never re-run, changed, or
authorized from an audit record.

**Append-only contract.** `DecisionAuditRecord` is frozen and has no mutator.
The `DecisionAuditPort` exposes `append`, scoped `list`/`count`, and
`delete_recorded_before` only. Retention removes whole records older than a
configured window; it never rewrites one. `append` is idempotent on
`decision_id`, so a retried write returns the stored record instead of creating
a duplicate.

**Audit-write failure semantics** (design gate, decided before implementation):

- A provider response is not a completed application evaluation, and neither is
  an evaluation whose audit record failed to persist.
- Audit persistence happens **after** the evaluation is finalised, through
  `DecisionAuditPort`, and is wrapped so it can never raise into the decision
  path. Its failure never changes the decision, the abstention reason, task
  state, or authority.
- The evaluation reports an explicit audit status: `PERSISTED` (with
  `audit_record_id`), `FAILED` (with a bounded error code), or
  `SKIPPED_DISABLED`. The API never claims durable auditing when persistence
  failed, and a record is never silently dropped.
- The response still returns the in-band provenance, so the caller can explain
  the decision even when the durable write failed.
- One bounded retry is attempted on a transient storage error. A retry reuses
  the same `decision_id`, so the adapter deduplicates instead of duplicating.
- **Strict mode.** `READY_ROOM_DECISION_AUDIT_REQUIRED=false` is the default:
  a failed write is reported `FAILED` and emitted as telemetry. When set to
  `true`, an audit failure downgrades the result to an abstention with reason
  `audit_unavailable` — the caller never receives an unaudited decision. Failing
  closed here means "no decision", never "allow".
- `SKIPPED_DISABLED` covers a disabled or unconfigured store. ASK GOOSE keeps
  answering, exactly as it does when decisioning itself is disabled.
- A failed audit write is logged as a structured `decision_audit_write_failed`
  event. It is an operational signal, not an authorization or workflow gate.
- Retention is a separate maintenance path. It deletes whole records older than
  a configured number of days and never mutates one; the deletion itself is
  logged.

**Tenant scope.** Records carry `squadron_id` and `recorded_at`. Reads are
filtered by `squadron_id` resolved from the authenticated principal, never from
a request field, and require `audit:read`. A record outside the caller's
squadron is not found; it never confirms existence.

**Status.** Issue #166 is implemented end to end: immutable record, port,
squadron-scoped append-only SQLAlchemy repository, forward-only migration
(version 3, `decision_audit_records`), use-case wiring with the failure
semantics above, and `GET /api/jev/decisions/audit` behind `audit:read` with
bounded paging. What remains is the retention maintenance caller (the port
method exists, no scheduler invokes it) and independent review.

## Limitations

- Only one decision use case is wired: intent routing. Work classification,
  candidate relevance, ranking, and completeness assessment have contract kinds
  but no API yet.
- The `fake` provider is deterministic and useful for tests and local demos; it
  is not an analyser and its confidence is a fixed input.
- There is no evaluation harness or calibration data yet.
- Provenance is returned per decision **and** retained durably when the audit
  store is enabled (Issue #166). Retention has no scheduler caller yet, so
  records accumulate until one is added.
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
