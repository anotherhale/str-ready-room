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
references. For a choice decision it also records the accepted option id
(`chosen_value`), validated against the closed candidate set the provider was
offered; for a score decision it records the provider-reported `score`, which is
**uncalibrated**. A reported `0.0` is distinct from an absent score (`NULL`). It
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

### 9. Durable decision audit (Issue #166)

Provenance is returned on the decision result and API response, and every
completed provider evaluation — including abstentions and provider
timeouts/errors — is submitted for append to a durable, squadron-scoped audit
store; a failed append is reported as `audit.persisted = false` and is never
claimed as durable. The one case with no audit attempt is the disabled or
unconfigured provider (`provider_name == "none"`): no provider evaluation
occurred, so there is nothing to record. The
record is built from the same bounded `DecisionProvenance`, so it never contains
raw context, secrets, prompts, or a principal identifier. Provenance remains
evidence and never an authority input.

**Chosen value and score (Issue #173, migration v4).** The durable row also
stores what was chosen: `chosen_value` is the accepted option id for a choice
decision and `score` is the provider-reported value for a score decision. Both
are nullable, additive columns added by forward-only migration v4; a v3 row keeps
its data and adopts them as `NULL`. `chosen_value` is a closed-set identifier —
it must be one of the request's offered candidates (or the kind's fixed set) and
is never arbitrary provider text. An `ABSTAINED` or provider-error row records no
`chosen_value`. A decided choice decision records `chosen_value`; a decided score
decision records `score`. `score` is uncalibrated and `NULL` is distinguishable
from a reported `0.0`.

**Enforcement and accepted behaviours.** The invariant — a decided choice records
`chosen_value` and no score, a decided score records `score` and no chosen value,
an abstention records neither — is defined once in a shared validator
(`validate_decision_audit_invariant`) and called from both
`DecisionAuditRecord.create()` and `SqlAlchemyDecisionAuditRepository.append()`,
so no write path can persist an inconsistent *new* row. The repository call is a
second line of defence: it runs only when inserting a new row, never on read and
never on an idempotent re-append of an existing row. The following are accepted,
deliberate behaviours:

- **The read path tolerates a legacy decided row with a null `chosen_value`.**
  A pre-v4 row never stored the chosen value, so the direct constructor and the
  row mapper must read it back with `chosen_value = NULL` rather than reject it.
  The stricter "decided ⇒ non-null" rule applies only to new writes.
- **`DecisionProvenance` validation runs on read.** `row_to_decision_audit`
  builds a `DecisionProvenance` directly, so an out-of-band row with an unknown
  `decision_type` or an `outcome` other than `decided`/`abstained` now fails to
  read. Rows written by this application always satisfy this. A decision-kind
  rename is therefore a **data migration**, not merely a code change.
- **A v3-shaped table with no v3 ledger row fails closed.** Migration 3 verifies
  an adopted `decision_audit_records` table against the current model, which now
  includes the v4 columns. A hand-provisioned table shaped like v3 but missing a
  v3 ledger entry is rejected with `MigrationSchemaMismatchError` rather than
  silently adopted. The normal upgrade path is unaffected because the runner
  ledgers v3 when it creates the table.
- **There is no SQL `CHECK` constraint, by design.** The project's migration
  policy is forward-only and data-preserving (AGENTS.md "Persistence"). A `CHECK`
  encoding the invariant would reject existing legacy rows that carry a decided
  outcome with a `NULL` `chosen_value`, so enforcing it in the schema would
  require rewriting rows. The code boundary is the enforcement point; the schema
  is not.
- **Closed-candidate membership is enforced at the write boundary.** Each choice
  kind's fixed closed set is defined once in `application/dto/decisioning.py`
  (`CHOICE_CLOSED_SETS`), which is the single source of truth that
  `INTENT_CANDIDATES` also reads. The shared validator checks that a decided
  choice's `chosen_value` is a member of that set, so both
  `DecisionAuditRecord.create()` and the repository's `append()` reject an
  unoffered value; a directly constructed record cannot store free text. A choice
  kind with **no** defined closed set fails closed — the row is rejected — so a
  future kind cannot silently reintroduce an unbounded value.
  `DecisionEvaluation.provenance()` remains the production writer and keeps its
  own check against the request's offered candidates.

**Audit-write failure semantics (design gate, Issue #166).** The decision and
the audit outcome are reported separately. A failed append never changes the
decision, never turns an abstention into a decision, and never grants
authority. The response reports `audit.persisted` explicitly; a caller can
never mistake an unwritten record for a durable one. Failure is logged with the
failure code, decision type, and correlation id only — never the question,
context values, or principal. Appends are idempotent on `audit_id`; an existing
id with different content is a conflict, never an overwrite. Reads require
`audit:read` and are tenant-filtered. Records are retained indefinitely by
default; the only destructive control is an explicit, authorized
`purge_before` (`squadron:manage`) that deletes whole expired records and never
rewrites provenance. The full rationale is in
[decision-intelligence/AUDIT-WRITE-FAILURE-SEMANTICS.md](../decision-intelligence/AUDIT-WRITE-FAILURE-SEMANTICS.md).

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
