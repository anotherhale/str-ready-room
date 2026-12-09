# Decision audit write-failure semantics

**Status:** Decided for Issue #166  
**Source of authority:** owner-approved decision-intelligence directive
(PR #165 / ADR-013) and the acceptance criteria in
[Issue #166](https://github.com/anotherhale/str-ready-room/issues/166).

This note is the mandatory design gate for durable decision provenance. It
resolves one question before any adapter or table is written: what does the
application do when the audit record cannot be persisted?

## Decision

The audit write is **attempted inside the decision use case, after the
evaluation completes and before the result is returned**. Its outcome is
reported explicitly; it is never silent.

A completed evaluation is still a completed evaluation when persistence fails.
The application therefore separates two facts:

1. **The decision** — what the provider said and whether the application
   accepted it.
2. **The audit outcome** — whether that decision is now durably recorded.

They are reported separately. A caller can never infer durable auditing from
the presence of a decision, and a persistence failure never rewrites the
decision.

### Failure behaviour

| Situation | Decision result | Audit outcome | Caller sees |
|---|---|---|---|
| Append succeeds | unchanged | durable | `audit.persisted = true`, `audit.audit_id = <id>` |
| No ACTIVE squadron membership | unchanged | not durable | `audit.persisted = false`, `audit.failure = "no_tenant"` |
| Adapter/DB failure | unchanged | not durable | `audit.persisted = false`, `audit.failure = "persistence_unavailable"` |
| Record contract invalid | unchanged | not durable | `audit.persisted = false`, `audit.failure = "invalid_record"` |
| Audit service not wired (no evaluation) | unchanged | no attempt | `audit = null` |
| Audit service not wired (evaluation happened) | unchanged | not durable | `audit.persisted = false`, `audit.failure = "audit_not_configured"` |

The following are invariants:

- **No upgrade or downgrade.** Audit failure cannot turn an abstention into a
  decision, cannot turn a decision into an abstention, cannot change the chosen
  intent, and cannot change confidence, threshold, or policy version.
- **No authority.** The audit store is evidence. It is never read by
  authorization, acceptance, ranking, proposal generation, or any state
  mutation. A decision still authorizes nothing.
- **No false claim.** `audit.persisted = false` is explicit on the response.
  The application never logs or returns "audited" for an unwritten record.
- **No silent discard.** Every failure is logged at `WARNING` with the failure
  code, decision type, and correlation id only. The question text, context
  values, withheld values, and principal identifiers are never logged.
- **No request failure by default.** Degrading the audit trail must not take
  ASK GOOSE down, for the same reason an unavailable decision provider degrades
  only Jev. A deployment that needs fail-closed auditing needs an explicit
  operator policy; it is not assumed here.

### When no record is written

Every completed evaluation is submitted for recording, including an abstention
caused by a provider error, a timeout, malformed output, low confidence,
insufficient context, or an explicit refusal. A write that cannot be persisted
is reported as `audit.persisted = false`; it is never silently discarded or
claimed as durable. Only one case produces no record without an attempt: the
decision feature is disabled or no provider is configured
(`provider_name == "none"`). No evaluation happened in that case — the
deterministic fallback answered the question — so there is nothing to record.
The other not-durable outcomes (`no_tenant`, `invalid_record`,
`persistence_unavailable`, `audit_not_configured`) also leave no row, but each
is reported to the caller. The store therefore contains evaluations, not
requests.

### Idempotency

`append` is keyed by `audit_id`. Appending the same record twice returns the
existing record and creates no second row. Appending a *different* record under
an existing `audit_id` is a conflict and is rejected rather than overwritten,
because overwriting evidence is the one thing an append-only store must not do.

### Retention

Records are retained indefinitely by default. The store exposes no update
operation, and reads are bounded by an explicit `limit`. Retention is the only
destructive control and is deliberately narrow:

- `DecisionAuditPort.delete_recorded_before(squadron_id, cutoff)` deletes whole
  records recorded before `cutoff` and returns the number removed. It can never
  edit a surviving record and never crosses the tenant boundary.
- `DecisionAuditService.purge_before(principal, cutoff)` is the application
  entry point. It requires the `squadron:manage` permission and an ACTIVE
  membership, and derives the squadron from that membership — never from a
  request field. A duty position can never confer it (`*:manage` is excluded
  from duty capabilities).
- There is no scheduled retention job and no TTL in this release, and no HTTP
  route or CLI invokes `purge_before`. An operator triggers a purge explicitly
  through the application layer, consistent with ADR-001 Q5 ("retain
  indefinitely; deletion is explicit and authorized only"). A scheduled policy
  would be a material change requiring owner approval, and must still delete
  whole records rather than rewrite provenance.

### Tenant and principal data

`audit_id`, `recorded_at`, `squadron_id`, and the bounded
`DecisionProvenance` are stored. The principal id is **not** stored. This is a
deliberate exception to the general "squadron-scoped table keeps `owner_id`"
rule: Issue #166 forbids principal identifiers in the audit record, and the
record's scope is the squadron, not a person. Tenant scope is still enforced on
every read, and the squadron id is resolved from the principal's ACTIVE
membership — never from a request field.

## Why not fail the request?

Issue #166 requires that persistence failure "cannot alter decision acceptance
or grant authority." Returning `503` on every audit failure would let an
infrastructure fault suppress an advisory capability and would create pressure
to relax the audit path. Explicit degradation keeps the advisory capability
available while making the missing provenance impossible to mistake for a
durable one. If a future requirement makes durable auditing mandatory for a
specific decision kind, that is a new policy decision with its own threshold
and tests; it is not smuggled in through an adapter.

## Consequences

- `DecisionProvenance` remains the only payload; it already names withheld
  fields without values and carries no principal, permission, or raw context.
- The audit write is one extra unit of work per completed evaluation. It is
  bounded and does not join the decision evaluation transaction.
- Monitoring can alert on `audit.persisted = false` without reading record
  contents.
- The first release has no retention job and no cryptographic ledger. Both are
  explicit non-goals.
