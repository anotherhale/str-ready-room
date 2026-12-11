# AGENTS.md — READY ROOM durable invariants

Repository-specific knowledge and gotchas for anyone (human or agent) working
here. Keep this file current when a durable invariant or boundary changes.

## Architecture boundaries (enforced by tests in `backend/tests/architecture/`)

- **Dependency direction points inward.** `domain` ← `application` ←
  `adapters`/`api`. Nothing inner imports something outer.
- **`domain/` is pure.** No FastAPI, SQLAlchemy, Pydantic transport schemas,
  ORM, sessions, environment reads, filesystem, or network. Domain unit tests
  run with no database.
- **`application/` services** coordinate domain objects and ports only. They
  must not import a concrete adapter, an ORM model, a FastAPI request, or a
  vendor SDK.
- **SQLAlchemy is confined to `adapters/persistence/sqlalchemy/`.** No other
  module may `import sqlalchemy`.
- **API routers are thin.** No business rules, no authorization policy logic,
  no database operations in route handlers.
- **The frontend does not reimplement authoritative urgency or recurrence
  rules.** It maps server-derived states to labels/icons/styles only.

## Domain invariants

- **Urgency is derived, never stored.** Computed on read from status, due date,
  local `today`, and the warning window (`domain/tasks/urgency.py`).
- **Recurrence is a chain of ordinary Task rows** sharing `series_id`, with a
  `recurrence_rule_id` and 1-based `occurrence_number`. There is **no**
  `TaskOccurrence` table.
- **Completion is idempotent.** Completing an already-completed task returns it
  unchanged and creates no second successor.
- **Exactly one successor.** Completing a recurring occurrence generates at most
  one successor; no successor is created if an open occurrence already exists
  for the rule.
- **No backfill.** Missed occurrences are skipped in a bounded fast-forward, not
  materialised. `occurrences_generated` stays truthful.
- **Month-end/leap-year arithmetic is anchored** on the series' first
  occurrence so clamping is deterministic (31 Jan → 31 Mar, not 28 Mar).
- **Editing a recurring task edits the existing rule** and preserves series
  identity and `occurrences_generated`; re-anchoring uses the current due date.
- **Occurrences snapshot, the rule evolves** (ADR-007). Each occurrence stores
  its `rule_revision`, `scheduled_date`, due date/instant, assignee snapshot,
  routing position, scope and owner, so a later revision can never reinterpret
  history. Rule revisions and per-occurrence exceptions are append-only tables,
  not extra occurrence rows.
- **"This occurrence" and "this and future" are separate operations.** A series
  edit writes a revision effective from the next ungenerated occurrence and
  changes no existing occurrence; an occurrence edit writes an exception and
  never touches the rule. There is no "edit the past".
- **A duty-position holder change routes open and future occurrences forward**
  and never rewrites closed ones; the accountable owner and the append-only
  assignee history are unchanged. A vacant position falls back to the
  accountable owner and is flagged for the scan.
- **`cancelled` is closed but is not completion.** It leaves active sections like
  a completed task, is excluded from completion metrics, and generates no
  successor.
- **A rule is deactivated, never hard-deleted, while any occurrence references
  it** — completed history keeps its linkage.
- **Overdue tasks never disappear.** Completed tasks never appear in active
  operational sections.
- **A task has four visibility scopes** — `personal`, `shared`, `team`,
  `squadron` — and exactly one **accountable owner** (a human user). A duty
  position is an *assignee kind*, never a fifth task scope (ADR-006).
- **Ownership roles are distinct, not interchangeable** (ADR-006). Accountable
  owner (1, user), assignee (0..1: user/team/duty position), collaborators
  (many, write), watchers (many, read). Shared work never implies every member is
  responsible, and a watcher never gains a mutating verb.
- **Shares are one table with two levels.** `task_shares(task_id, squadron_id,
  user_id, access ∈ {read, write})`: a `write` share *is* a collaborator, a
  `read` share *is* a watcher. A read share never authorizes a write. Do not add
  a second collaborator table — two sources of truth drift from the policy.
- **"No accountable owner" means the owner's membership is not `ACTIVE`**, not a
  null column. Such tasks are surfaced for reassignment and stay reachable by
  `squadron_admin` and the owning team lead; shares held by non-active members
  are inert but retained, and restored on reactivation.
- **A task's visibility is computed once** by a single pure policy that also
  emits the repository filter keys (ADR-006 §8). List paths filter in SQL, never
  post-fetch — post-filtering leaks through counts, pagination, and timing.
  Every read path (scan, briefing, search, notifications, turnover, Jev context)
  uses the same policy.
- **Reassignment clears acknowledgment**; acknowledging never changes status and
  never implies completion. An agent may never acknowledge a task.

## Time

- Persist datetimes as **naive UTC**. Due dates are plain `date`s.
- Resolve `today` from the operator's effective timezone via the clock port —
  never inline `datetime.now()`. Handles UTC rollover (23:30Z is still the prior
  day in America/Denver). The demo default zone is **America/Denver** (MST/MDT).
- Never compare a `date` with a `datetime`.
- **`tzdata` is required** in the runtime image for `zoneinfo`.

## Persistence

- `DatabasePort` (unit of work) exposes repositories and owns the transaction
  boundary. Repository methods **never commit**.
- Multi-step workflows (complete + create successor) run in **one** transaction;
  a successor failure must not leave a half-committed completion.
- Repository protocols are structural `Protocol`s returning domain entities,
  never ORM rows or sessions.
- Dialect is chosen from `READY_ROOM_DATABASE_URL`; the SQLAlchemy adapter must
  stay portable (no SQLite-only assumptions). `READY_ROOM_TEST_DATABASE_URL`
  lets the same suite run against PostgreSQL.
- **Squadron scope is a data-access boundary, not a route-handler check** (ADR-005).
  Every squadron-scoped table carries `squadron_id` **and** keeps `owner_id`
  ("whose record" is not "which tenant"). The documented exception is
  `decision_audit_records`: it is append-only evidence and deliberately stores
  no `owner_id` or principal identifier (Issue #166), while still enforcing
  tenant scope on every read. Indexes lead with `squadron_id`, and
  every repository read takes a `ScopeCriteria` built in one place from the
  resolved principal — never from a request field. Cross-squadron reads return
  `404` (do not confirm existence); an in-squadron scope denial returns `403`.
  Aggregate/summary reads go through scoped repository methods, never ad-hoc SQL.
- **Schema evolution is a versioned, forward-only runner**, not a fixed
  column-add tuple. Migrations are ordered, recorded in `schema_migrations`,
  idempotent, and data-preserving — they never drop or rewrite rows. Tenant
  columns land as expand → backfill → startup guard (fails closed on any null
  tenant key) → contract in a later release. Every step ships with a fixture test
  that asserts row-for-row survival plus idempotency.
- **Repositories must persist every mapped field on update.** `save` copies all
  columns via the single mapper, never a hand-written field list — a hand-written
  list silently drops newly added fields (this broke `demo_arrival_seq`).

## Identity and authorization

- Identity ("who") and authorization ("what may they do") are separate.
- The principal is resolved in **exactly one** FastAPI dependency and injected
  into use cases. Services never construct principals.
- Permission **and** ownership are both enforced; ownership filtering does not
  replace a permission check.
- `SingleUserAuthProvider` is a demo/development identity adapter. There is
  **no** login, session, or token flow, and the demo is **not** production
  security.

## Squadron bootstrap and membership (ADR-003)

- **One squadron per installation.** The squadron is a security boundary, not a
  tenant selector: it is resolved from the principal's membership, never from a
  request field, and a second squadron is never creatable through the API.
- **The first administrator exists only through operator bootstrap** (a CLI
  command run inside the deployment) or the demo seed, which calls the same
  function. There is no public admin endpoint and no "first user becomes admin"
  rule. Bootstrap is idempotent: restarting must not create a second squadron or
  a second bootstrap administrator.
- An uninitialized deployment answers `503 not_bootstrapped` and never degrades
  into permissive behaviour.
- Membership states are `INVITED`, `ACTIVE`, `SUSPENDED`, `REMOVED`; **only
  `ACTIVE` authorizes**, and state is evaluated before any permission.
- **Removal is terminal for access.** Re-entry requires a new invitation and
  acceptance — there is no direct `REMOVED → ACTIVE` action. The membership row
  and history are reused so shares and accountability stay attached.
- No one may change their own membership, and the last `ACTIVE`
  `squadron_admin` cannot be suspended or removed.
- Invitation tokens are random, stored only as a hash, single-use, and expiring
  (default 7 days); acceptance returns one uniform error for unknown, expired,
  revoked, and already-accepted tokens. An invitee never chooses its role,
  squadron, or team.
- **Suspension and removal revoke every session** and never delete or silently
  reassign owned work. Affected tasks report "no accountable owner", duty
  positions are vacated, shares become inert (retained), and a
  `reassignment_required` attention item asks a human to hand the work over.
- Authorization is **deny-by-default and scope-aware** (ADR-004). Evaluation is
  ordered and short-circuiting: `ACTIVE` membership, then the role permission,
  then the resource scope (`personal`/`shared`/`team`/`squadron`/
  `duty_position`), then resource relationship, then any approval gate. A
  permission is valid only inside its grant's scope ceiling; scope never widens
  a grant.
- Roles are `squadron_admin`, `officer`, `team_lead`, `member`, `read_only`.
  `operator`/`viewer` survive as demo-only aliases in `default_policy()`, and no
  production role grant contains a `demo:*` permission.
- Denial codes are a stable API contract: `forbidden`, `forbidden_membership`,
  `forbidden_scope`, `forbidden_ownership` (personal scope, kept for
  compatibility), `approval_required`.
- A duty position confers only its non-administrative capability set at duty
  scope; it can never confer `*:manage`, `approvals:decide`, `audit:read`,
  delegation, or `demo:*`. Nobody may change their own role or membership, and a
  delegation can never exceed the delegator's permissions or scope.
- Agents hold **no** roles. They act only through explicit, revocable delegation
  and may never perform a human-accountability action (`tasks:acknowledge`,
  `turnover:acknowledge`, `approvals:decide`).

## Jev and AI (ADR-009)

- **The model is untrusted.** Model output is data: it never selects a tool, a
  query, a filter, or an identity. The only structured output accepted is a tool
  call, which is schema-validated and re-authorised server-side on the trusted
  actor context.
- **The provider port carries no authority.** `application/ports/ai.py` receives
  message text, tool *specs*, and a timeout — never a principal, session, token,
  repository, or connection string.
- **Provider selection is registry-only, and the default is offline.** `fake`
  (deterministic, credential-free) is the default; `none` disables Jev without
  affecting the app; an unknown name is a configuration error. A network
  provider with missing credentials never makes a live call: the decision
  providers fail closed at construction, while the conversational `openhands`
  provider is constructed unavailable so ASK GOOSE can report it and fall back
  to deterministic analysis.
- **The live provider is a direct SDK completion, not an agent.** `openhands`
  selects `OpenHandsJevProvider`, which calls the OpenHands SDK `LLM.completion`
  with text messages only. It never constructs an agent, tool, workspace, or
  shell. It requires an OpenHands LLM API key (`READY_ROOM_OPENHANDS_API_KEY`,
  also accepted as `OPENHANDS_LLM_API_KEY`; the generic `LLM_API_KEY` is
  deliberately not accepted) and a model id carrying the `openhands/` prefix. A
  bare model id fails closed at construction; a missing key constructs the
  provider unavailable, and ASK GOOSE reports it and falls back to deterministic
  analysis without attempting a live call. The default model is
  `openhands/deepseek-v4.1-flash`. The adapter defaults to
  `reasoning_effort=none` and a bounded output budget so reasoning tokens do not
  consume the answer; the SDK timeout is an integer number of seconds. It sets
  `LITELLM_MODE=PRODUCTION` before importing the SDK so LiteLLM cannot load the
  repository's `.env` at import time and inject unrelated settings.
- **The live model explains the deterministic analysis; it does not replace it.**
  The conversation service runs the deterministic analyser first and includes
  its answer as an authoritative `DETERMINISTIC ANALYSIS` block in the live
  prompt. The model is instructed to explain and preserve that analysis' exact
  numbers, units, dates, and qualifications, not to recompute or contradict it.
- **A live failure falls back to the deterministic analyser.** On a provider
  error the conversation service reruns `FakeJevProvider` and reports
  `provider_kind=deterministic_fake`; the answer is never labelled live. The
  model may not invent citations or URLs: unknown citation ids and URL-like
  strings are stripped and warned about. The citation grammar is limited to the
  six real kinds; bare non-citation `word:word` tokens (for example `UTC:14:30`)
  are preserved.
- **The conversational live path has no field-level classification ceiling.**
  It sends the existing scoped context envelope (asker identity, squadron
  identity, and authorised record titles/names) to the configured provider.
  Enabling `openhands` in a real deployment is an operator decision that should
  account for that egress scope; the demo dataset is synthetic and unclassified.
- **Context assembly is a scoped read path.** It builds one `ScopeCriteria` from
  the resolved principal and calls the same scoped repository methods as the API,
  so post-filtering, unscoped queries, and leaking counts are not possible.
- **Every context item carries a stable citation id and answers must cite them.**
  Citations outside the assembled set are stripped; answers with claims and no
  citation are marked `ungrounded` — provenance is checked, truth is not claimed.
- **An unavailable provider degrades only Jev.** No provider failure may change
  task, series, approval, or notification state.
- **ASK GOOSE is the user-facing name**; code and ports remain `jev`. The API and
  UI label the `fake` provider as a deterministic offline analyser, not a live
  model.
- **The bundle is bounded** by record caps and a character budget, and reports
  `omitted` counts rather than silently truncating. `effort_hours` is a planning
  estimate, not measured time; capacity is inferred from recorded load and is
  presented as a prompt for a conversation, never confirmed availability.
- **ASK GOOSE task context is scope-aware.** `JevContextAssembler` applies the
  same ADR-006 `TaskVisibilityCriteria` as the squadron view, in SQL, so the
  bundle includes the personal, shared, team, and squadron work the asker may
  read. A member with no roster projection falls back to owner-scoped tasks and
  reports that limitation. The bundle is still bounded and reports `omitted`
  counts; do not describe it as an unbounded squadron dump.
- **Every task-creation path tags `squadron_id`.** Plain creation resolves it
  from the actor's roster; a recurrence successor inherits it (with scope,
  assignee, team, shares, work type, and effort) from the completed occurrence;
  calendar and email capture resolve it from the actor's roster. Do not add a
  new `Task.create` call without a tenant tag. Until the #32 backfill lands, the
  scope-aware read path keeps an actor's own null-`squadron_id` rows visible;
  other users' null-tenant rows stay hidden.
- **Proposals never write.** `POST /api/jev/proposals` returns reviewable,
  non-persisted proposals (`persisted: false`, `requires_approval: true`); a
  human applies the change through the normal workflow.

## Decision intelligence (ADR-013)

- **Conversational and decision intelligence are separate capabilities.**
  `application/ports/ai.py` (`JevProvider`) returns free text and tool calls;
  `application/ports/decisioning.py` (`DecisionProvider`) returns a bounded
  `Decision` or an explicit abstention. Neither port imports the other.
- **`JevProvider` keeps its name.** The rename to `ConversationProvider` was
  assessed and deferred as a mechanical, high-churn change; the distinction is
  documented in the port docstring and ADR-013. `DecisionProvider` is reserved
  for structured decisioning.
- **Decision providers are advisory.** They receive no principal, permission,
  repository, unit of work, or connection string. They never grant authority,
  execute actions, mutate state, override deterministic rules, approve their own
  proposals, or establish facts absent from application data. Application-owned
  validation happens before and after the call; `AuthorizationPort` checks
  happen before the provider call.
- **Abstention is first-class.** `DECIDED` or `ABSTAINED` with a reason:
  `DISABLED`, `PROVIDER_ERROR`, `MALFORMED_OUTPUT`, `LOW_CONFIDENCE`,
  `INSUFFICIENT_CONTEXT`, `UNSUPPORTED_DECISION`, or `PROVIDER_REFUSED`. A
  failure or malformed payload never becomes a positive decision; every use case
  has a deterministic fallback.
- **The application owns acceptance.** The provider reports uncalibrated
  confidence; `DecisionPolicy` owns per-kind thresholds and a policy version.
  Every decision records the threshold and policy version used.
- **A decision bounds the caller's wait.** `DecisionRequest.timeout_seconds`
  (default 20 s, max 120 s) is the adapter's deadline. `DecisionService` invokes
  `decide` in a daemon worker and waits at most that deadline; a worker that
  outlives it cannot change the completed evaluation and is discarded as
  `PROVIDER_ERROR`. In-flight calls are capped, and adapters may run off the
  caller thread, so they must be thread-safe. A slow provider can never become a
  stale decision or hang the request.
- **Context is minimized before transmission.** `ContextEnvelope` withholds
  fields above the classification ceiling and over the value cap, names them
  with reasons, and hashes only permitted fields. **A hash is not
  declassification.** `RESTRICTED` can never be a ceiling. The decision path
  never reuses the conversational context and never sends history or squadron
  context by default.
- **Decisioning is off by default.** `READY_ROOM_DECISION_ENABLED=false`;
  ASK GOOSE answers normally with it disabled, unconfigured, or failing. The
  first (and only) use case is advisory intent routing, which never selects a
  tool, query, filter, identity, or proposal type.
- **Durable decision audit is append-only evidence.** Every completed
  provider evaluation (decisions, abstentions, provider errors) is submitted for
  append as one immutable, squadron-scoped `decision_audit_records` row built from
  `DecisionProvenance`; a failed append is reported, never silently dropped.
  The one case with no audit attempt is a disabled or unconfigured provider
  (`provider_name == "none"`): no provider evaluation occurred, so there is
  nothing to record.
  It stores no question text, raw context, withheld value, secret, or principal
  id. Appends are idempotent on `audit_id` and never overwrite; the adapter has
  no update path. A persistence failure is reported explicitly as
  `audit.persisted = false` and never changes the decision, grants authority, or
  turns an abstention into a decision. Reads require `audit:read` and are
  tenant-filtered in SQL. Records are retained indefinitely by default; the only
  destructive control is an explicit, authorized `purge_before`
  (`squadron:manage`) that deletes whole expired records and never rewrites
  provenance. The full failure semantics are in
  `docs/decision-intelligence/AUDIT-WRITE-FAILURE-SEMANTICS.md`.
- **TypeSafe JEV is blocked, not assumed.** No adapter exists; the authoritative
  contract is unverified. `typesafe`/`typesafe_jev`/`systemone` are configuration
  errors. Do not invent an OpenAI-compatible endpoint for it.

## Seed and reset

- Seeding is guarded by a `seed_version` marker **and** an "any tasks exist?"
  check; restarting containers must never duplicate demo data.
- `POST /api/demo/reset` clears task/recurrence/demo state, restores default
  categories and settings, and **immediately reseeds** the demo scenario so the
  board is repopulated the moment the request returns (never left blank). It
  also **clears the demo providers** (purges the demo mailbox and deletes the
  demo calendar's events) and **restores the integrations** (reseed + calendar
  cache refresh), and **zeroes the `demo_arrival_seq` counter**; the provider
  clear and the reseed are best-effort and never raise. So a reset returns the
  *whole* demo — tasks, calendar, and mailbox — to the baseline, and repeated
  "Simulate arrival" injections do not accumulate across resets (D-040).
  A volume wipe is the last-resort reset.
- The demo providers (GreenMail / Radicale) are **this stack's own disposable
  demo servers**, so resetting them is safe and expected. Clearing happens only
  through `IntegrationSeedService.clear_demo_data`, which goes through the
  provider ports (`MailboxProvider.purge`, `CalendarProvider.delete_event`) —
  never by reaching into a container. A disabled or unreachable provider is
  skipped, not fatal.
- Seed data is **synthetic** (fictional detachment, made-up names). Never use
  real classified, sensitive, or operational military information.

## Integrations (calendar + mailbox)

- Both integrations are **on by default** (`READY_ROOM_CALENDAR_PROVIDER=caldav`,
  `READY_ROOM_EMAIL_PROVIDER=imap`) and start with the base stack. Opt out per
  integration with `*_PROVIDER=none`. A disabled or unreachable provider yields an
  "unavailable" view; it must never break the rest of the app.
- **`POST /api/demo/arrivals` injects a live arrival** — one incoming email (via
  the `MailSender` port) and one calendar event (via `CalendarService`) — to show
  work arriving during a demo. It is best-effort **per channel** and returns a
  per-channel delivered/detail summary; a disabled/unreachable integration is
  reported, never fatal. A monotonic `demo_arrival_seq` on `OperatorSettings`
  keeps successive arrivals distinct (fresh message-id / event-uid). It requires
  the `demo:simulate` permission.
- **Calendar is cache-first.** The app keeps its own `calendar_events` copy; the
  dashboard/Calendar view read only the cache, and `POST /api/calendar/sync` is
  the only read path that talks to the provider. The startup task seeds the
  provider **and** syncs the cache when `calendar_sync_on_startup` is set, so the
  view is populated on first load. Adapter: `CalDavCalendarProvider`
  (stdlib `urllib` + `xml.etree`, zero new dependencies).
- **Mailbox is read-only for the operator.** List/read/capture only — there is
  **no** send, move, or delete path from the mailbox. `MailSender` (SMTP) is used
  only to deliver demo data (seeding, and the `POST /api/demo/arrivals` demo
  action); it never mutates or removes an existing message. The one exception is
  `MailboxProvider.purge()`, which is a **demo-reset-only** capability (used by
  `clear_demo_data`, D-040) and is never reachable from an operator workflow.
- **Capture is idempotent.** An event's `calendar_events.task_id` and a message's
  single `email_sources` row record provenance, so recapturing returns/updates the
  existing link instead of duplicating.
- **Provider selection is registry-only.** `build_calendar_provider` /
  `build_mailbox_provider` are the single place a concrete adapter is chosen. An
  unknown provider name is a configuration error.
- **Seeding is separate and non-blocking.** `IntegrationSeedService` retries a few
  times and logs; each integration has its own idempotency marker
  (`calendar_seed_version`, `email_seed_version`). Never block API readiness on an
  auxiliary container.
- **IMAP gotchas (GreenMail):** address the mailbox by its **full** address
  (`maverick@detachment.demo`), not the local part; look a message up by
  `HEADER Message-ID` with a `seq-N` fallback.
- **iCalendar parsing is scoped to the VEVENT.** A `VTIMEZONE` block carries its
  own `DTSTART` lines; `parse_calendar` must ignore them (regression-tested).
- **CalDAV collection creation:** a calendar is created with `MKCALENDAR` inside
  the principal home (`/‹user›/‹calendar›/`). `409 Conflict` on an existing
  collection is the idempotent "already exists" case, not an error.
- **A canonical calendar id is an absolute URL.** `resolve_calendar_id` returns it
  unchanged; it must never re-prefix the principal home (that yields
  `/maverick/http://host/maverick/cal/` → `403`).
- **The calendar seed reconciles against the provider, not only its marker.** A
  reset or DB wipe clears the marker while the provider (Radicale) still holds the
  demo events; the seeder lists existing events and creates only the missing ones,
  so it never mis-reports a create conflict as "provider unavailable".
- **The mailbox seed reconciles against the mailbox, not only its marker.** GreenMail
  keeps mail in memory; the seeder is idempotent on the demo messages' own
  `Message-ID`s, so it reseeds a lost/empty mailbox and never duplicates mail that
  is still present (a zero marker must not re-send existing messages).
- **Exercise a new adapter against its real protocol, not only a double.** The
  in-memory doubles are genuine second adapters, but they normalise ids
  idempotently and emit no `VTIMEZONE`, which hid three real bugs. Adapter-shape
  regressions belong in `tests/unit/adapters/`.

## Runtime / Docker

- One command: `docker compose up --build`; browser at `http://localhost:8080`.
- The **frontend health check targets `127.0.0.1`**, not `localhost`. nginx
  must listen on IPv4 **and** IPv6.
- The frontend container depends on **backend health**, not just process start.
- Backend health endpoint: `/api/health`.
- No external services, credentials, or internet access at runtime.

## API conventions

- `?status=all` is the documented sentinel for "all statuses" in task listing.
- `422` for request-shape validation; `400`/`403`/`404`/`409` for domain and
  authorization outcomes, with a consistent typed error payload.
- `TaskRead` includes computed fields (`urgency`, `days_until_due`, embedded
  recurrence info). These are computed, not stored columns.
- `GET /api/timezones` returns the curated IANA shortlist plus `default_timezone`.
  The list always includes the operator's current zone, even if it is outside the
  shortlist. The backend still accepts any valid IANA identifier on `PATCH
  /api/settings`.

## Frontend dev proxy (gotcha)

- The Vite dev server proxies `/api` to `VITE_API_PROXY_TARGET`
  (default `http://localhost:8000`, see `frontend/.env.example`).
- If that target is **not** a running READY ROOM backend, **every** `/api/*`
  call returns `{"detail":"Not Found"}` — including quick capture. This is a
  proxy misconfiguration, not an endpoint defect. Point the variable at the
  backend (or the nginx origin) you actually started. The containerized app is
  unaffected: nginx proxies `/api/*` to `backend:8000`.

## Frontend rendering

- **ASK GOOSE renders model Markdown, not plain text.**
  `frontend/src/components/MarkdownRenderer/` wraps `react-markdown` +
  `remark-gfm` (+ `rehype-highlight` for fenced code). Raw HTML is dropped
  (`skipHtml`); URLs are restricted to `http(s)`/`mailto`/`tel` and relative
  targets, with protocol-relative URLs treated as external; remote images are
  neutralised to alt text so record-derived text cannot beacon out; and citation
  tokens become chips **only** when the id is in the server-validated
  `citations` set. The renderer never fabricates citations, reimplements
  grounding, or re-derives urgency/recurrence.

## Branch hygiene

- Merged PR head branches are deleted automatically (`delete_branch_on_merge`).
  Agents must not leave a merged branch on `origin`; if auto-delete misses one,
  delete it explicitly. Never delete an unmerged branch or a branch with an open
  PR.

## Commands

```bash
# backend
cd backend && python -m pytest -q && ruff check app tests && mypy
# frontend
cd frontend && npm test -- --run && npm run build
```


## Pantheon agent and skill system

The repository includes the Pantheon specialist skills under `.agents/skills/`. Read the relevant `SKILL.md` before invoking a skill. The catalog is `.agents/skills/orynth-pantheon/README.md`; the repository-specific role and authority model is documented in `docs/architecture/AGENT-AND-SKILL-ARCHITECTURE.md`.

### Skill roster

- **ATHENA** — continuous coordination, backlog reconciliation, task selection, delegation, integration, conditional PR merging, checkpointing, and progress reporting. Start with `.agents/skills/athena-coordination/SKILL.md`.
- **THEMIS** — independent, read-only, SHA-bound adversarial review. Start with `.agents/skills/themis-independent-pr-review/SKILL.md`.
- **METIS** — planning, decomposition, dependencies, and risk analysis.
- **HEPHAESTUS** — bounded production implementation, coding exercises, prototypes, refactoring experiments, and engineering investigations.
- **APOLLO** — independent verification and acceptance evidence.
- **HERMES** — integrations, interfaces, ports/adapters, and protocols.
- **ARGUS** — observability, diagnostics, progress, and stagnation signals.
- **MNEMOSYNE** — durable decisions, checkpoints, provenance, and recovery.
- **PROMETHEUS** — research, alternatives, and experiments.

### Project-specific precedence

The repository's `AGENTS.md`, ADRs, architecture, issues, and approved owner decisions are authoritative for STR Ready Room. Imported Pantheon skills may contain reusable role practices, but Orynth-specific roadmap phases, runtime semantics, and project assumptions do not apply unless independently adopted here. Do not transplant Orynth architecture into Ready Room.

Where the historical WINGMAN coordination model in `docs/WINGMAN/` conflicts with the ATHENA controls below — for example its blanket no-merge rule or its JSON checkpoint — this section and the ATHENA skill supersede it. WINGMAN's no-merge rule continues to bind delegated sub-agents that are not ATHENA.

### Continuous ATHENA coordination

ATHENA is the single coordination authority for the continuous engineering loop. Use the existing 30-minute schedule and target one bounded 20–25-minute unit per run, reserving time for verification, review, GitHub updates, and a durable checkpoint. Do not create duplicate coordinators or allow overlapping runs to write shared state. Reconcile the live repository, backlog, PRs, CI, and checkpoint before every dispatch.

ATHENA delegates production implementation and bounded coding/engineering exercises to HEPHAESTUS; planning to METIS; integration to HERMES; independent verification to APOLLO; independent review to THEMIS; research to PROMETHEUS; and observability/checkpoint work to ARGUS/MNEMOSYNE. THEMIS remains independent and read-only.

Issue #166 is complete and closed through merged PR #170; do not restart it. Current backlog priorities belong in the durable checkpoint, not in this file. Always verify live state and the checkpoint before choosing work.

### Authority and merge controls

- Agents and skills do not independently grant authority. The repository owner explicitly delegates conditional PR merge authority to ATHENA through `.agents/skills/athena-coordination/SKILL.md` and this section.
- ATHENA may create branches, commits, PRs, issue comments/updates, and scoped remediation changes.
- ATHENA may merge only when **all nine** conditions in the ATHENA skill's Merge gate are satisfied. The summary here is illustrative, not exhaustive: every required CI check passes for the exact PR head SHA under the skill's required-check set; APOLLO returns `VERIFIED` for that SHA and the verdict adapter maps it to `ACCEPT`; THEMIS returns `APPROVE` or non-blocking `APPROVE_WITH_NOTES` for that SHA; all acceptance criteria and review conditions are resolved; the PR is mergeable, not a draft, and branch protection permits the merge; no owner hold or dependency restriction applies; and the repository-approved merge method is used.
- The required-check set is derived from `.github/workflows/`, not from whatever reports on a branch. A change that should have triggered a workflow but reports no run fails closed. A path-filter exemption (for example a docs/skills-only change) is valid only when recorded on the PR with its reason.
- APOLLO and THEMIS must run as independent work, in a session or context distinct from the implementer's, and each must post its report on the PR with the full reviewed SHA. ATHENA must not author, edit, or paraphrase those reports. A verdict bound to an older SHA does not satisfy the gate.
- APOLLO's verdict vocabulary is `VERIFIED`, `VERIFIED_WITH_GAPS`, `NOT_VERIFIED`, `BLOCKED` and is owned by `.agents/skills/apollo-verification/SKILL.md`. ATHENA adapts it to its merge gate (`VERIFIED` → `ACCEPT` only with complete evidence and no gaps; `VERIFIED_WITH_GAPS` → not accepted; `NOT_VERIFIED` → `REJECT`; `BLOCKED` → `BLOCKED`) and must never rename, reinterpret, or upgrade a verdict. `VERIFIED_WITH_GAPS` is never acceptance.
- Any change to the PR head SHA invalidates prior APOLLO and THEMIS evidence for merge purposes; obtain fresh verification and review.
- ATHENA must recheck the SHA, CI, review findings, owner holds, and branch protection immediately before merging, then verify the merge commit and post-merge CI.
- ATHENA must never bypass or weaken CI/branch protection, self-approve, infer approval from silence, or merge with missing/ambiguous evidence.
- This delegation does **not** authorize production deployment or changes, repository protection/permission changes, secret handling, destructive/irreversible actions, or organizational approvals.
- Escalate material architectural choices not already decided, unresolved HIGH/CRITICAL findings, repeated failure, merge-gate exceptions, or ambiguous authority to the owner.

### Backlog execution discipline

Before selecting work, reconcile open issues, dependencies, duplicate tickets, active branches/PRs, CI, and existing checkpoints. Prioritize security/correctness and verification-gate defects, then dependencies and architecture foundations, unblock value, product capabilities, engineering quality, and documentation. Do not dispatch blocked tickets or duplicate active work. Update issues with evidence; do not close an issue until its PR is merged and verified.

### Durable coordinator checkpoint

Maintain the authoritative ATHENA checkpoint at `docs/ATHENA-CHECKPOINT.md`. That is the canonical path; until it is merged to `main`, read and update the copy on the open checkpoint PR branch `athena/checkpoint-init` (PR #168). `docs/WINGMAN/CHECKPOINT.json` is the historical WINGMAN record, not the ATHENA checkpoint. Record the current `main` SHA, active run/task/branch/PR, completed and in-progress work, decisions, APOLLO/THEMIS evidence and reviewed SHAs, merge commit and post-merge verification, blockers, and the next safe action. Commit and push checkpoint updates before handoff. Never overwrite newer state with stale state.

## Pantheon adjudication

- ZEUS is the chief architect and final adjudicator for architecture, project direction, issue/PR disposition, and cross-agent conflicts **within the repository owner's explicitly delegated authority**. Read `.agents/skills/zeus-adjudication/SKILL.md` for its decision protocol and limits.
- ZEUS consults relevant Pantheon specialists and records evidence, rationale, dissent, and follow-up. ATHENA remains the coordinator and execution orchestrator.
- ZEUS does not replace THEMIS's independent read-only review or APOLLO's independent verification. Their verdicts and exact-SHA requirements remain independent gates.
- ZEUS cannot expand or reinterpret ATHENA's existing merge delegation, bypass its nine-condition merge gate, override owner-reserved decisions, change branch protection/security policy, or authorize deployment/production/destructive actions.
