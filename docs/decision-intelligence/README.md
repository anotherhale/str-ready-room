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
| Infrastructure | `app/decisioning/providers/{base,fake,systemone,registry}.py` | Deterministic offline adapter, live System One adapter, and registry |
| Infrastructure | `app/adapters/persistence/sqlalchemy/` | `decision_audit_records` table, mapper, append-only repository, migration v3 |

The decision core does not import authorization, persistence, FastAPI,
SQLAlchemy, or any vendor SDK. `tests/architecture/test_decisioning_boundaries.py`
enforces that statically.

## Configuration

Decisioning is **off by default**. The conversational provider is configured
separately and is unaffected.

| Variable | Default | Meaning |
|---|---|---|
| `READY_ROOM_DECISION_ENABLED` | `false` | Master switch. Off means every request abstains with `DISABLED`. |
| `READY_ROOM_DECISION_PROVIDER` | `fake` | `fake` (deterministic), `none`/`off`/empty (disabled). `typesafe`/`typesafe_jev`/`typesafe-jev`/`systemone`/`system_one` select the live System One adapter and require both a key and an explicit https endpoint. Unknown names are a configuration error. |
| `READY_ROOM_SYSTEMONE_API_KEY` | _(unset)_ | Bearer key for the live System One adapter. Selecting a live provider without it is a startup error. Also accepted as `READY_ROOM_DECISION_SYSTEMONE_API_KEY` and `DECISIONING_SYSTEMONE_API_KEY`. |
| `READY_ROOM_SYSTEMONE_ENDPOINT` | _(required for a live provider)_ | Explicit `https://` endpoint. There is no vendor default; selecting a live provider without one is a startup error, so a key is never sent to a host the operator did not choose. Also accepted as `READY_ROOM_DECISION_SYSTEMONE_ENDPOINT` and `DECISIONING_SYSTEMONE_ENDPOINT`. |
| `READY_ROOM_SYSTEMONE_MODEL` | `jev-1.13-free` | Model name sent in the request body. Also accepted as `READY_ROOM_DECISION_SYSTEMONE_MODEL` and `DECISIONING_SYSTEMONE_MODEL`. |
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
  membership; `limit` is bounded to 200. Never returns question text, raw
  context, or principal identifiers.

`routing.audit` reports the write outcome for the evaluation: `persisted`,
`audit_id`, and a bounded `failure` code when the record was not stored. It is
`null` when no provider evaluation occurred (decisioning disabled or no provider
configured). A failed audit never changes the decision.

### Advisory distribution

`JevIntentRoutingResponse.distribution` is optional structured evidence: a
mapping from application-owned labels to probabilities. The labels are the
decision kind's candidates — the application, never the provider, chooses them —
and the mapping is bounded to at most 50 entries with each value in `[0.0, 1.0]`
(the domain rejects a reply outside those bounds). It is **advisory only**: it is
never an authorization input, never an acceptance rule, and it never changes the
decision or the fallback. A score-kind answer keeps its distribution
adapter-constrained to the rubric indices and is never rendered in the routing
response; `distribution` is populated only for an accepted choice decision, and
is empty for an abstention or a deterministic fallback.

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
value, secret, permission, or principal id. Tenant scope comes from the
principal's ACTIVE membership, never a request field, and reads are
tenant-filtered in SQL.

Writes are append-only: the adapter exposes no update path.
`append` is idempotent on `audit_id` and refuses to overwrite an existing id
with different content. Failure semantics are explicit and documented in
[AUDIT-WRITE-FAILURE-SEMANTICS.md](AUDIT-WRITE-FAILURE-SEMANTICS.md); the
short version is that a persistence failure is reported as
`audit.persisted = false` and never alters acceptance or authority. Records are
retained indefinitely by default; the only destructive control is an explicit,
authorized `purge_before` (`squadron:manage`) that deletes whole expired
records and never rewrites provenance.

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
- TypeSafe / System One (JEV) is implemented as an optional adapter at
  `backend/app/decisioning/providers/systemone.py`, selected by
  `READY_ROOM_DECISION_PROVIDER=typesafe|systemone` with both a key
  (`READY_ROOM_SYSTEMONE_API_KEY`) and an explicit https endpoint
  (`READY_ROOM_SYSTEMONE_ENDPOINT`) present. It is off by default and fails
  closed (startup error) if selected without either. `docker-compose.yml`
  passes those variables through to the backend and `.env.example` documents
  them; both keep the defaults, so the demo stack runs with decisioning off.
  There is no vendor default
  endpoint, and redirects are not followed, so the bearer key is never sent to a
  host the operator did not choose. The wire contract (HTTPS `POST` →
  `{"answers": {...}}` with `choice`/`score` shapes) was verified against the
  live service before the adapter was written; do not invent an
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

The System One adapter has its own contract tests in
`tests/unit/adapters/decisioning/test_systemone_provider.py`. They drive a
recording transport with real bytes and assert what leaves (endpoint, bearer key,
approved prose only), what comes back (each answer shape mapped onto `Decision`),
what fails closed (non-object payloads, wrong answer kind, missing/non-numeric
score or confidence, list-shaped probabilities, out-of-contract score-probability
keys, non-200, transport errors, oversized and bad JSON all become an abstention
with the correct reason), and that the credential never escapes `repr`. A
loopback probe covers the stdlib transport's redirect refusal, HTTP-error body,
and response cap.
