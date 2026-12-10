# ADR-013: Decision intelligence as a separate, advisory capability

- **Status:** Accepted (Phases 1-3 implemented; Phase 4 TypeSafe / System One
  adapter implemented 2026-12-09, pending live credential in deployment)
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

### 8. TypeSafe / System One (JEV) adapter

`DecisionKind` includes choice, relevance, completeness, and risk score kinds so a
vendor adapter can sit behind `DecisionProvider`. As of 2026-12-09 a concrete
adapter exists at `app/decisioning/providers/systemone.py`; it was built only
after the service contract, authentication scheme, and integration mechanism
were verified against the live service (a `POST` returning `{"answers": {...}}`
with `choice` and `score` shapes). It is registered by
`build_decision_provider` for the names `typesafe`, `typesafe_jev`,
`typesafe-jev`, `systemone`, and `system_one`.

The adapter:

- receives only an approved `DecisionRequest` (no principal, repository,
  connection, or authority) and sends only `request.state.text` plus a typed
  question — never the raw context;
- honours `DecisionRequest.timeout_seconds` and maps a timeout, transport error,
  or non-200 to `PROVIDER_ERROR`, and a malformed or off-contract reply to
  `MALFORMED_OUTPUT` (a reply that fails domain validation, such as duplicate
  probability labels, is malformed, not a transport error);
- does not follow redirects, so a 30x becomes `PROVIDER_ERROR` instead of
  replaying the bearer key to another host or over plaintext;
- maps the native `choice` and `score` answers (and their probability
  distributions) onto the vendor-neutral `Decision`, keeping labels and rubrics
  application-owned;
- never exposes the credential in `repr`, a message, or a log line.

Selecting a live provider requires **both** a credential and an explicit
`https` endpoint. A missing key, a missing or non-https endpoint, or a key set
while the provider is not live is a startup configuration error (the adapter
fails closed; there is no silent fallback to the offline provider). There is no
vendor default endpoint: a key is never sent to a host the operator did not
choose. Secret-bearing settings are typed `SecretStr` and the cross-field check
runs in `build_decision_provider` as a message-only error, so no secret can
reach a startup traceback. Decisioning remains **off by default**; the adapter
is inert unless `READY_ROOM_DECISION_PROVIDER` selects it. The earlier "blocked,
not assumed" position is superseded by this implementation; the requirement it
protected — never invent an unverified endpoint — still holds.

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
- TypeSafe / System One is an implemented, optional adapter that is off by
  default, not a hard dependency.

## Open questions

- Which decision kinds earn their place after intent routing is evaluated?
- What evaluation set establishes calibrated thresholds per kind?
- Does the operator UI need to surface routing/abstention, or is the API field
  sufficient for the first release?
- ~~Which TypeSafe JEV integration mechanism is authoritative (HTTP, gRPC,
  message bus, library)?~~ Resolved 2026-12-09: an HTTPS `POST` JSON contract with
  a bearer key, implemented in `app/decisioning/providers/systemone.py`.
