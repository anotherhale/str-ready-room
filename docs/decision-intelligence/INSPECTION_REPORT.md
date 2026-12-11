# Inspection report: Bluestaq decisioning patterns → ASK GOOSE

Status: complete. This report precedes implementation; it records what was
inspected, what will be reused, what will be added, and what is deliberately
deferred.

> **Update 2026-12-09:** the TypeSafe / System One adapter this report describes
> as deferred is now implemented at
> `backend/app/decisioning/providers/systemone.py`, after the live contract was
> verified. Statements below that call it "blocked" or "not implemented" record
> the position at inspection time; the current behaviour is documented in
> [ADR-013 §8](../adr/ADR-013-decision-intelligence.md) and
> [README](README.md).

## 1. Existing READY ROOM abstractions to reuse

| Abstraction | Location | Reuse |
|---|---|---|
| Conversational provider port | `backend/app/application/ports/ai.py` (`JevProvider`) | Keep as the **conversational/generative** contract. It is not a decision contract and will not be overloaded. |
| Provider registry pattern | `backend/app/ai/providers/registry.py` | Mirror for `build_decision_provider`: one composition point, unknown name is a startup error, offline default. |
| Deterministic second adapter pattern | `backend/app/ai/providers/fake.py` | Mirror with `FakeDecisionProvider`: a real adapter, deterministic, credential-free, honest abstention. |
| Scoped context read path | `JevContextAssembler`, `SquadronRepository.get_roster`, `TaskRepository.list` | Reuse the *authorization approach* (scope criteria resolved from the principal, filtering in SQL). Do **not** reuse the broad conversational envelope for decisioning. |
| Authorization and clock ports | `application/ports/identity.py`, `application/ports/clock.py` | Injected into the ASK GOOSE use case only; never into the decision provider or evaluator. |
| Domain errors | `domain/shared/errors.py` (`ValidationError`) | Reuse for contract violations; no new error hierarchy. |
| Architecture test conventions | `backend/tests/architecture/test_boundaries.py` | Extend with static import/AST checks. |
| ADR-009 invariants | `docs/adr/ADR-009-jev-provider-context.md` | Preserve: model untrusted, provider carries no authority, no provider failure changes task state, context is a scoped read path. |

## 2. Gaps in the current ASK GOOSE architecture

1. **One port for two capabilities.** `JevProvider` is a free-form chat port.
   There is no typed, bounded judgment contract, so a provider cannot be asked
   "which intent is this?" or "how complete is this context?" with a schema the
   application can validate.
2. **No classification ceiling.** `JevContext` has record caps and a character
   budget, but no per-field `DataClassification`, no maximum ceiling, and no
   recorded withholding reasons. Conversational authorization is not decision
   authorization.
3. **No abstention vocabulary.** Provider failure currently becomes an
   `unavailable` answer. There is no first-class `ABSTAINED` outcome or reasons
   such as `DISABLED`, `LOW_CONFIDENCE`, `MALFORMED_OUTPUT`, `INSUFFICIENT_CONTEXT`,
   or `UNSUPPORTED_DECISION`.
4. **No confidence policy.** The application has no per-decision acceptance
   threshold, no policy version, and no record of the threshold used.
5. **No decision provenance.** The API records `provider` and `provider_kind`,
   but not decision type, context hash/schema, contract version, confidence,
   threshold, latency, correlation id, or withheld field names.
6. **No neutrality tests for decisioning.** Existing boundary tests do not prove
   that a decision provider cannot reach authorization/persistence or that
   conversational and decision providers stay independent.
7. **Naming ambiguity.** `JevProvider` conflates the generative provider with
   TypeSafe JEV decisioning. A rename is possible but would churn every import in
   PR #164's open branch for no behavioural gain.

## 3. Proposed changes and exact locations

### Domain (pure, stdlib only)

- `backend/app/domain/decisioning/context.py` — `DataClassification`,
  `WithholdingReason`, `ContextField`, `ContextEnvelope`, `ContextHash`,
  `ApprovedState`, bounded canonicalization. Only fields at or below the ceiling
  enter the hash and the approved state.
- `backend/app/domain/decisioning/decision.py` — `DecisionKind` (closed),
  `DecisionOutcome`, `AbstentionReason`, `DecisionRequest`, `Decision`,
  `validate_against`, provider name/version validators, bounds.
- `backend/app/domain/decisioning/__init__.py` — public exports.

### Application

- `backend/app/application/ports/decisioning.py` — `DecisionProvider` protocol
  (`name`, `version`, `decide`). Imports only the domain contract.
- `backend/app/application/dto/decisioning.py` — `DecisionPolicy`,
  `DecisionEvaluation`, `DecisionProvenance`, `DecisionStatus`.
- `backend/app/application/services/decision_service.py` — `DecisionService`:
  disabled/unsupported/abstention/threshold/validation policing. No
  authorization, persistence, or adapter imports.
- `backend/app/application/services/jev_decisions.py` — first ASK GOOSE use case
  (intent routing). Authorizes `jev:read`, builds a **minimal** envelope from the
  current question only, calls `DecisionService`, applies a deterministic
  keyword fallback, returns an `IntentRouting` DTO.
- `backend/app/application/dto/jev.py` — add optional `IntentRouting` and
  `routing` on `JevAnswer`.
- `backend/app/application/services/jev_conversation.py` — attach routing
  provenance; a decisioning failure can never fail `/ask`.

### Adapters / composition

- `backend/app/decisioning/providers/base.py` — contract re-exports.
- `backend/app/decisioning/providers/fake.py` — deterministic
  `FakeDecisionProvider` (stable lexical choice, midpoint score, low default
  confidence so a real threshold abstains).
- `backend/app/decisioning/providers/registry.py` — `build_decision_provider`;
  `typesafe`/`systemone` names select the live System One adapter and fail closed
  at startup unless both an API key and an explicit https endpoint are configured;
  unknown names are configuration errors.
- `backend/app/config.py` — `decision_enabled` (default `False`),
  `decision_provider` (default `fake`), `decision_min_confidence`,
  `decision_thresholds` (JSON map, per kind), `decision_policy_version`.
- `backend/app/composition.py` — wire provider, policy, `DecisionService`, and
  the ASK GOOSE decision use case.

### API

- `backend/app/schemas/requests/__init__.py` — `JevIntentRequest`.
- `backend/app/schemas/responses/__init__.py` — routing and provenance response
  models; add optional `routing` to `JevAnswerResponse`.
- `backend/app/api/routers/jev.py` — include `routing` on `/ask`; add
  `POST /api/jev/decisions/intent` for a direct, auditable intent decision.

### Tests

- `tests/unit/domain/test_decisioning.py`
- `tests/unit/domain/test_decisioning_context.py`
- `tests/unit/application/test_decision_service.py`
- `tests/unit/adapters/decisioning/test_fake_provider.py`
- `tests/unit/adapters/decisioning/test_registry.py`
- `tests/architecture/test_decisioning_boundaries.py`
- `tests/integration/test_jev_decisions.py`

### Documentation

- `docs/adr/ADR-013-decision-intelligence.md` (architecture decision).
- `docs/decision-intelligence/README.md` (configuration, limitations, TypeSafe
  status).
- `AGENTS.md` — durable invariants.

## 4. Conflicts with existing domain or security conventions

| Conflict / risk | Resolution |
|---|---|
| Renaming `JevProvider` would touch PR #164's open branch and every import. | **Do not rename.** Keep `JevProvider` as the conversational provider and document the distinction; introduce `DecisionProvider` for structured decisioning. |
| `JevContext` is broad (roster, tasks, history) and has no classification. | **Do not reuse it for decisioning.** Build a separate `ContextEnvelope` with per-field classification and a ceiling. The conversational path remains unchanged. |
| `domain/` purity: no framework, ORM, or transport imports. | Decisioning domain uses only `hashlib`, `json`, `re`, `dataclasses`, `enum`, `typing`, `__future__`. |
| Application services must not import concrete adapters. | `DecisionService` receives a `DecisionProvider` by constructor; only `composition.py` imports `app.decisioning.providers`. |
| SQLAlchemy confined to the persistence adapter. | No persistence in decisioning. Provenance is returned in the response, not written by the provider. |
| A digest of sensitive content is still a fingerprint. | Above-ceiling fields are **absent from the canonical form**, so they cannot influence the hash or the approved state; their names are recorded as withheld. |
| Provider confidence may be uncalibrated. | Thresholds are application-owned, per kind, configurable, versioned, and recorded. Defaults are provisional. |
| TypeSafe JEV is not an OpenAI-compatible chat API. | An adapter is implemented at `backend/app/decisioning/providers/systemone.py`. The registry selects it only when an API key and an explicit https endpoint are configured; there is no vendor default endpoint and redirects are not followed. |
| PR #164 is open on `ai-dev`. | Work continues on a dependent branch cut from `ai-dev`; PR #164 is not rewritten. |

## 5. Work deliberately deferred

1. ~~**TypeSafe JEV adapter**~~ — implemented 2026-12-09 at
   `backend/app/decisioning/providers/systemone.py` after the live HTTPS `POST`
   contract was verified. It is optional and off by default, and requires an
   operator-supplied https endpoint plus a credential.
2. **HTTP/MCP decision transports** — no real provider is configured; the fake
   is sufficient for Phase 1 and keeps the demo offline.
3. **Rename of `JevProvider`** — deferred to avoid churn in open PR #164.
4. **Additional decision use cases** (work classification, relevance, ranking,
   completeness) — contracts support them; only intent routing is wired and
   validated first.
5. **Durable decision audit table** — provenance is recorded on the decision
   result and API response; a migration/audit store is tracked separately in
   [Issue #166](https://github.com/anotherhale/str-ready-room/issues/166).
6. **Frontend decision UI** — `/ask` returns routing provenance; displaying it
   is a small follow-up once the backend contract is reviewed.
7. **Automatic proposal generation from decisions** — decisions remain advisory;
   the existing proposal review path is unchanged.

## 6. Acceptance mapping

| Requirement | Where it is satisfied |
|---|---|
| Distinct contracts | `ports/ai.py` (conversational) vs `ports/decisioning.py` (decision) |
| ASK GOOSE works without a live decision provider | `decision_enabled=False` default; deterministic fallback in `JevDecisionService` |
| Bounded, typed, validated, auditable decisions | domain contract + `DecisionService` + `DecisionProvenance` |
| Explicit abstention | `DecisionOutcome.ABSTAINED` + `AbstentionReason` |
| Classification/context minimization before calls | `ContextEnvelope` ceiling and withheld names |
| Application-owned acceptance policy | `DecisionPolicy` per-kind thresholds + policy version |
| Decisioning cannot authorize or execute | no authorization/persistence imports in the decisioning core; architecture tests |
| Existing ASK GOOSE tests pass | `/ask` path unchanged except additive `routing` metadata |

## 7. Implementation outcome (post-report)

Implemented on `feature/decision-intelligence` (dependent on `ai-dev`; PR #164
untouched):

- Phase 1-3 contracts, `DecisionService`, deterministic fake adapter, registry,
  intent-routing use case, API wiring, and docs.
- `GET /api/jev/decisions/status` was added beyond the initial API sketch so
  operators can see whether decisioning is available without asking a question.
- An over-cap question is **withheld** (`OVER_CAP`), not silently truncated; the
  fake provider abstains when the approved state is empty, and the deterministic
  fallback still routes the question.
- Verification after reconciliation and review fixes: `426 passed` backend;
  `41 passed` frontend; frontend build succeeded; repository-wide `ruff` and
  `mypy` clean.
- PR #164 (`ai-dev`) was reconciled with `main`, its mypy/ruff failures were
  fixed, and its CI is green. PR #165 remains the dependent decision-intelligence
  change and does not rewrite #164.
- TypeSafe JEV is **implemented** as an optional, off-by-default adapter at
  `backend/app/decisioning/providers/systemone.py`. `typesafe`/`typesafe_jev`/
  `systemone` select it only with both a credential and an explicit https
  endpoint; a missing key or endpoint is a startup configuration error.

## 8. Audit addendum

The implementation was re-inspected against the directive after the first
commit. Findings and follow-up changes:

- **Caller wait is now bounded, not just the answer.** `DecisionRequest` carries
  `timeout_seconds` (default 20 s, bounded to 120 s). `DecisionService` invokes
  `decide` in a daemon worker and waits at most that deadline, so a blocking
  provider cannot hang the request; a worker that outlives the deadline cannot
  change the completed evaluation and is discarded as `PROVIDER_ERROR`. In-flight
  calls are capped at four so a hanging provider cannot spawn unbounded workers.
  The adapter contract still requires the deadline for connection/read time, and
  adapters must be thread-safe. A bad setting fails at startup
  (`READY_ROOM_DECISION_TIMEOUT_SECONDS`). Tests cover a blocking provider, a
  late worker, capacity exhaustion, and the invalid-limit case.
- **Authority boundary is structural, not conventional.** Added architecture
  tests asserting the decision contract has no authority-shaped field, the port
  is one method wide (`decide`, `name`, `version`), and the decision core never
  imports the conversational port.
- **Context minimisation is tested at the wire.** A recording provider proves an
  above-ceiling value is absent from the approved state and from the hash, and is
  named only in the exclusion list.
- **No new dependencies.** The decisioning core remains stdlib-only.
- **Lint/type status is clean repository-wide.** The pre-existing mypy and ruff
  failures were fixed on PR #164 before this branch merged it. `ruff check app
  tests` and `mypy app` pass on the reconciled branch. Two narrow `# noqa`
  markers remain at deliberate boundaries (transporting a provider exception
  from the worker, and the untyped principal argument in the use case); neither
  suppresses a security or type check.
- **Durable audit remains deferred.** Provenance is returned on each decision but
  is not persisted; [Issue #166](https://github.com/anotherhale/str-ready-room/issues/166)
  owns the append-only audit store and its retention/query rules.
- **Deferred, unchanged:** additional use cases and frontend surfacing. The
  TypeSafe JEV adapter is implemented (optional, off by default).

## 9. Independent review

A separate reviewer reproduced the test, lint, and type results against the PR
heads and probed the real API with a malformed provider. It found one
non-security correctness defect: a provider-returned abstention whose `reason`
was a plain string bypassed contract validation and produced a `500` on
`POST /api/jev/decisions/intent` (while `/ask` degraded safely).

The fix validates that an abstention reason is an `AbstentionReason`, so the
service maps the malformed payload to `MALFORMED_OUTPUT`; an API regression test
asserts `200` plus a safe fallback. The same pass also:

- requires `JEV_READ` for the decision status endpoint and tests `403` denial;
- normalizes the hash input the same way as the outbound state, so the digest
  describes what actually travelled;
- reads provider identity once at construction, so a hanging `name`/`version`
  property cannot stall every request;
- adds coverage for the default-off setting and the invalid-version fallback.

The reviewer found **no blocking security or authority-boundary issue**. The
remaining #164 limitation is that ASK GOOSE task context is owner-scoped rather
than all ADR-006 visibility scopes; it under-discloses and is documented in
`AGENTS.md`. The TypeSafe JEV adapter is implemented as an optional, off-by-default
adapter (Phase 4).
