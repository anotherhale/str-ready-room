# ADR-013: Decision intelligence as a separate, advisory capability

- **Status:** Accepted (Phase 1-3 implemented; Phase 4 blocked)
- **Date:** 2026-12-07
- **Supersedes:** none
- **Related:** ADR-004 (authorization), ADR-006 (scope), ADR-009 (Jev provider and
  context)
- **Inspection:** [`docs/decision-intelligence/INSPECTION_REPORT.md`](../decision-intelligence/INSPECTION_REPORT.md)

## Context

ASK GOOSE (code name `jev`) today has one intelligence contract: a provider-
neutral **conversational** port that accepts bounded messages and returns free
text, which the application grounds, cites, and converts into reviewable
proposals. The patterns in `anotherhale/bluestaq-notes` add a second, different
capability: a **decision** provider that returns a bounded, typed judgment
(choice, score, confidence, abstention) over a deliberately small context
envelope.

Mixing the two would let a generative model's free-form output stand in for a
structured judgment, and would blur the line between "the model said" and "the
application decided". It would also make ASK GOOSE depend on a particular vendor
or on a decision engine being reachable.

## Decision

### 1. Two ports, two capabilities

| Capability | Port | Output | Owner |
|---|---|---|---|
| Conversational | `application/ports/ai.py` (`JevProvider`) | Free text + tool calls | ADR-009 |
| Decision | `application/ports/decisioning.py` (`DecisionProvider`) | `Decision` or explicit abstention | this ADR |

They have independent request/response models, configuration
(`READY_ROOM_JEV_PROVIDER` vs `READY_ROOM_DECISION_PROVIDER`), composition-root
wiring, and tests. Neither imports the other.

`JevProvider` keeps its name. Renaming it to `ConversationProvider` was assessed
and rejected for this increment: it is referenced across ADR-009, the AI adapter
package, the context assembler, the conversation service, the proposal service,
the API, the frontend, and their tests. A rename would be a large, mechanical
diff with no behavioural benefit and would obscure the decisioning change during
review. The distinction is documented in the port docstring and in this ADR;
`DecisionProvider` is reserved for structured decisioning. If a future change
touches those files for another reason, the rename can be done then.

### 2. The authority boundary is unchanged

A `DecisionProvider` is **advisory**. It receives a bounded question and an
approved context envelope. It never receives a principal, permission,
repository, unit of work, connection string, or application service. It cannot:

- grant a permission or bypass `AuthorizationPort`;
- execute an action, mutate a task, or change an assignment;
- override a deterministic rule (urgency, recurrence, ownership, scope);
- approve its own proposal;
- establish a fact absent from authoritative data.

Every result is validated by application-owned code before it is used. The
`JevDecisionService` checks `JEV_READ` **before** building the envelope and
calling the provider; the decision service then validates shape, kind, offered
candidates, confidence, and policy before accepting anything.

### 3. Abstention is a first-class result

`DecisionOutcome` is `DECIDED` or `ABSTAINED`. An abstention must name one of:

`DISABLED`, `PROVIDER_ERROR`, `MALFORMED_OUTPUT`, `LOW_CONFIDENCE`,
`INSUFFICIENT_CONTEXT`, `UNSUPPORTED_DECISION`, plus `PROVIDER_REFUSED` for an
explicit refusal from a provider that is working.

A provider failure, malformed payload, wrong kind, unoffered choice, or invalid
confidence is converted to an abstention — never to a positive decision. The
caller always has a deterministic fallback (for intent routing, a visible keyword
map). ASK GOOSE therefore works with decisioning disabled, unconfigured, or
unavailable.

### 4. Application owns confidence acceptance

The provider reports `confidence` in `[0, 1]`; the application owns the
threshold. `DecisionPolicy` resolves a threshold per `DecisionKind`, with a
configurable default (`READY_ROOM_DECISION_MIN_CONFIDENCE`) and per-kind
overrides (`READY_ROOM_DECISION_THRESHOLDS`, JSON keyed by decision kind).
`supported_kinds` is deny-by-default: it contains only `INTENT_ROUTING` until a
new use case deliberately opts its kind in, so defining a contract kind does not
silently enable it.
Provider confidence is treated as **uncalibrated**: the shipped default is a
starting point, not evidence. Every result records the threshold and
`policy_version` used. Production thresholds require evaluation evidence.

A decision is also time-bounded. `DecisionRequest.timeout_seconds` (default 20 s,
bounded to 120 s) is the adapter's deadline. `DecisionService` enforces it for
the caller: `decide` runs in a daemon worker and the service waits at most that
deadline, so a blocking provider cannot hang the request. A worker that outlives
the deadline can never change the completed evaluation; its answer is discarded
as `PROVIDER_ERROR`. Concurrency is capped (four in-flight calls by default) so a
hanging provider cannot spawn unbounded workers. The adapter must still bound its
own connection and read time; this is defense in depth. Adapters may be invoked
from a worker thread and must be thread-safe.

### 5. Context is minimized before transmission

`ContextEnvelope` is built from explicitly classified fields:

- a field above the request's `classification_ceiling` is withheld
  (`ABOVE_CEILING`) and never enters the hash or the approved state;
- a field whose value exceeds the per-field cap is withheld (`OVER_CAP`) and
  named, not hashed;
- only permitted fields contribute to the canonical SHA-256 context hash;
- canonicalization uses the same control-character normalization as the outbound
  state, so the digest describes what actually travelled;
- `RESTRICTED` can never be a ceiling (it must never leave the boundary);
- withheld names and reasons are recorded in provenance, values are not.

**A hash is not declassification.** Hashing a sensitive value and disclosing the
digest is still disclosure of a derived identifier; only fields authorized for
inclusion are hashed.

The decision path builds its own envelope. It never reuses the conversational
context. The first use case sends only the current question, `INTERNAL`, bounded
by the field cap; a question over the cap is withheld and named, not truncated.

### 6. Provenance is recorded, never raw context

`DecisionProvenance` records: decision type, context hash, schema and ceiling,
provider and version, contract version, confidence, threshold, policy version,
deadline, outcome, abstention reason, latency, correlation id, excluded and
over-cap field names with their withholding reasons, and application resource
references. It
never records field values, message text, secrets, or a principal.

### 7. First use case: intent routing

`POST /api/jev/decisions/intent` and the `routing` field on
`POST /api/jev/ask` expose one bounded use case. The provider chooses among a
fixed candidate set (`administrative_load`, `streamline`, `delegation`,
`capacity`, `overview`). A decided, offered candidate is used; anything else
falls back to the deterministic map. Routing improves presentation only. It does
not select a tool, a query, a filter, an identity, or a proposal type.

`GET /api/jev/decisions/status` reports availability without exposing secrets.
Decisioning is **off by default** (`READY_ROOM_DECISION_ENABLED=false`).

### 8. TypeSafe JEV is blocked, not assumed

`DecisionKind` includes choice, relevance, completeness, and risk score kinds so a
future TypeSafe JEV adapter can sit behind `DecisionProvider`. No adapter is
implemented. The authoritative service contract, authentication scheme, and
integration mechanism have not been verified; inventing an OpenAI-compatible
chat endpoint would violate the governing principle. `typesafe`,
`typesafe_jev`, and `systemone` are explicit configuration errors with a message
that the contract is unverified. When access and documentation exist, the adapter
belongs in `app/decisioning/providers/`, must honour
`DecisionRequest.timeout_seconds` for connection and read time, must map
timeouts and transport errors to `PROVIDER_ERROR`, and must pass conformance and
live tests before this ADR's Phase 4 is marked complete.

### 9. Durable decision audit is a follow-up (Issue #166)

Provenance is currently returned on the decision result and API response; it is
not persisted. A durable, append-only decision audit store is deliberately
separate work tracked in
[Issue #166](https://github.com/anotherhale/str-ready-room/issues/166). It must
record the same bounded provenance (never raw context, secrets, or a principal),
survive restarts, and remain queryable without becoming an authority input.
Until it lands, provenance is auditable per response but not retained by the
application.

#### Addendum — the store as built (Issue #166)

The follow-up has landed, and the shapes it committed to are these.

- **Record.** `DecisionAuditRecord` is a frozen domain dataclass: decision id,
  squadron id, recorded-at instant, decision type, context hash and schema
  version, classification ceiling, provider and contract versions, confidence,
  threshold and policy version, timeout, outcome, abstention reason,
  correlation id, latency, and the *names and reasons* of withheld or capped
  context fields. It has no field for raw context, prompt text, secrets,
  credentials, or a principal.
- **Port.** `DecisionAuditPort` offers `append`, squadron-scoped `list` and
  `count`, and `delete_recorded_before` for retention. There is no update path,
  and `append` is idempotent on `decision_id`.
- **Adapter and schema.** `SqlAlchemyDecisionAuditRepository` over
  `decision_audit_records`, with `squadron_id`-leading indexes, added by the
  forward-only migration version 3 (create-if-absent; no row is rewritten).
- **Write path.** `DecisionAuditService` records after the evaluation is
  finalised, resolving the squadron from the authenticated principal, with one
  bounded retry that reuses the same `decision_id`. A failure never raises into
  the decision path and never changes the outcome.
- **Honest status.** The routing result reports `audit_status` as `persisted`,
  `failed`, or `skipped_disabled`, with `audit_record_id` on success and a
  bounded `audit_error` code on failure. Strict mode
  (`READY_ROOM_DECISION_AUDIT_REQUIRED=true`) downgrades a failed write to an
  `audit_unavailable` abstention rather than returning an unaudited decision.
- **Read path.** `GET /api/jev/decisions/audit` requires `audit:read`
  (administrator-only), filters by the principal's squadron in SQL, and pages
  with bounded `limit`/`offset`. A record outside the caller's squadron is not
  found.
- **Not built.** No scheduler invokes retention yet, and the audit store is
  still not an input to any decision, permission, or workflow.

## Consequences

- ASK GOOSE can answer and propose with decisioning disabled; the routing field
  simply reports `DISABLED`.
- A new decision kind requires: a `DecisionKind` member, a narrow contract, the
  minimum authorized context, application-owned validation, a fallback, a
  threshold, and tests. It does not require a new vendor.
- The decision core cannot import authorization or persistence, and cannot
  mutate state; architecture tests enforce this statically and the integration
  test asserts task state is unchanged after a decision.
- Provider confidence is not trusted as calibrated; thresholds are policy, not
  provider claims.
- TypeSafe JEV remains a future adapter, not a dependency.

## Open questions

- Which decision kinds earn their place after intent routing is evaluated?
- What evaluation set establishes calibrated thresholds per kind?
- Does the operator UI need to surface routing/abstention, or is the API field
  sufficient for the first release?
- Which TypeSafe JEV integration mechanism is authoritative (HTTP, gRPC,
  message bus, library)?
