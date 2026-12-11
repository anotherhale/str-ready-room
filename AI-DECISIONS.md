# Engineering Decisions — READY ROOM

This is a running engineering journal for the READY ROOM first cut. Entries are
appended as decisions are made. Each entry is tagged with its category:

- **[CR]** Customer-stated requirement — supported by the discovery notes/assignment.
- **[PI]** Product interpretation — a design derived from the customer's pain.
- **[ED]** Engineering decision — a technical choice implementing the product.
- **[AV]** Assumption to validate — to be tested with Maverick at the demo.

> Note on timestamps: the local machine clock is the source for these entries.
> Entries marked *(retrospective)* were written after the fact to describe work
> already completed in the same session; no historical activity is fabricated.

---

## D-001 — Product interpretation: the dashboard is the product (2026-11-11)

- **Category:** PI / CR
- **Context:** Maverick spreads responsibilities across sticky notes, email
  flags, a whiteboard, and memory. He explicitly dislikes a list of hundreds of
  tasks and describes the desired experience as scanning aircraft instruments:
  what is now, what is next, what might sneak up.
- **Options:** (a) A conventional task list with a dashboard as a secondary tab;
  (b) a dashboard-first operational scan with the full inventory demoted to a
  secondary view.
- **Decision:** Dashboard-first. The default view answers *what needs me now /
  what is on the horizon / what might sneak up*. The complete inventory is a
  separate, secondary view.
- **Reasoning:** The customer's stated pain is the *feeling of being behind the
  jet*. A long list reproduces the problem. Progressive disclosure of relevance
  is the product.
- **Consequences:** The backend must derive urgency and aggregate a scan rather
  than exposing a flat list as the primary contract.

## D-002 — Technology stack (2026-11-11)

- **Category:** ED
- **Context:** The assignment fixes a stack; the spec says to use it unless a
  documented constraint requires otherwise.
- **Decision:** React 18 + TypeScript + Vite (hand-written CSS), FastAPI +
  Pydantic v2 + SQLAlchemy 2.0 + SQLite, Pytest/Vitest, Docker Compose at repo
  root, one-command startup, browser at `http://localhost:8080`.
- **Reasoning:** Matches the assignment and keeps the demo dependency-free at
  runtime (no cloud, no broker, no external identity provider).
- **Consequences:** The frontend is served by nginx which also reverse-proxies
  `/api/*` to FastAPI; Vite proxies `/api` during local development.

## D-003 — Domain model and recurrence chain (2026-11-11)

- **Category:** ED
- **Context:** Recurring responsibilities (Monday brief, Friday roll-up,
  quarterly currency paperwork) must preserve history and avoid manual re-entry.
- **Options:** (a) A separate `TaskOccurrence` table; (b) a chain of ordinary
  `Task` rows sharing a `series_id` with a `recurrence_rule_id` and
  `occurrence_number`.
- **Decision:** Option (b). A recurring series is a chain of ordinary tasks.
  Completing an occurrence preserves it and generates exactly one successor.
- **Reasoning:** Keeps the aggregate small, makes the completed history first
  class, and avoids a second entity to keep consistent.
- **Consequences:** Successor generation must be guarded against duplicates and
  run in the same transaction as completion.

## D-004 — Urgency is derived, never stored (2026-11-11)

- **Category:** CR / ED
- **Context:** Urgency (overdue/due/watch/horizon) changes as time passes.
- **Decision:** Urgency is computed on read from `status`, `due_date`, the
  operator's local `today`, and the configurable warning window. It is not a
  persisted or editable field.
- **Reasoning:** A stored urgency would go stale and could not react to a
  changed warning window or timezone.
- **Consequences:** The domain owns one pure `compute_urgency`; the frontend only
  maps the derived state to labels/icons/styles.

## D-005 — Timezone and time strategy (2026-11-11)

- **Category:** ED
- **Context:** The operator's "today" can differ from UTC; a UTC timestamp near
  midnight may belong to the previous local date.
- **Decision:** Persist datetimes as *naive UTC*; due dates are plain dates;
  resolve `today` via the operator's effective timezone; use an injectable clock
  port for determinism.
- **Reasoning:** Avoids comparing a date with a datetime and avoids the UTC
  rollover bug. `zoneinfo` requires the `tzdata` package, which is pinned and
  installed in the image.
- **Consequences:** Every date-sensitive use case resolves `today` from the
  clock + settings timezone, never from `datetime.now()` inline.

## D-006 — Persistence behind a unit-of-work port (2026-11-11)

- **Category:** ED
- **Context:** SQLite is the default, but PostgreSQL must be supportable without
  domain/application changes.
- **Decision:** Define `DatabasePort` (unit of work exposing repositories and
  owning commit/rollback) and a `DatabaseFactoryPort`. The SQLAlchemy adapter is
  the first implementation; the adapter is the only module that imports
  SQLAlchemy.
- **Reasoning:** Keeps infrastructure replaceable and the domain pure.
- **Consequences:** Dialect is chosen from the configured URL. A future adapter
  implements the same ports and is selected in the composition root.

## D-007 — Authentication vs. authorization seams (2026-11-11)

- **Category:** ED
- **Context:** The demo has no login, but the spec requires first-class identity
  and authorization abstractions that a real provider can replace.
- **Decision:** A framework-independent `Principal`, an `AuthProvider` port with
  a `SingleUserAuthProvider` demo adapter, a `Permission` enum, a `Policy`, and
  an `AuthorizationPort` with a policy-based adapter. The principal is resolved
  in exactly one FastAPI dependency and injected into use cases.
- **Reasoning:** Identity ("who is acting") and authorization ("what may they
  do") are separate concerns. A demo shortcut must not erase the identity model.
- **Consequences:** No `if demo_mode` scattered in services. The demo policy
  grants the operator all first-cut permissions through the same code path a
  real policy would use.

## D-008 — Ownership scoping (2026-11-11)

- **Category:** ED / AV
- **Context:** Day one is single-operator, but future squadron collaboration is
  anticipated.
- **Decision:** Every user-owned entity carries `owner_id`; repository methods
  scope reads and writes by owner; services pass the principal's id. Policy
  permission **and** ownership are both enforced.
- **Reasoning:** Avoids a schema redesign when multi-user arrives, and keeps the
  ownership rule testable now.
- **Consequences:** In single-user mode filtering is trivially satisfied, but it
  is present and exercised by tests.

## D-009 — Schema evolution without Alembic (2026-11-11)

- **Category:** ED
- **Context:** The first cut needs automatic schema initialization and safe
  additive evolution, without over-engineering.
- **Options:** (a) Adopt Alembic now; (b) `create_all` plus a small idempotent
  additive-column helper inside the adapter.
- **Decision:** Option (b) for the first cut; record the trade-off.
- **Reasoning:** The schema is small and greenfield; Alembic adds ceremony
  without benefit at this size. A later Alembic adoption stays inside the
  persistence adapter and preserves the same ports.
- **Consequences:** The additive helper must be idempotent and never destroy
  data. Documented in README.

## D-010 — Bounded no-backfill recurrence policy (2026-11-11)

- **Category:** PI / ED
- **Context:** If the app is not run for a while, a recurring rule could generate
  a large backlog of missed occurrences.
- **Decision:** Never backfill. `plan_next` fast-forwards over missed dates in a
  bounded loop (limit 5000), returns the first occurrence on/after `today`, and
  reports how many it skipped so `occurrences_generated` stays truthful. A rule
  anchored far in the past returns a `bounded` flag rather than looping forever.
- **Reasoning:** Backfilling would flood the dashboard — the opposite of the
  customer's goal. A bound guarantees termination.
- **Consequences:** Tested explicitly, including the bound case.

## D-011 — Seeding and demo reset (2026-11-11)

- **Category:** ED / AV
- **Context:** The demo must initialize automatically and idempotently, and must
  reset to a known state.
- **Decision:** Seed once using a `seed_version` marker and a guard that skips
  seeding if application tasks already exist. `POST /api/demo/reset` clears
  task/recurrence/demo state and restores default categories/settings. A volume
  wipe is documented as a last-resort reset.
- **Reasoning:** Restarting containers must never duplicate demo data; the
  customer needs a reliable way back to a clean demonstration.
- **Consequences:** Seed data uses synthetic Navy-aviation-flavoured names only;
  due dates are anchored relative to the current date.

## D-012 — Categories are assumptions, not requirements (2026-11-11)

- **Category:** AV
- **Context:** The initial category list (Flight Administration, Maintenance,
  Detachment Operations, Personnel, Logistics, General) is a reasonable guess.
- **Decision:** Ship them as defaults but make them operator-editable and
  persisted. Normalize input and reject duplicates case-insensitively.
- **Reasoning:** The customer never confirmed these categories; they must be
  cheap to change and clearly labelled as assumptions.
- **Consequences:** Listed in PREBRIEF as an item to validate with Maverick.

## D-013 — No-notification design (2026-11-11)

- **Category:** CR / PI
- **Context:** Maverick dislikes notifications but does not want important work
  to become invisible.
- **Decision:** No push/SMS/email/popup notifications. Urgency is surfaced as
  visual signals on the dashboard ("quiet urgency").
- **Reasoning:** Directly follows the customer's stated preference.
- **Consequences:** Visual signals must never rely on colour alone (label + icon
  accompany every urgency state).

## D-014 — Testing strategy (2026-11-11)

- **Category:** ED
- **Context:** The spec prefers real code paths over mocks.
- **Decision:** Pure domain unit tests (no DB), real temporary-SQLite integration
  tests for ports/services, FastAPI integration tests through real adapters,
  architecture/import-boundary tests, and frontend Vitest/RTL tests. Mocks only
  at boundaries that cannot otherwise be exercised.
- **Reasoning:** Real adapters catch mapping/transaction bugs that mocks hide.
- **Consequences:** The same persistence/service suite is parameterised to run
  against SQLite and (when available) PostgreSQL.

## D-015 — AI suggestions accepted / modified / rejected (2026-11-11)

- **Category:** ED
- **Accepted:** The chain-of-tasks recurrence model, the derived-urgency rule
  table, the unit-of-work port, and the permission-based authorization seam.
- **Modified:** An initial suggestion to store a materialised `urgency` column
  was rejected in favour of on-read derivation (see D-004). An initial
  `TaskOccurrence` table suggestion was rejected (see D-003).
- **Rejected:** Suggestions to add email/calendar ingestion, AI task extraction,
  and browser notifications — all explicitly out of scope for the first cut.
- **Reasoning:** These additions would expand scope beyond the customer's stated
  first-cut needs and violate the "smallest complete product" principle.

## D-016 — Frontend server-state boundary (2026-11-11)

- **Category:** ED
- **Context:** The spec forbids a large state-management dependency and requires
  one well-defined hook/service boundary for server state.
- **Decision:** A single hand-written `useAppData` hook owns all shared server
  state (dashboard, briefing, tasks, settings, categories, recurrence,
  principal); a thin typed `apiClient` is the only module that calls `fetch`.
  Components never call the API directly for shared state. Mutations go through
  a `mutate()` helper that re-derives all server state afterwards.
- **Alternatives:** Redux/Zustand/React Query — rejected as unnecessary weight
  for a single-operator SPA.
- **Consequences:** One place to reason about loading/error/refresh; urgency and
  counts stay consistent because they are always re-derived by the backend.

## D-017 — Frontend does not reimplement urgency/recurrence rules (2026-11-11)

- **Category:** ED
- **Context:** The backend is authoritative for urgency and recurrence.
- **Decision:** Frontend `lib/urgency.ts` and `lib/recurrence.ts` only map
  server-derived values to labels, glyphs, tones, and wording. No arithmetic.
- **Reasoning:** Prevents rule drift between the two layers; the architecture
  test suite asserts the frontend does not own these rules.
- **Consequences:** A new urgency state or cadence requires only a label mapping
  on the client; the source of truth stays on the server.

## D-018 — Docker runtime and health gating (2026-11-11)

- **Category:** ED
- **Context:** The hard acceptance command is `docker compose up --build` at
  repo root, serving the SPA at http://localhost:8080.
- **Decision:** Two containers. Backend (python:3.12-slim + uvicorn) exposes
  `/api/health` and writes SQLite to a named volume `ready_room_data` mounted at
  `/data`. Frontend (multi-stage node build → nginx:1.27-alpine) serves the SPA
  and reverse-proxies `/api/*` to `backend:8000`. The frontend `depends_on` the
  backend with `condition: service_healthy`, so it waits for backend *health*,
  not mere process start.
- **Reasoning:** Keeps the browser on a single origin (no CORS in prod), matches
  the spec's nginx reverse-proxy requirement, and makes persistence explicit.
- **Consequences:** `tzdata` is installed in the backend image so timezone
  resolution works. nginx listens on IPv4 and IPv6; the frontend health check
  targets `127.0.0.1` (via `/healthz`), not `localhost`.

## D-019 — Demo reset semantics (2026-11-11)

- **Category:** ED
- **Context:** The spec requires reset to "clear application data and restore
  the default category list and seed state".
- **Decision:** `POST /api/demo/reset` clears tasks, recurrence rules, cached
  integration data, and categories, restores default categories/settings, and
  then **immediately reseeds** the synthetic demonstration scenario. The reset
  returns the operator to the *intended demonstration state* the moment the
  request returns; the board is repopulated, not left blank.
- **Alternatives:** (a) Zero the seed marker and let the idempotent seeder
  repopulate on the next container startup — this was the original D-019
  choice, but it left the dashboard visibly empty until a restart, which reads
  as data loss to the operator and contradicts "restore the seed state" (§3.8).
  Rejected. (b) Reseed inside the same clear transaction — rejected so a seed
  failure still leaves a clean, empty state rather than a half-cleared one; the
  two steps stay independent (clear+commit, then seed).
- **Consequences:** Reset is now self-contained and idempotent (repeatable
  without accumulation). The seed marker is still zeroed so startup seeding
  remains a no-op when data exists. Documented in README; a volume wipe remains
  the last-resort full reset. (Supersedes the original D-019 decision.)

## D-020 — Retrospective note on milestone tracking (2026-11-11)

- **Category:** ED
- **Context:** Backend work completed across earlier sessions; frontend and
  Docker completed in this session.
- **Decision:** BUILD_STATUS.md records each milestone's gate command and the
  observed result. Entries added after the fact are marked in this journal
  rather than back-dated.
- **Reasoning:** The spec forbids fabricating historical timestamps; all
  recorded dates are the actual date of execution.

## D-021 — Fix: quick capture "Not Found" in local dev (2026-11-11)

- **Category:** ED (bug fix)
- **Context:** Quick capture reported a **"Not Found"** error when the SPA was
  run with the Vite dev server, while the containerized app at
  `http://localhost:8080` worked. Reproduction: `npm run dev` → `POST /api/tasks`
  returned `{"detail":"Not Found"}` (404) for *every* `/api/*` path, including
  `GET /api/me` and `GET /api/dashboard`.
- **Root cause:** `vite.config.ts` proxied `/api` to `http://localhost:8000` by
  default. In this development environment port 8000 was occupied by an
  unrelated service that answers `/api/*` with a generic `{"detail":"Not Found"}`.
  The proxy forwarded faithfully; the dev server's own origin returned a JSON
  "Not Found" for all API calls, so the SPA surfaced a "Not Found" error on
  capture. This is a *development-environment* misconfiguration, not a defect in
  the capture endpoint (verified: the same POST returns `201` through the
  containerized nginx origin and through the dev proxy when pointed at a real
  backend).
- **Decision:** (1) Read the proxy target via `loadEnv` so a checked-in
  `frontend/.env` (or `VITE_API_PROXY_TARGET` in the environment) selects the
  backend, keeping the `http://localhost:8000` default for a directly-run
  `uvicorn`. (2) Apply the same proxy to `vite preview`, which otherwise serves
  the production build with no `/api` proxy and reproduces the identical
  "Not Found". (3) Add `frontend/.env.example` documenting the override and the
  nginx-origin alternative. (4) Document the failure mode in the README
  "Local development" section.
- **Alternatives:** Change the default to `http://localhost:8080` — rejected: it
  would break the common `uvicorn --port 8000` workflow and couple the frontend
  default to the Compose port mapping. Add CORS + call the backend directly from
  the browser — rejected: the spec keeps the browser same-origin behind a proxy.
- **Consequences:** Dev capture works once the proxy target is a running backend.
  The default remains correct for the documented `uvicorn` workflow; Compose users
  either publish the backend port or set `VITE_API_PROXY_TARGET` to the nginx
  origin. No application code changed.

## D-022 — Configurable timezone drop-down (2026-11-11)

- **Category:** ED
- **Context:** Settings exposed the operator timezone as a free-text field, which
  invited typos that the backend then rejected (400).
- **Decision:** Add `GET /api/timezones` returning a curated IANA shortlist
  (`COMMON_TIMEZONES` in `config.py`) plus `default_timezone`, and render a
  `<select>` in Settings. The list always includes the operator's current zone
  (even if it is outside the shortlist) so the control never displays a value it
  cannot represent; the backend still accepts any valid IANA identifier.
- **Alternatives:** Ship the full `zoneinfo.available_timezones()` (~600 entries)
  — rejected as noisy for a single-operator demo. Keep free text — rejected as
  error-prone.
- **Consequences:** `TimezonesResponse` added to the response schemas; two
  integration tests cover the shortlist and the outside-shortlist case. No domain
  or application change.

## D-023 — Overdue/due-today card shading (2026-11-11)

- **Category:** PI
- **Context:** The dashboard's visual convention calls for "red: overdue, amber:
  approaching" while never relying on colour alone. Task cards previously carried
  only a coloured left border; overdue and due-today were easy to miss in a scan.
- **Decision:** Add a subtle left-to-right background gradient to `.urgency-overdue`
  and `.urgency-due` cards, plus a green left border for `.urgency-completed`. The
  existing text label and glyph remain the primary, colour-independent signals.
- **Consequences:** CSS-only; no component or contract change. Respects the print
  stylesheet, which neutralises backgrounds.

## D-024 — Quick capture captures category, due date, and priority (2026-11-11)

- **Category:** PI
- **Context:** Fast capture previously recorded only a title (defaulting the
  category server-side). Maverick's core need is to capture a responsibility
  *before it is forgotten* with enough context to be useful later.
- **Decision:** Extend `QuickCapture` to a title plus three compact, pre-defaulted
  controls — category (first configured category), due date (local today), and
  priority (normal) — while keeping one-click capture. The full dialog remains the
  path for notes and recurrence. The component now receives the category list and
  submits a `TaskCreateInput`.
- **Alternatives:** Keep title-only and force a second edit pass — rejected: adds
  friction and defeats "fast capture".
- **Consequences:** `App.tsx` passes active categories and forwards the full input;
  QuickCapture tests updated (5 passing). The backend already accepted these fields.

---

## Integration block (D-025 – D-033) — email + calendar (2026-11-12)

> These entries record the email/calendar integration work. They are written on
> the day the code was completed. The module docstrings reference these numbers;
> the earlier integration code had reused numbers already taken by D-020 – D-024,
> so the references and these entries were renumbered together into a fresh,
> non-colliding block.

## D-025 — Calendar integration behind a cache and a zero-dependency CalDAV adapter (2026-11-12)

- **Category:** PI / ED
- **Context:** Maverick wants to see what is coming without another silo, and the
  brief explicitly lists calendar awareness. READY ROOM must stay usable when the
  calendar server is slow, misconfigured, or down.
- **Decision:** Keep READY ROOM's **own cache** of provider events
  (`calendar_events` table, `CalendarEventRecord`). The dashboard and Calendar
  view read only the cache; a single explicit `POST /calendar/sync` is the only
  read path that talks to the provider, and it is best-effort — an unreachable
  provider surfaces as an `available: false` status, never a failed request. The
  CalDAV adapter drives `PROPFIND`/`REPORT`/`MKCOL`/`PUT`/`DELETE` with the
  standard library (`urllib` + `xml.etree`), so the runtime gains **zero** new
  dependencies; iCalendar parse/serialize is shared with every future adapter via
  `calendar.domain`.
- **Alternatives:** Call the provider live on every dashboard load — rejected:
  couples page latency to an external server and breaks the "app works offline"
  property. Add a CalDAV client library — rejected: an avoidable dependency for
  the handful of verbs needed.
- **Consequences:** `CalendarProvider` is a port; the CalDAV adapter is one
  implementation selected by `READY_ROOM_CALENDAR_PROVIDER`. A Google/Microsoft
  adapter is added in the registry without touching domain, services, API, or UI.

## D-026 — Mailbox is read-only; capture writes one provenance row (2026-11-12)

- **Category:** PI / ED
- **Context:** "New work arrives through email … and must be captured before it is
  forgotten." That is an *inbound* concern. Sending, moving, or deleting mail is
  out of scope and would imply mailbox ownership READY ROOM does not have.
- **Decision:** The mailbox integration is deliberately **read-only**: the API
  exposes list/read/status and a single capture action, and there is no
  send/move/delete endpoint. Capturing a message writes one `EmailSource`
  provenance row (message id, sender, subject, received time, task id). The row is
  what lets the UI mark a message "already captured" so it cannot silently spawn
  duplicates; recapturing **reuses the single row** and re-points it at the newest
  task rather than inserting a second.
- **Alternatives:** Mark messages read/moved on capture — rejected: mutates the
  operator's mailbox, which is not ours to change. Store provenance on the task
  only — rejected: "was this captured?" would then need a scan and could not be
  enforced as a single-row invariant.
- **Consequences:** `EmailSource.message_id` is unique per owner. The UI's
  captured badge is derived from this row, not from a client-side flag.

## D-027 — IMAP adapter shaped by GreenMail realities; SMTP only for seeding (2026-11-12)

- **Category:** ED
- **Context:** The demo mailbox is a self-hosted GreenMail. Two behaviours had to
  be accommodated, and the capture path looks a message up by its identifier.
- **Decision:** All `imaplib` usage lives in the IMAP adapter and is read-only
  (`SELECT`/`SEARCH`/`FETCH`), using `BODY.PEEK` so listing never marks a message
  read. (1) The mailbox is addressed by its **full** address
  (`maverick@detachment.demo`), not the local part — logging in as the local part
  creates a *different* mailbox. (2) A message is looked up by
  `HEADER Message-ID`, with a `seq-N` sequence-number fallback for messages that
  genuinely lack a `Message-ID`. A separate `MailSender` port (SMTP adapter) exists
  **only** for the seeder and demo helper; it always sets an explicit `Message-ID`
  because a seeded message without one could not be found by the capture path. The
  application request path never sends mail.
- **Alternatives:** Parse the local part off the configured username — rejected:
  silently targets the wrong mailbox on GreenMail. Require `Message-ID` — rejected:
  would make some real messages uncapturable.
- **Consequences:** `MailSender` is not part of the read-only `MailboxProvider`
  port; the two are intentionally distinct.

## D-028 — Integration seeding is separate, best-effort, and non-blocking (2026-11-12)

- **Category:** ED
- **Context:** The calendar and mail containers may still be booting when the API
  becomes ready. Blocking startup on them would delay or break the app; running
  them inline would make startup flaky.
- **Decision:** Keep the integration seeders (`IntegrationSeedService`) separate
  from the core task seed (`DemoService`). On startup the lifespan schedules each
  integration seed as an `asyncio.to_thread` task — **non-blocking** — and each
  seeder is best-effort: it retries a few times, logs on failure, and never raises.
  Each integration has its **own** marker column (`calendar_seed_version`,
  `email_seed_version`) beside the core `seed_version`, so the integrations can be
  seeded or skipped independently and never duplicate data across restarts.
- **Alternatives:** Seed synchronously during startup — rejected: couples API
  readiness to auxiliary containers. One combined marker — rejected: could not
  re-seed one integration after only the other was cleared.
- **Consequences:** `demo reset` clears all three markers, so a reset re-seeds the
  full demonstration scenario on the next startup.

## D-029 — Calendar wall-clock fidelity: naive UTC plus an IANA zone (2026-11-12)

- **Category:** ED
- **Context:** A naive datetime handed to a provider is treated as UTC, which would
  shift a "07:30 local" event to 00:30 local when read back — an unacceptable error
  for a flight-quarters brief.
- **Decision:** Store each cached event's `start`/`end` as **naive UTC** alongside
  the IANA `timezone` it is anchored to. The seed builds events with **aware** local
  datetimes (`ZoneInfo(operator_tz)`) so the intended wall-clock time survives the
  round trip. This mirrors the app-wide rule: persist naive UTC, resolve local time
  through the operator's zone.
- **Alternatives:** Store aware datetimes — rejected: inconsistent with the rest of
  the schema and the "naive UTC" invariant. Store local wall-clock with no zone —
  rejected: loses the DST anchor.
- **Consequences:** An all-day event keeps its date; a timed event keeps its local
  clock time. Covered by calendar domain and service tests.

## D-030 — Capture a calendar event into a responsibility (2026-11-12)

- **Category:** PI / ED
- **Context:** Seeing an event is not the same as owning a responsibility for it.
  Maverick should be able to turn "tow bar inspection window" into a tracked task.
- **Decision:** `POST /calendar/events/{id}/tasks` captures a cached event into a
  task and sets `calendar_events.task_id` to link them. Capture is **idempotent**:
  an already-linked event returns its existing task instead of creating a second.
  The link lives on the cache row, so the Calendar view can show "captured".
- **Alternatives:** Copy the event with no back-link — rejected: the UI could not
  show provenance and re-capturing would duplicate. A separate link table —
  rejected: one nullable column is sufficient for this cut.
- **Consequences:** `task_id` is a nullable FK-like column on `calendar_events`;
  see D-031 for how it reaches an existing volume.

## D-031 — Additive schema evolution for the new integration tables/columns (2026-11-12)

- **Category:** ED
- **Context:** `create_all` only creates missing **tables**, never alters an
  existing one. A database on a persistent volume from before the integration
  feature would lack `calendar_events.task_id` and the two seed-marker columns, and
  capture (or seeding) would fail.
- **Decision:** Extend the existing idempotent additive-migration helper inside the
  SQLAlchemy adapter to add the missing columns portably (`ALTER TABLE … ADD COLUMN`),
  including `calendar_events.task_id`, `operator_settings.calendar_seed_version`,
  and `operator_settings.email_seed_version`. Still **no Alembic** at this size
  (see D-009); the helper only adds, never drops or rewrites, and is safe to re-run.
- **Alternatives:** Adopt Alembic now — rejected: disproportionate for three
  additive columns; the trade-off remains recorded in D-009. Require a volume wipe —
  rejected: destroys user data for an additive change.
- **Consequences:** Existing volumes upgrade in place. A later Alembic migration
  would live in the same adapter and preserve the same ports.

## D-032 — Event identity and cache key (2026-11-12)

- **Category:** ED
- **Context:** Sync must update events, not duplicate them; a locally created event
  must not be deleted-and-reinserted by the next sync, which would silently drop
  its capture link.
- **Decision:** Identify a cached event by `(owner_id, uid, calendar_id)` — the
  `uid` is the provider's stable event identifier and `calendar_id` the collection
  it lives in; `href` and `sequence` are carried for provider bookkeeping. A locally
  created event is cached under the provider's **canonical** calendar id (resolved
  through the port, not the user's typed label) so a later sync finds and updates
  the same row. A unique index enforces the key.
- **Alternatives:** Key on `href` — rejected: `href` is not stable across some
  providers and is absent for local creates. Key on summary+start — rejected:
  collides for legitimate repeats.
- **Consequences:** The unique index `ix_calendar_owner_uid` makes duplicate cache
  rows impossible; the agenda returns events by keying on the same identity.

## D-033 — Mailbox provider is selected by a registry, like calendar (2026-11-12)

- **Category:** ED
- **Context:** A future mailbox backend (Graph, Gmail API, JMAP) should attach the
  same way a calendar backend does, with no changes to domain, services, API, or UI.
- **Decision:** Add `mailbox/providers/registry.py` mirroring the calendar
  registry: `build_mailbox_provider(settings)` returns the configured
  `MailboxProvider` (currently `imap`) or `None` when disabled, and rejects an
  unknown provider name as a configuration error. Disabled simply means the Mailbox
  view reports "unavailable" and the rest of READY ROOM is unaffected.
- **Alternatives:** Instantiate the IMAP provider directly in composition —
  rejected: would spread provider selection across the codebase and break the
  "select adapters in one place" rule.
- **Consequences:** `READY_ROOM_EMAIL_PROVIDER=imap|none` selects the adapter; a new
  provider is one branch here plus its adapter module.

## D-034 — CalDAV/IMAP adapter hardening found by live-container probing (2026-11-12)

- **Category:** ED
- **Context:** The integration adapters passed the in-memory test doubles but
  failed against real containers. Probing a live Radicale (`:5232`) and GreenMail
  (`:3143`) exposed defects the doubles could not: the doubles normalise ids
  idempotently and never emit a `VTIMEZONE`, so they masked real-world behaviour.
- **Decisions / fixes:**
  1. **iCalendar parsing is scoped to the `VEVENT` block.** A `VCALENDAR` may carry
     a `VTIMEZONE` whose own `DTSTART` lines describe historical transitions;
     scanning the whole payload let `DTSTART:20001029T020000` win over the event's
     real start. `parse_calendar` now extracts the first `VEVENT` first
     (regression test `test_parse_ignores_vtimezone_dtstart`).
  2. **A canonical calendar id is an absolute URL and must never be re-prefixed.**
     `resolve_calendar_id` was prepending the principal home to an already-absolute
     id, yielding `/maverick/http://radicale:5232/maverick/detachment/` → `403`.
     It now returns an absolute id unchanged (unit tests in
     `tests/unit/adapters/test_caldav_urls.py`). This bug was invisible to the
     in-memory provider because its `resolve_calendar_id` is idempotent.
  3. **`list_calendars` searches the principal home, not just the root.** Radicale
     exposes calendars at `/<user>/<calendar>/`; a root-level `PROPFIND` depth 1
     returns only the principal, so the list was empty.
  4. **The mailbox seed reconciles against the mailbox, not just a DB marker.**
     GreenMail keeps mail in memory; after a partial restart (persistent DB, fresh
     mail container) the `email_seed_version` marker said "seeded" while the
     mailbox was empty. The seeder now reseeds when the marker is set but the
     mailbox is empty (test `test_mailbox_seed_repairs_after_mail_server_restart`).
- **Consequences:** Both integrations now work end to end against real containers
  through the nginx origin. The in-memory doubles remain (they are genuine second
  adapters), but the new adapter unit tests pin the URL/parse shapes the doubles
  cannot. Lesson recorded in `AGENTS.md`: exercise a new adapter against its real
  protocol, not only against a double.

## D-035 — Demo reset also restores the optional integrations (2026-11-12)

- **Category:** ED / PI
- **Context:** `DemoService.reset` cleared the calendar cache and zeroed the
  integration seed markers, but never re-ran the integration seeders. Two
  operator-visible defects followed, both reproduced against the live stack:
  1. **Reset left the Calendar view empty.** The cached events were deleted and
     the cache was only refilled by an explicit `POST /calendar/sync`, so the
     operator had to know to sync after a reset.
  2. **Reset + restart duplicated mail.** Reset zeroed `email_seed_version`
     while GreenMail (in-memory) still held the three demo messages; the next
     backend start saw a zero marker and re-sent them — 3 → 6 messages.
- **Decision:** Make reset restore the *whole* demo state, not just tasks.
  1. `DemoService.reset` now calls a best-effort `_reseed_integrations` after the
     core reseed: it re-runs `seed_calendar_if_needed`/`seed_mailbox_if_needed`
     and then `CalendarService.sync_quietly`, so the Calendar view is populated
     the moment the reset returns. It never raises, so the base stack (no
     providers) is unaffected.
  2. The mailbox seeder is now **idempotent on the demo messages' own
     `Message-ID`s**, not only on the marker. It lists the mailbox, sends only the
     messages that are missing, and treats an unreachable mailbox as "cannot
     tell" (fall back to the marker) rather than "empty" — so a transient error
     can never duplicate mail, and a reset can never re-send mail that is still
     present.
- **Alternatives:** (a) Have reset leave integrations alone and document a manual
  sync — rejected: reset is advertised as "return to the demonstration state",
  and an empty Calendar reads as a bug. (b) Delete the demo messages from
  GreenMail before reseeding — rejected: the mailbox port is deliberately
  read-only (no delete verb, D-026); reconciliation by `Message-ID` achieves
  idempotency without widening the port.
- **Consequences:** `POST /api/demo/reset` now restores tasks, calendar, and mail
  together, and is safe to run repeatedly and across restarts. `DemoService`
  gains two optional, injectable collaborators (`integration_seed`, `calendar`),
  wired only in `composition.py`; the application layer still imports no adapter.
  Integration-seed tests cover the calendar reseed+refresh, the mailbox reseed,
  the no-duplicate-on-reset case, and the base stack with no integrations.

## D-036 — Default operator timezone is America/Denver (2026-11-12)

- **Category:** AS (assumption to validate) / ED
- **Context:** The operator's zone is how "today", urgency, and the daily
  briefing are resolved, so its default is customer-visible on first run. The
  original default was `America/New_York`; the customer asked for MST/Denver.
- **Decision:** Default to **`America/Denver`** — the IANA zone for US Mountain
  Time (MST in winter, MDT in summer, DST-aware). "MST/Denver" maps to this zone,
  not a fixed `MST` offset, so the demo stays correct across DST transitions.
  Changed in all three places a default is defined: `Settings.default_timezone`
  (`config.py`), `DEFAULT_TIMEZONE` (`domain/settings/entities.py`), and the
  `READY_ROOM_DEFAULT_TIMEZONE` value in `docker-compose.yml`.
- **Alternatives:** A fixed-offset `Etc/GMT+7` — rejected: it never observes DST
  and would drift an hour from Denver half the year. Leaving `America/New_York` —
  rejected: contradicts the customer's stated location.
- **Consequences:** New/fresh installs and `POST /api/demo/reset` use Denver
  (reset restores the operator's effective zone, which flows from this default).
  An existing database keeps whatever zone is already persisted until the
  operator changes it in Settings or the volume is wiped — deliberate, since a
  stored preference must not be silently overwritten. The default is an
  assumption about the customer's home station, to confirm with Maverick.

## D-037 — Created calendar events anchor floating local time to the operator zone (2026-11-12)

- **Category:** ED
- **Context:** The "+ Event" form uses a `datetime-local` control, which submits a
  **floating** (naive) wall-clock string such as `2026-11-12T16:00`. The service
  stored and returned it verbatim with no offset, so the DTO's `start` was
  ambiguous. The browser formats with `Intl.DateTimeFormat({ timeZone })`, which
  first interprets a naive string in the *browser's* zone and then re-projects
  into the operator's zone — so an event entered for 16:00 rendered as 18:00 for
  a viewer in Eastern time. Seeded events were unaffected because they carry an
  explicit `TZID`/offset.
- **Decision:** In `CalendarService.create_event`, a naive `start`/`end` is
  anchored to the operator's **effective timezone** (the same setting that
  resolves "today"), producing an offset-bearing value end to end. An already
  aware value passes through untouched, so API callers that send an offset or a
  `Z` are unaffected.
- **Alternatives:** Assume naive input is UTC (the `serialize_calendar` rule) —
  rejected: the UI means *local* time, so 16:00 would become 09:00 in Denver.
  Reject naive input with a 422 and force the client to send an offset —
  rejected: worse UX for a single-operator demo and a needless contract break.
- **Consequences:** The zone is resolved once, before the provider call; the
  read is a short separate unit of work (no provider I/O inside a transaction,
  matching `sync`). `serialize_calendar` still has its own "naive = UTC" rule for
  other callers, but the create path no longer feeds it a naive value.

## D-038 — CalDAV provider resolves relative event hrefs before use (2026-11-12)

- **Category:** ED
- **Context:** Surfaced while cleaning up demo data: `DELETE /api/calendar/events/{id}`
  returned HTTP 500. `list_events` cached the href exactly as CalDAV returns it —
  a **server-relative** path like `/maverick/detachment/x.ics`. `delete_event`
  then passed that straight to `urllib`, which raised `unknown url type` because
  it requires an absolute URL.
- **Decision:** Add `CalDavCalendarProvider._absolute(href)`, which resolves a
  relative href against the configured base URL and passes absolute URLs through
  unchanged. Use it in `list_events` (so the cache stores absolute hrefs) and in
  `delete_event` (so a legacy relative href already in the cache still works).
- **Alternatives:** Join only at delete time — rejected: the cache should hold
  canonical absolute hrefs. Trust the provider to return absolute hrefs —
  rejected: Radicale does not.
- **Consequences:** Deleting a cached event works whether its stored href is
  relative (pre-fix rows) or absolute (post-fix). Covered by unit tests that pin
  the URL shapes with a stubbed `_request`, so no network is touched.

## D-039 — Calendar/mailbox integrations on by default; live "arrival" injection (2026-11-12)

- **Category:** ED + PI (engineering decision, product interpretation)
- **Context:** A new requirement overrides the earlier "integrations off by
  default" stance (D-028/D-029 area): the demonstration must show work
  *arriving* — an incoming email and a calendar event — so Maverick sees how
  READY ROOM catches responsibilities before they are forgotten. The prior
  design left the integrations behind an `integrations` Compose profile with
  `*_PROVIDER=none` defaults, so a plain `docker compose up --build` produced an
  empty Calendar/Mailbox view.
- **Options considered:**
  1. Keep integrations opt-in and pre-seed only — rejected: the demo would still
     need manual setup, and nothing *arrives* during the walkthrough.
  2. Turn integrations on by default and seed at startup — accepted, but seeding
     alone is static; the operator cannot show a fresh arrival.
  3. On by default **plus** an on-demand arrival action — accepted.
- **Decision:**
  - Default `READY_ROOM_CALENDAR_PROVIDER=caldav` and
    `READY_ROOM_EMAIL_PROVIDER=imap`; the Compose profile gating is removed so
    Radicale and GreenMail start with the base stack. Opt out per integration
    with `*_PROVIDER=none` (documented in the README).
  - Add `POST /api/demo/arrivals`: `DemoService.inject_arrivals` delivers **one
    new incoming email** (via the `MailSender` port → SMTP → mailbox) and **one
    new calendar event** (via `CalendarService` → provider). It is best-effort
    per channel and returns a per-channel delivered/detail summary, so a disabled
    or unreachable integration is reported, never fatal.
  - A monotonic `demo_arrival_seq` counter on `OperatorSettings` keeps successive
    arrivals distinct (fresh message-id / event-uid); the counter is reset by
    `POST /api/demo/reset`. A small catalog rotates subjects/summaries.
  - New `DEMO_SIMULATE` permission, enforced through the same authorization path
    as every other use case.
  - `calendar_sync_on_startup` (previously defined but unused) is now wired: the
    startup task seeds the provider **and** refreshes the app cache, so the
    Calendar view is populated on first load rather than requiring a manual Sync.
- **Consequences / trade-offs:**
  - The base stack is no longer free of auxiliary containers, which is the
    explicit trade the requirement asks for; opting out restores the
    self-contained stack.
  - Reset deliberately does **not** purge the external providers (GreenMail /
    Radicale) — that data is not READY ROOM's to destroy — so repeated
    arrivals accumulate until a volume wipe or container restart. Documented in
    the README.
  - **Bug found while implementing:** `SqlAlchemySettingsRepository.save` copied
    settings fields to the row with a hand-written list, silently dropping any
    new field from the update path — exactly what happened to
    `demo_arrival_seq` (the counter never advanced, so repeated arrivals were
    identical). `save` now copies every mapped column from the single mapper.
    Regression test: `test_settings_update_persists_every_mapped_field`.
  - **Robustness fix:** the calendar seeder treated an already-present event as a
    failure ("provider unavailable") after a reset/DB-wipe with a persistent
    provider. It now reconciles against the provider's current events and only
    creates what is missing. Regression test:
    `test_calendar_seed_reconciles_against_persistent_provider`.

## D-040 — Demo reset clears the provider data too, so a reset is a true clean slate (2026-11-13)

- **Category:** ED
- **Context:** `POST /api/demo/reset` restored the demo state, but it only ever
  cleared READY ROOM's **own** rows (tasks, rules, the calendar cache, the
  `email_sources` rows) and then reseeded. It never touched the providers
  themselves. Reproduced against the live stack: inject five live arrivals, then
  reset — the mailbox went from 8 back to 8 and the calendar from 9 to 9. Each
  "Simulate arrival" left a real message in GreenMail and a real event in
  Radicale, so the two providers grew without bound across a demonstration, and
  a reset could not return the Calendar/Mailbox views to the demo baseline. The
  earlier stance ("that data is not READY ROOM's to destroy", D-039) was written
  for a *production* mailbox/calendar; here both providers are demo servers
  created and owned by this stack, so leaving injected arrivals behind is a bug,
  not a safety property.
- **Decision:** Reset clears the providers before it reseeds.
  1. `IntegrationSeedService.clear_demo_data(principal)` purges the mailbox and
     deletes every event in the demo calendar, best-effort and idempotent, and
     returns `(messages_removed, events_removed)`. A disabled or unreachable
     provider is skipped (logged), never raised, so the base stack is unaffected.
  2. `DemoService.reset` calls it between the cache clear and the reseed, so the
     provider is emptied and then repopulated to the demo baseline (3 messages,
     4 events). `ResetResultDTO`/`ResetResponse` gain `mailbox_cleared` /
     `calendar_cleared` counts so the operator can confirm the clear happened.
  3. The `MailboxProvider` port gains a `purge()` verb. It is explicitly **not**
     an operator capability — it exists solely for the demo reset and is
     documented as demo-only; the operator-facing operations
     (`list_messages`/`get_message`) stay read-only, preserving D-026's intent.
     The IMAP adapter selects the mailbox writable, flags `\Deleted`, and
     `EXPUNGE`s.
- **Alternatives:** (a) Keep the "never destroy provider data" rule and document a
  volume wipe — rejected: the whole point of a demo reset is to make the demo
  repeatable, and the demo providers are this stack's own disposable servers.
  (b) Delete only the *known* demo Message-IDs / event uids — rejected: live
  arrivals use fresh uids, so a targeted delete would still leave arrivals
  behind; a full purge of the demo calendar/mailbox is what "clean slate" means.
  (c) Reach into GreenMail/Radicale from outside the ports — rejected: that
  breaks the hexagonal boundary; the capability belongs behind the port.
- **Consequences:** A reset now returns the *entire* demo — tasks, calendar, and
  mailbox — to the baseline, repeatably and without a volume wipe. The mailbox
  port is no longer strictly read-only, so `AGENTS.md` and the README were
  updated to state that the purge is a demo-reset-only capability. The one
  pre-existing test that asserted reset does *not* re-deliver mail
  (`test_reset_does_not_duplicate_mail_already_in_server`) was updated to assert
  the new, stronger invariant (exactly the three demo messages after reset), and
  new tests cover the clear being idempotent, provider-outage-safe, and
  arrivals-then-reset returning to baseline.

## D-041 — The type gate covers the test tree, so a drifted test double cannot merge (2026-11-24)

- **Category:** ED
- **Context:** D-040 added `purge()` to the `MailboxProvider` port and updated
  the IMAP adapter, but not `tests/doubles.py::InMemoryMailboxProvider`. `main`
  went red — 35 integration tests error at collection with
  `TypeError: Can't instantiate abstract class ... with abstract method purge`
  (issue #137) — while every documented gate stayed green, because the type gate
  was `mypy app`. The drift *was* a type error; nothing was looking at it. A test
  double is a second implementation of a port, so it carries exactly the same
  obligation to satisfy the port, and it is invisible to a gate that only reads
  the application package.
- **Decision:** `[tool.mypy]` in `backend/pyproject.toml` sets
  `files = ["app", "tests"]`. The gate that runs in CI and in every WINGMAN
  validation step now type-checks the doubles against their ports, and the
  documented commands (`README.md`, `BUILD_STATUS.md`, `AGENTS.md`) match it. The
  two pre-existing `[arg-type]` errors that blocked the wider scope — the
  `make_task`/`make_rule` factories splatting `dict[str, object]` — were fixed by
  typing the override mapping as `dict[str, Any]`; no assertion changed.
- **Alternatives:** (a) Leave the gate on `app` and rely on someone running the
  suite before merge — rejected: that is the failure that produced #137, and
  `main` has no automatic gate yet (#15 is blocked on token scope). (b) Add a
  separate `mypy tests` invocation in a hand-written script — rejected: two
  commands drift, and a plain `mypy` would still tell the truth only about the
  application. (c) Suppress the factory errors with `# type: ignore` — rejected:
  the factories are correct, their annotations were not.
- **Consequences:** The stale-double failure mode is now caught statically and
  before merge: on unfixed `main` the widened gate reports exactly one error,
  `Cannot instantiate abstract class "InMemoryMailboxProvider" with abstract
  attribute "purge"`, and zero once #137 lands. `mypy` now checks 115 source
  files instead of 84, so test-only typing slack is gone; the suite still runs
  220 tests and `ruff check app tests` stays clean. Test doubles remain genuine
  second adapters and must keep up with their ports — the same rule `AGENTS.md`
  already states for exercising adapters against real protocols.

## D-042 — The quality-gate guard is structural and sweeps leaked probes (2026-12-09)

- **Category:** ED
- **Context:** The guard that protects D-041
  (`backend/tests/architecture/test_quality_gate.py`) matched the literal workflow
  line `- name: Run mypy` and then `stripped.startswith("run:")`. A harmless
  workflow refactor — renaming the step, switching to `python -m mypy`, or using a
  YAML block scalar — failed the guard even though the gate was still in force.
  Separately, the injection probe removes its temp directory in `finally`, but a
  SIGKILL (OOM or forced stop) bypasses that, leaving a type-erroring
  `tests/_gate_probe_<uuid>/probe.py` that fails every later bare `mypy` until
  deleted by hand (issue #180).
- **Decision:** The guard parses `backend-ci.yml` with `yaml.safe_load` and asserts
  on the resolved `run` command, tolerating `mypy`, `python -m mypy`, and block
  scalars while still rejecting any path argument (`mypy app`). The probe test
  sweeps stale `tests/_gate_probe_*` directories before it runs, and
  `backend/.gitignore` ignores them. The gate itself is unchanged:
  `[tool.mypy] files = ["app", "tests"]` and `check_untyped_defs = true` stay in
  force, and no `type: ignore` is added.
- **Alternatives:** (a) Keep the line-string matcher and edit the test for each
  harmless workflow change — rejected: it fails closed on safe refactors and
  invites someone to weaken it. (b) Add a separate CI job — rejected: more
  surface, same guard. (c) Only `.gitignore` the probes without sweeping —
  rejected: an ignored file still breaks bare `mypy`.
- **Consequences:** The guard now survives step renames and equivalent invocations
  and still fails on a path argument. A killed run no longer poisons the gate.
  `pytest`, bare `mypy`, and `ruff check app tests` stay green.

## D-043 — Single-holder duty positions are enforced in the database and at the repository (2026-12-09)

- **Category:** ED
- **Context:** `DutyPosition.assign` rejects overlapping assignments, but
  `SqlAlchemySquadronRepository.save_assignment` was a plain `merge` + `flush`
  and `duty_position_assignments` carried only the non-unique index
  `ix_duty_assignment_position_start (duty_position_id, started_at)`. APOLLO
  showed on PR #203 that two overlapping open holders persist when the
  repository is called directly, so any path that skips the aggregate — a
  backfill, a seed or import, or two concurrent writers — could create two open
  holders (issue #204).
- **Decision:** ZEUS (`ZEUS-2026-12-09-01`, within delegated authority)
  selected enforcement at both layers. (1) A partial unique index
  `ux_duty_assignment_open_holder` on `duty_position_assignments
  (duty_position_id)` `WHERE ended_at IS NULL`, declared with `sqlite_where`
  and `postgresql_where` so both supported dialects emit the same DDL, and
  added to existing deployments by forward migration version 4. (2) A
  repository pre-write overlap check in `save_assignment` that raises the
  domain `ConflictError` with code `overlapping_duty_assignment` for any
  interval overlap, matching the aggregate's half-open semantics. The index is
  the concurrency backstop the pre-check cannot provide; the pre-check is the
  portable, domain-shaped error the index cannot provide.
- **Alternatives:** (a) Partial index only — rejected: it constrains only rows
  with `ended_at IS NULL`, so a closed interval overlapping an open holder
  would still pass, and a violation surfaces as an opaque `PersistenceError`.
  (b) Repository check only — rejected: the check-then-flush window lets two
  concurrent writers persist two open holders. (c) A generated
  `open_holder_key` column with a plain unique index — rejected: a second
  derived column to keep in sync on every write, and it still covers only open
  rows. (d) A PostgreSQL `btree_gist` exclusion constraint — rejected: not
  portable to SQLite, which the suite also runs.
- **Consequences:** A direct `save_assignment` overlap now fails before the
  write with `ConflictError`, and two open holders cannot coexist even under
  concurrency. Ending a holder and assigning the next one still succeeds.
  SQLite and PostgreSQL both get the partial index; on any other dialect the
  index degrades to an unconditional unique index, which is stricter, so the
  repository pre-check remains the portable guarantee. Migration version 4
  fails closed with `MigrationDataConflictError` naming the offending
  positions when existing data already violates the invariant, and never
  rewrites a row.

## D-044 — ZEUS adjudication: ADR-010 execution principal, run scope, and findings T1–T6 (2026-12-10)

- **Category:** ED (architecture adjudication)
- **Decision IDs:** `ZEUS-2026-12-10-01` (run scope), `ZEUS-2026-12-10-02`
  (execution principal — `OWNER_DECISION_REQUIRED`), `ZEUS-2026-12-10-03`
  (dispositions for T1, T2, T3, T6, and the risk taxonomy)
- **Context:** ADR-010 (workflow persistence) is at r3 on **PR #226**, head
  `25c232c08d028f80494bfc15080c32f08cf884dc`, `Status: Proposed`. The
  independent THEMIS review `7587946261` bound to that head raised T1–T6; a
  supplementary review raised a `risk`-taxonomy contradiction. ATHENA queued two
  architectural questions (Z-1 from T5, Z-2 from T4) rather than deciding them.
  **No APOLLO verdict exists for `25c232c`**: the APOLLO invocation carried the
  THEMIS prompt, so its output was a second THEMIS-style review and is not gate
  evidence.
- **Governing sources examined:** `AGENTS.md` (visibility: "every repository read
  takes a `ScopeCriteria` built in one place from the resolved principal — never
  from a request field"; agents hold no roles); ADR-004 §4 ordered
  deny-by-default evaluation (identity → `ACTIVE` membership → permission →
  scope → relationship → approval) and §7 invariants; ADR-006 §8 (one pure
  visibility policy that also emits the repository filter keys); ADR-008
  (approval bound to the exact action and parameters; draft → human applies);
  ADR-013 (a hash is not declassification). Code at `c6da3af`:
  `domain/identity/principal.py` carries `roles` and no principal kind;
  `domain/authorization/authorization_service.py` documents `ActorContext` as
  assembled in the application layer from the resolved principal and never from a
  request field; `WORKFLOWS_MANAGE` is in `_ADMIN_ONLY` in
  `domain/authorization/policies.py`; `ScopeCriteria` does not yet exist under
  `backend/` (`grep -rl ScopeCriteria backend/` → 0 files).

### ZEUS-2026-12-10-01 — a run-declared `scope` may not narrow the execution principal's ceiling

- **Question (Z-1, from T5):** ADR-010 §10 builds the execution principal's
  `ScopeCriteria` from the installation's squadron plus "the run's validated
  catalog `scope` input". May a run-declared scope narrow a fixed
  system-principal ceiling, or must every catalog type carry an explicit fixed
  scope?
- **Decision:** **Every catalog type declares a fixed, code-owned scope, and the
  principal's `ScopeCriteria` is built once from that constant plus the single
  squadron. `scope` is removed from run input entirely.** No first-release type
  is `personal`; a type that needs personal data requires an explicit ADR-008
  delegation, which no first-release type uses.
- **Rationale:** A run's `input_json` is request-provenance data. Deriving a read
  boundary from it is the construction `AGENTS.md` forbids and would put a second
  visibility path beside ADR-006 §8's single policy. A fixed per-type constant
  also removes the undefined state T5 found: six of seven catalog types declare
  no scope at all, so their criterion was undefined. Least privilege holds by
  construction — a read-only capability bound to its type's own scope cannot be
  widened by any run field.
- **Alternatives rejected:** (a) run-declared scope validated as a subset of the
  creator's scope — the criterion is still built from stored request data, and
  the check is only as trustworthy as the creation path, which the scheduler also
  drives; (b) a nullable scope defaulting to squadron — two code paths and an
  implicit widening rule; (c) per-run ADR-008 delegation — no first-release type
  needs personal data, and it adds approval surface for no capability.
- **Authority:** within ZEUS delegated authority — interpretation of accepted
  `AGENTS.md`/ADR-006/ADR-004 invariants plus design of a Proposed ADR.

### ZEUS-2026-12-10-02 — the execution principal class requires an owner decision

- **Question (Z-2, from T4):** what principal class authorizes scheduler-created
  runs and background step execution, given ADR-004 has no system-principal class
  and `workflows:manage` is never delegable?
- **Decision:** **`OWNER_DECISION_REQUIRED`.** ADR-004 §4 requires a principal
  and an `ACTIVE` membership before any permission is evaluated, and §7 forbids
  privilege amplification. A `WorkflowSystemPrincipal` of kind `system`, with no
  role, no membership, and a fixed capability set, therefore adds a principal
  class and an explicit bypass of the ordered membership step to an **accepted**
  ADR (ADR-004, accepted 2026-11-24). ZEUS may interpret ADR-004; it may not
  create a principal class or amend accepted governance. ATHENA stops the §10
  principal/scope text and the §12 scheduler sentence; the rest of r4 proceeds.
- **Options for the owner:**
  - **O-1 (recommended):** amend ADR-004 with a bounded `system` principal kind —
    non-human, no role, no human permission, capability set fixed at composition
    root, never constructible from a request, excluded from the membership step
    by an explicit ordered rule, every action audited. This is what ADR-010 §10
    already describes; it makes the execution identity explicit and fixed rather
    than implicit.
  - **O-2:** no system principal. Runs execute only inline in the creating
    human's request under that human's principal; scheduled triggers stay off;
    in-flight work is not recovered after a restart. ADR-004 is untouched and
    ADR-010 narrows to synchronous durable runs, losing §8 recovery.
  - **O-3:** background execution limited to catalog types needing no
    authorization check. Smallest surface, and it makes the runner useless for
    the seven types in §2.
- **Why it is not ZEUS's:** the choice changes the authorization model every read
  path depends on. That is a reserved architecture decision, not a design detail
  inside a Proposed ADR.
- **Authority:** exceeds delegated authority — owner-reserved.

### ZEUS-2026-12-10-03 — dispositions for T1, T2, T3, T6, and the risk taxonomy

- **T1 (`input_json` carries two incompatible roles):** upheld. `input_json` is
  the immutable creation input only: digest-bound, driving idempotency and the
  approval hash. Intermediate step outputs never enter it. §9's sentence letting
  a later step keep an output "in the run's bounded `input_json`" is withdrawn; a
  type whose later step needs an earlier output either re-reads its declared
  source or is not admitted to the catalog. The final proposal stays in
  `output_json`, written once at the terminal transition.
- **T2 (approval bound to the pre-execution input, not the proposal):** upheld,
  and resolved by separating two gated moments. `waiting_approval` is a
  pre-execution state used **only** for types whose steps themselves perform a
  consequential action. Approval of a produced proposal is ADR-008's ordinary
  draft → human approves → human applies path over `output_json`, with no
  `waiting_approval` state and no second approval store. R-WF-02's approvals
  linkage is satisfied by ADR-008 approval records referencing the run id and the
  proposal digest.
- **T3 (run reads filter by `squadron_id` only):** upheld. Squadron filtering in
  SQL is necessary but not sufficient: `input_json` and `output_json` describe
  tasks, so they are returned only through the same ADR-006 §8 visibility policy
  as every other read path. A `read_only` member must not read run content
  describing tasks outside its visibility.
- **T6 (`deadline_at` versus `waiting_approval`):** upheld. `deadline_at` bounds
  execution only. A `waiting_approval` run never fails on that deadline — it is
  waiting on a human. Approval expiry is ADR-008's rule; when the runner observes
  an expired approval it moves the run to `failed` with `approval_expired`. §3,
  §4, and §6 must state that consistently.
- **`risk` taxonomy:** upheld. `risk` is a fixed enum `{read_only,
  proposes_writes}`. `proposes_writes` means the run produces a proposal a human
  applies and the run never writes domain state itself; it is not a marker for a
  type that writes. A type that would write domain state is not in the catalog.
  The contradictory second definition is deleted.
- **Authority:** within delegated authority — design of a Proposed ADR plus
  application of accepted ADR-006/ADR-008/ADR-013 invariants.

### Conditions, limits, and follow-up

- This decision authorizes no merge. ADR-010 acceptance remains owner-reserved
  and r4 must keep `Status: Proposed`.
- PR #226's gate stands at unmet {3, 5, 6, 8}: no APOLLO verdict exists for its
  head, five MEDIUM findings are open, acceptance criteria are unmet, and ADR
  acceptance is owner-reserved.
- A fresh independent APOLLO run and a fresh independent THEMIS review are
  required for any new head. `VERIFIED_WITH_GAPS` is never acceptance.
- **ATHENA next action:** revise ADR-010 to r4 applying ZEUS-2026-12-10-01 and
  ZEUS-2026-12-10-03; mark §10 and the §12 scheduler sentence as blocked on the
  Z-2 owner decision; then obtain fresh APOLLO and THEMIS evidence on the new
  head. Do not describe r4 as gate-ready while §10 is unresolved.


## D-045 — ZEUS adjudication: ADR-010 tenancy column and task-centric run visibility (2026-12-10)

- **Category:** ED (architecture adjudication)
- **Decision IDs:** `ZEUS-2026-12-10-04` (tenancy column, Z-3), `ZEUS-2026-12-10-05`
  (task-centric run visibility cap, Z-4)
- **Context:** ADR-010 (workflow persistence) is at r5 on **PR #226**, head
  `8f81ad69fd39116047a3f667bfaa6ac7400b7801`, `Status: Proposed`. The independent
  THEMIS review `7590654482` bound to that head returned `REJECT` with one HIGH
  (M3: a task-centric run's content is not capped by the referenced task's own
  ADR-006 §8 policy, so a squadron-scope type taking a `task_id` can expose
  team/share-scoped task content) and a MEDIUM (the `initiated_by_user_id`
  column and the owner-less `workflow_run_steps` do not visibly satisfy the
  AGENTS.md `owner_id` invariant). ATHENA queued the two architectural questions
  (Z-3, Z-4) rather than deciding them; APOLLO returned `VERIFIED` for the same
  head, but a `VERIFIED` does not resolve a THEMIS `REJECT`.
- **Governing sources examined:** `AGENTS.md` — "A task's visibility is computed
  once by a single pure policy that also emits the repository filter keys … List
  paths filter in SQL, never post-fetch"; "Every squadron-scoped table carries
  `squadron_id` **and** keeps `owner_id` ('whose record' is not 'which
  tenant')", with `decision_audit_records` the one documented exception; ADR-006
  §8 (one pure visibility policy emitting the owner/assignee/share/team/squadron
  filter keys); ADR-005 (`ScopeCriteria`, squadron as a data-access boundary).
  Code at `0b0364e`: no workflow table/runner/route exists; `ScopeCriteria` does
  not yet exist under `backend/`.

### ZEUS-2026-12-10-04 — the accountability column is `owner_id`; step rows carry it too

- **Question (Z-3, from the tenancy MEDIUM):** may `workflow_runs.initiated_by_user_id`
  satisfy the AGENTS.md `owner_id` invariant as an alias, or must the column be
  named `owner_id`? What is the owner column for `workflow_run_steps`?
- **Decision:** **Rename `workflow_runs.initiated_by_user_id` to `owner_id`
  (text, not null). Add `owner_id` (text, not null) to `workflow_run_steps`,
  copied from the parent run at append time.** `owner_id` holds the accountable
  human whose record the run is — the manual creator, or, for a scheduled run,
  the recorded accountable operator. It is "whose record", never "which
  tenant"; `squadron_id` remains the tenant key.
- **Rationale:** The invariant is a durable, accepted repository rule and names
  the column explicitly. `decision_audit_records` is the only documented
  exception, and it is justified (append-only evidence with no principal id);
  workflow runs are ordinary squadron-scoped rows and are not that exception.
  `initiated_by_user_id` is also semantically narrower than the invariant: it
  conflates "owner of the record" with "who triggered it", and for a scheduled
  run the accountable operator *is* the record's owner. Naming it `owner_id`
  makes the invariant visibly satisfied and removes an implementer's need to
  infer an alias. Denormalising `owner_id` onto step rows keeps the invariant
  literally true for a second squadron-scoped table and lets step reads filter
  by owner without a join to the run; the write happens in the same transaction
  as the step append, so the copy cannot drift.
- **Alternatives rejected:** (a) keep `initiated_by_user_id` and record an
  "alias" exception — the invariant admits one documented exception, and adding
  a second for a column that can simply be named correctly is drift; (b) keep
  both `owner_id` and a separate `initiated_by_user_id` "trigger" column — for a
  manual run they are the same human, and for a scheduled run there is no human
  trigger (the scheduler is the blocked Z-2 component), so the second column
  would be null in every first-release case and would invite exactly the
  initiator-versus-owner confusion the invariant exists to prevent.
- **Consequences for §10:** §10's "the accountable operator recorded as
  `initiated_by_user_id`" becomes "recorded as `owner_id`". `owner_id` remains an
  accountability record only; the runner never impersonates it and never
  inherits its permissions (unchanged).
- **Authority:** within ZEUS delegated authority — interpretation and application
  of an accepted `AGENTS.md` invariant to a Proposed ADR's schema. No governance
  change; the exception list is not amended.

### ZEUS-2026-12-10-05 — task-centric run content is capped by the referenced task's policy, joined in SQL

- **Question (Z-4, from the HIGH M3):** what rule caps the visibility of a
  task-centric run's content, given `primary_task_id` is not one of ADR-006 §8's
  filter keys, and which of `scope_team_id` / `primary_task_id` governs when both
  are set?
- **Decision:** **A run's content visibility is the conjunction of (a) the run
  row's own scope keys and (b) when `primary_task_id` is set, the referenced
  task's full ADR-006 §8 visibility policy, applied through a SQL join/subquery
  to `tasks` in the same `WHERE` clause — never post-fetch.** The type's fixed
  scope is a ceiling only; it never widens the referenced task's visibility. When
  both `scope_team_id` and `primary_task_id` are set (`task_owner_recommendation`),
  the effective predicate is the **AND** of both: `scope_team_id` narrows to the
  type's team, and `primary_task_id` adds the referenced task's own policy; the
  narrower (task) policy governs, and a conflict between them yields the
  intersection, never the union. For a task-centric type whose fixed scope is
  `squadron` (`deadline_follow_up_draft`), `scope_team_id` is null and the only
  content cap is the referenced task's policy — which is the fix for the HIGH.
- **Rationale:** `AGENTS.md` requires one pure visibility policy, applied in SQL
  on every read path. `primary_task_id` is a resource reference, not a filter
  key; the correct way to honour the referenced task's policy is to join the
  task's own §8 predicate, not to trust the type's fixed scope. Treating the
  fixed scope as a ceiling that the task policy can only narrow preserves least
  privilege: a `squadron`-scope type cannot expose a team- or share-scoped task's
  draft. The conjunction rule removes the "no stated precedence" ambiguity the
  review found for the team case.
- **Alternatives rejected:** (b) forbid a task-centric type whose fixed scope is
  wider than the task's scope — the task's scope is runtime data, so this cannot
  be enforced at catalog-authoring time; (c) split the catalog so `squadron`-scope
  types cannot take a `task_id` input — arbitrarily narrows the catalog and does
  not fix the general task-centric case (`task_owner_recommendation` is `team` and
  still needs the join).
- **Consequences for §1/§11:** §1's claim that `primary_task_id` "carries the
  ADR-006 §8 filter keys" is corrected: it references a task whose policy is
  joined. §11 states the join, the ceiling rule, and the conjunction precedence.
  `scope_team_id` stays a real indexed pre-filter; it is never the sole cap for a
  task-centric type.
- **Authority:** within ZEUS delegated authority — application of accepted
  `AGENTS.md`/ADR-006 §8 invariants to a Proposed ADR.

### Conditions, limits, and follow-up

- This decision authorizes no merge. ADR-010 acceptance remains owner-reserved
  and r6 keeps `Status: Proposed`.
- The §10 execution principal and the §12 scheduler sentence remain blocked on
  the earlier owner decision `ZEUS-2026-12-10-02` (Z-2, issue #12); these two
  decisions do not touch them.
- **ID hygiene:** `D-045` is the next free identifier on `main` after `D-044`.
  Unmerged PR #216 carries its own branch-local `D-044` (a different record); if
  it merges, the identifier must be reconciled then. This record uses the ZEUS
  decision-ID namespace `ZEUS-2026-12-10-04/05`, distinct from D-044's `-01/02/03`.
- **ATHENA next action:** revise ADR-010 to r6 on PR #226 applying
  ZEUS-2026-12-10-04 (rename/add `owner_id`) and ZEUS-2026-12-10-05 (task-centric
  visibility join), resolve the THEMIS M2/M4 MEDIUMs and the four LOWs and
  APOLLO's three wording notes, keep §10/§12 blocked on Z-2, then obtain fresh
  APOLLO and THEMIS on the new head.


## D-046 — ZEUS adjudication: ADR-010 artifact scope, team resolution, suspension clock, and run error code (2026-12-10)

- **Category:** ED (architecture adjudication)
- **Decision ID:** `ZEUS-2026-12-10-06`
- **Authority:** within ZEUS's delegated adjudication authority. This decision interprets and
  applies existing accepted invariants (ADR-004, ADR-005, ADR-006 §8, ADR-007, `AGENTS.md`); it
  changes no accepted ADR, no governance rule, and no security policy. It authorizes no merge, no
  deployment, and no destructive action, and it does not replace APOLLO verification or THEMIS
  review. Owner-reserved decisions (ADR-010 acceptance, Z-2) are untouched; Z-3 was decided
  within delegated authority in `D-045`.
- **Context:** ADR-010 (workflow persistence) is at r6 on **PR #226**, head
  `127be92a`, `Status: Proposed`. Fresh independent review of that head returned
  THEMIS `REJECT` with one HIGH and two MEDIUMs, and APOLLO `VERIFIED_WITH_GAPS`
  with one material gap (G-1) plus several LOWs. ATHENA framed four bounded
  technical questions for ZEUS rather than deciding them: (a) how aggregate run
  content is bounded when §11's opening rule requires per-item ADR-006 §8
  visibility but no persisted aggregate can carry it; (b) how `scope_team_id` is
  resolved for a `team`-scope type without deriving scope from run input; (c)
  how a "suspended" `deadline_at` is represented; (d) whether a run-level
  `error_code` is required.
- **Governing sources examined:** `AGENTS.md` — "A task's visibility is computed
  once by a single pure policy that also emits the repository filter keys … List
  paths filter in SQL, never post-fetch"; "Every squadron-scoped table carries
  `squadron_id` **and** keeps `owner_id`"; and the recorded posture that ASK
  GOOSE task context is owner-scoped and "under-discloses … never
  over-discloses". ADR-006 §8 (one pure policy emitting the visibility filter
  keys); ADR-004 (scope-aware, deny-by-default authorization); ADR-005
  (`ScopeCriteria`, squadron as a data-access boundary). Code at `0b0364e`: no
  workflow table, runner, or route exists yet, so this is a design decision, not
  a code change.

### ZEUS-2026-12-10-06a — aggregate content is exact-scope, at generation and at read (r6 HIGH)

- **Question:** r6's opening rule says "a read of run content is returned only
  through the same ADR-006 §8 visibility policy", but its "Non-task content"
  bullet filters a non-task run by `squadron_id` alone. A `squadron`-scope
  briefing is composed from tasks across many visibility scopes, so it cannot be
  *generated* from facts a single reader can see, and `output_json` is a
  persisted artifact, not a live query. How is aggregate content bounded?
- **Options considered:**
  1. **Exact-scope aggregates (chosen).** A run declares a code-owned `artifact`
     class: `task`-bound, or `squadron`/`team` aggregate. An aggregate is
     generated only from facts of that exact scope class and read by exactly the
     principals who can see that class. Personal/shared facts never enter a
     persisted aggregate; a type that cannot be built from exact-scope facts is
     not admitted.
  2. **Per-reader projection.** Persist one artifact per reader; rejected —
     unbounded fan-out, and the artifact would still be a stale snapshot of a
     policy that changes.
  3. **Per-item redaction at read.** Store per-item visibility and filter at
     read; rejected — the SQL-expressible invariant cannot hold for a nested
     JSON artifact, and it is post-fetch filtering by another name.
- **Evidence and tradeoffs:** Option 1 is the only option whose read predicate
  is the same SQL-expressible class used at generation, so "every permitted
  reader can already see every fact" holds without a second visibility path. Its
  cost is deliberate **under-disclosure**: a squadron briefing covers only
  squadron-scope work, and a team turnover package only that team's team-scope
  work. That is the same posture AGENTS.md already accepts for ASK GOOSE context
  ("under-discloses … never over-discloses"). Options 2 and 3 reintroduce a
  second visibility path or unbounded storage.
- **Decision:** §2 gains a closed `artifact` enum and per-type values; §11's
  opening rule is reconciled with a per-class bullet that states the same
  predicate at generation and at read. No first-release type may include a
  personal- or shared-scope fact in a persisted aggregate.
- **Consequences:** a later per-item visibility read model may widen a type's
  artifact class in a new revision; this ADR does not assume it.

### ZEUS-2026-12-10-06b — `scope_team_id` is a resolved resource reference (r6 MEDIUM)

- **Question:** §1 says `scope_team_id` is "the team the type's fixed `team`
  scope resolved to at creation", but §2.1 says scope is never derived from run
  data. For `duty_turnover_package` (input `team_id`) and
  `recurring_responsibility_preparation` (input `rule_id`), how is the team
  value obtained without making scope a run input?
- **Decision:** the scope **kind** remains a property of the type and is never
  run input; the team **value** comes from a validated `team_id` resource
  reference in the typed input (directly, or via the rule the type names). At
  creation the use case resolves it to an existing team in the single squadron
  and stores it as `scope_team_id`. The resolved value is a **read predicate,
  never an authority grant**: `workflows:manage` authorizes creation; the team
  only narrows artifact content and readership. An unresolvable `team_id` is a
  `422`.
- **Rationale:** this keeps "a run cannot declare its scope" true (the kind is
  fixed) while acknowledging that a team-scoped artifact must name a team. The
  alternative — banning `team_id` inputs — would make `duty_turnover_package`
  impossible.

### ZEUS-2026-12-10-06c — suspension is recorded by `waiting_since` (r6 MEDIUM)

- **Question:** §1 allows `deadline_at` to be null and §3/§4 say it is "suspended"
  while parked, but no column records the suspension, so a resumed run's budget
  cannot be reconstructed.
- **Decision:** `deadline_at` is **not null** (set at creation from the catalog's
  budget). `waiting_since` is added. Entering `waiting_approval` sets it; leaving
  (approval, cancel, or expiry) adds `now - waiting_since` to `deadline_at` and
  clears it in the same guarded update. A run with `waiting_since` set is never
  evaluated against `deadline_at`.
- **Rationale:** the arithmetic uses only clock-port reads, so it is a pure,
  sleep-free unit test, and the suspension is a recorded fact rather than an
  implied state.

### ZEUS-2026-12-10-06d — the run carries a closed `error_code` (APOLLO G-1)

- **Question:** APOLLO G-1 observed that §8 referenced `error_code` on
  `workflow_runs` but §1 never declared the column.
- **Decision:** §1 adds `error_code` (closed enum `deadline_exceeded` |
  `approval_expired` | `abandoned` | `step_failed` | `denied`), written in the
  same guarded terminal update as `last_error`, which is redefined as its
  bounded, redacted human-readable message. Null for `succeeded` and for a
  non-terminal run.
- **Rationale:** a reader must not have to infer why a run stopped from the last
  step row, and a closed enum keeps the API contract stable.

### Conditions, limits, and follow-up

- This decision authorizes no merge. ADR-010 acceptance remains owner-reserved;
  r7 keeps `Status: Proposed`.
- §10's execution principal and §12's scheduler sentence remain blocked on the
  owner decision `ZEUS-2026-12-10-02` (Z-2, issue #12); this decision does not
  touch them.
- **ID hygiene:** `D-046` follows `D-045`; both are introduced by PR #226, so the next
  identifier free on `main` is `D-045`. Unmerged PR #216 carries its own branch-local
  `D-044`; if it merges, the identifier must be reconciled then. This record uses decision ID
  `ZEUS-2026-12-10-06`, continuing the D-045 namespace.
- **ATHENA next action:** revise ADR-010 to r7 on PR #226 applying
  ZEUS-2026-12-10-06a–d and the review LOWs, keep §10/§12 blocked on Z-2, then
  obtain fresh APOLLO and THEMIS review on the new head.

## D-047 — ZEUS adjudication: owner-scoped artifact class, completed team derivation, cancelled code, and task-bound content (2026-12-10)

- **Category:** ED (architecture adjudication)
- **Decision ID:** `ZEUS-2026-12-10-07`
- **Authority:** within ZEUS's delegated adjudication authority. It interprets and applies accepted
  invariants (ADR-004 scope-aware authorization, ADR-005 `ScopeCriteria`/`owner_id`, ADR-006 §8,
  ADR-007 occurrence snapshots, the `AGENTS.md` "under-discloses, never over-discloses" posture) and
  corrects ADR-010's own draft text. It changes no accepted ADR, governance rule, or security policy,
  and it authorizes no merge, deployment, or destructive action. It does not replace APOLLO
  verification or THEMIS review, and it cannot alter either verdict. ADR-010 acceptance remains
  owner-reserved on issue #12.
- **Context:** ADR-010 (workflow persistence) is at r7 on **PR #226**, head `0578126`, `Status:
  Proposed`. Fresh independent review of that head returned THEMIS `REJECT` (one HIGH, three MEDIUMs,
  three LOWs) and APOLLO `VERIFIED_WITH_GAPS` (one LOW gap: D-046 carried no explicit authority
  line). ATHENA framed the findings as bounded technical questions rather than deciding them.
- **Governing sources examined:** `AGENTS.md` — "A task's visibility is computed once by a single
  pure policy … List paths filter in SQL, never post-fetch"; "Every squadron-scoped table carries
  `squadron_id` **and** keeps `owner_id`"; "ASK GOOSE task context is owner-scoped … it never
  over-discloses". ADR-004 §6 (never-delegable list); ADR-005 §1/§2; ADR-006 §5 (mailbox/calendar
  capture is `personal`), §8; ADR-007 (occurrences snapshot scope and owner; the rule evolves). Code
  at `main 0b0364e` verified by THEMIS: `EmailSourceRow`/`CalendarEventRow` are `owner_id`-scoped
  (`models.py:128-175`); `RecurrenceRuleRow` has no `team_id`/`scope` (`models.py:67-90`);
  `TaskRow` has both (`models.py:35-57`).

### ZEUS-2026-12-10-07a — the artifact class covers every fact a type reads (r7 HIGH)

- **Question:** `task_capture_classification` reads an `owner_id`-scoped mailbox/calendar source yet
  was declared a `squadron` aggregate, so a personal fact could enter a squadron-readable run. Is it
  removed from the first catalog, bound to the source owner, or restricted to squadron-visible
  sources?
- **Decision:** add a third artifact value, `owner`-scoped, and apply the admission rule to every
  fact a type reads, not only to tasks. `task_capture_classification` becomes the single
  `owner`-scoped type: its `source_id` must name a source whose `owner_id` equals the run's
  `owner_id` (another owner's source is a `404`, not a `403` — superseded by `D-048` §08c and
  `D-049` §09a), and the run's content is read under the SQL predicate `owner_id = principal`, never
  `squadron_id` alone.
- **Rationale:** the type is genuinely useful — classifying your own captured mail into a task
  proposal is the narrow, obvious first use — and removing it would drop a spec §11 capability for a
  drafting defect. Binding it to the owner keeps the capability while making over-disclosure
  impossible by construction: the only reader is the person whose mailbox it is. Restricting it to
  squadron-visible sources would exclude every mailbox and calendar row in the current schema, which
  is effectively removal with extra words.
- **Tradeoff:** `owner` is a run scope kind, not a fifth task visibility scope; `AGENTS.md`'s
  four-scope rule is about tasks and is untouched. The cost is one more enum value and one more §11
  bullet, and the type cannot serve a team-wide capture queue — which it never could safely.

### ZEUS-2026-12-10-07b — the team value is stated per type, and the absolute sentence is removed (r7 MEDIUM)

- **Question:** `scope_team_id` was resolvable for one of three `team`-scope types, the rule
  reference is not representable in the current schema, and line 190 still said the read boundary
  came from "nothing else in the run's `input_json`".
- **Decision:** state the derivation for all three types (§2.1 table): `duty_turnover_package` from
  its `team_id` input; `task_owner_recommendation` from the referenced task's `team_id` with
  `scope = team`; `recurring_responsibility_preparation` from the `team_id` of the series' most
  recent occurrence task, whose `scope` must be `team`. Reword line 190 to separate the fixed scope
  *kind* from the validated team *value*.
- **Rationale:** scope lives on the occurrence `TaskRow` under ADR-007's snapshot, so the occurrence
  is the only schema-representable source of a series' team; deriving from the latest occurrence also
  makes the "personal series promoted to team aggregate" case impossible. The reworded sentence keeps
  the r6 invariant (no run field chooses the scope kind) without asserting something false.
- **Tradeoff:** a series whose latest occurrence is personal or shared is rejected rather than
  supported; that is deliberate under-disclosure.

### ZEUS-2026-12-10-07c — `cancelled` is in the closed `error_code` enum (r7 MEDIUM)

- **Decision:** `cancelled` joins `deadline_exceeded` | `approval_expired` | `abandoned` |
  `step_failed` | `denied`, and §3 states that a cancelled run carries `error_code = cancelled`.
- **Rationale:** §3 already declares `cancelled` terminal and "not success"; leaving it out of a
  closed enum whose rule says "always writes `error_code` for a non-success terminal state" makes the
  contract self-contradictory. Adding the value is smaller than carving out an exception, and it
  keeps "why did this run stop?" answerable from one column.

### ZEUS-2026-12-10-07d — a task-bound artifact's content is bounded, not only its readership (r7 MEDIUM)

- **Decision:** extend the "every permitted reader can already see every fact it contains" rule to
  task-bound artifacts. `task_owner_recommendation` may state ranking reasons only from facts visible
  under the referenced task's ADR-006 §8 policy — the task itself plus a candidate's identity and
  duty/team position — and must omit a reason it cannot source that way.
- **Rationale:** bounding *who* may read a run does not bound *what* it says; a ranking reason drawn
  from another user's workload would over-disclose to a reader entitled only to the referenced task.
  Omission is the safe default the repository already prefers.

### ZEUS-2026-12-10-07e — two LOW corrections

- **Decision:** `budget_seconds` becomes a catalog field (it was referenced but never declared), and
  the parked interval is `max(0, now - waiting_since)` so a backward clock step extends nothing.
- **Rationale:** both are dangling or unguarded arithmetic in a document implementers will follow
  literally; neither changes a design position.

### Conditions, limits, and follow-up

- This decision authorizes no merge. ADR-010 acceptance remains owner-reserved; r8 keeps `Status:
  Proposed`.
- §10's execution principal and §12's scheduler sentence remain blocked on `ZEUS-2026-12-10-02`
  (Z-2, issue #12); this decision does not touch them.
- **ID hygiene:** `D-047` is the next free identifier after `D-046`. Unmerged PR #216 carries a
  branch-local `D-044`; if it merges, identifiers must be reconciled then. This record uses
  `ZEUS-2026-12-10-07`, continuing the D-045/D-046 namespace.
- **ATHENA next action:** revise ADR-010 to r8 on PR #226 applying ZEUS-2026-12-10-07a–e, keep
  §10/§12 blocked on Z-2, then obtain fresh APOLLO and THEMIS review of the new head before any merge
  decision.

## D-048 — ZEUS adjudication: ADR-010 §10 team value, W7 owner scope, and the owner-scoped denial code (2026-12-10)

- **Category:** ED (architecture adjudication)
- **Decision ID:** `ZEUS-2026-12-10-08`
- **Authority:** within ZEUS's delegated adjudication authority. It interprets and applies accepted
  invariants (ADR-005 §2 denial codes, ADR-006 §4, ADR-010 §11's own mechanism, the `AGENTS.md`
  "Denial codes are a stable API contract" rule) and corrects ADR-010's own draft text. It changes no
  accepted ADR, governance rule, or security policy; it authorizes no merge, deployment, or
  destructive action; it does not replace APOLLO verification or THEMIS review and cannot alter
  either verdict. ADR-010 acceptance remains owner-reserved on issue #12.
- **Context:** ADR-010 at r8 on **PR #226**, head `edbdb6f14909a7c41df085fbe72302282ccdc974`. Fresh
  independent review of that head returned THEMIS `APPROVE_WITH_NOTES` (three MEDIUMs, four LOWs,
  stated as "not integration blockers") and APOLLO `VERIFIED` with no unresolved gap. ATHENA framed
  each finding as a bounded technical question rather than deciding it.
- **Governing sources examined:** ADR-005 §2 (a same-squadron scope denial returns `403` with the
  ADR-004 code, `forbidden_ownership` for personal scope); ADR-006 §4 (`forbidden_ownership` for
  personal-scope denials, `404` for any id in another squadron) and §5 (mailbox/calendar capture is
  `personal`); ADR-010 §11 (cross-squadron `404`; in-squadron scope denial `403` with its stable
  code); `AGENTS.md` ("Denial codes are a stable API contract"); `D-045` (Z-3 decided within
  delegated authority); `D-047` §07a/§07b.

### ZEUS-2026-12-10-08a — the team value comes from an `input_json` reference; the scope kind never does

- **Question:** §10 still said the read boundary is built from the fixed scope "and from nothing in
  the run's `input_json`", contradicting §2.1's per-type team derivation for all three `team`-scope
  types.
- **Decision:** §10 now states the boundary is built from the installation's squadron, the type's
  fixed `scope` constant, and — for a `team`-scope type — the team *value* derived from the validated
  `input_json` **resource reference**. The scope *kind* is never run input; only the team value is
  resolved from a reference, and it can only narrow the read. The r8 revision note and D-047 §07b are
  corrected to say "reworded in §2.1", not "removed": the §10 twin survived r8.
- **Rationale:** the two sentences described different things (kind vs value) but read as
  contradictory. Stating both explicitly keeps the r6 invariant (no run field chooses the scope)
  without asserting something false about `team`-scope types.
- **Conditions:** no change to §11's mechanism or to the §10 text blocked on Z-2.

### ZEUS-2026-12-10-08b — W7 records the `owner` scope

- **Question:** W7 still answered that every type's fixed scope is `team`/`squadron`, which r8's
  `owner`-scoped type made false.
- **Decision:** W7 now separates personal-scope *task* data (still excluded, still requiring an
  ADR-008 delegation) from the owner's own personal mailbox/calendar resources (in scope for the
  single `owner`-scoped type, readable by nobody else).
- **Rationale:** the open-questions table must not contradict the catalog; the distinction is the
  same one D-047 §07a drew.

### ZEUS-2026-12-10-08c — another user's owner-scoped source returns `403` `forbidden_ownership`

- **Question:** §2.1 said another owner's source is a `404`; ADR-005 §2 and ADR-006 §4 map a
  same-squadron personal-scope denial to `403` `forbidden_ownership`, and ADR-010 §11 already states
  that split.
- **Decision:** align §2.1 to the accepted contract: a same-squadron source owned by another user is
  a personal-scope denial and returns `403` `forbidden_ownership`; a source id in another squadron
  returns `404`. D-047 §07a's parenthetical (`404`, not `403`) is superseded by this decision and
  left in place as history.
- **Rationale:** changing a stable denial code refines an accepted ADR (ADR-005 §2), which ZEUS
  cannot do without owner approval; and §2.1 was cross-ADR inconsistent with it. Aligning costs
  nothing in disclosure: a `403` is returned only for a row the scoped read actually returned.
- **Correction (`D-049` §09a, r10):** the sentence that stood here claimed ADR-010 §11 "already
  implements the `403`/`404` split". It did not: §11's owner bullet filtered `owner_id` in SQL, so
  another owner's run was never returned and mapped to `404`. §11 now states the split explicitly
  (list paths filter `owner_id`; a single-row read returns `403 forbidden_ownership`; cross-squadron
  stays `404`) and names the squadron-scoped source lookup the creation path needs.
- **Rejected alternative:** record a deliberate `404` refinement for owner-scoped tables — correct in
  spirit, but it edits an accepted ADR's denial contract and therefore needs the owner, not ZEUS.

### ZEUS-2026-12-10-08d — record-hygiene corrections (LOWs)

- **Decision:** D-046 no longer lists Z-3 as owner-reserved (Z-3 was decided within delegated
  authority in `D-045`); D-046's ID-hygiene sentence now says D-046 follows D-045, both introduced by
  PR #226; the §1 `scope_team_id` note covers `owner`-scoped runs and says "`team`-scope type"
  rather than "`team` artifact".
- **Rationale:** each is a checkable factual statement, and each misstated it.

### Conditions, limits, and follow-up

- This decision authorizes no merge. ADR-010 acceptance remains owner-reserved; r9 keeps `Status:
  Proposed`.
- §10's execution principal and §12's scheduler sentence remain blocked on `ZEUS-2026-12-10-02`
  (Z-2, issue #12); this decision does not touch them.
- **ID hygiene:** `D-048` follows `D-047`; all of `D-045`–`D-048` are introduced by PR #226.
- **ATHENA next action:** push r9 on PR #226, then obtain fresh APOLLO and THEMIS review of the new
  head before any merge decision.

## D-049 — ADR-010 r10: one owner-scoped rule, execution-principal limit, and replay authorization

- **Decision IDs:** `ZEUS-2026-12-10-09` (`09a`-`09e`)
- **Timestamp:** 2026-12-10 (UTC)
- **Question / task:** PR #226, ADR-010 (`Proposed`), head `a81cade5ace4cb43801c493dea8678de74738e2e`.
  The r9 THEMIS review returned `APPROVE_WITH_NOTES` with five MEDIUM findings (M1 abandoned
  transition absent from §3; M2 owner-scoped denial inconsistent between §2.1 and §11 and no specified
  squadron-scoped source lookup; M3 §1 `scope_team_id` note names only `team_id`; M4 §12 claims an
  implemented human-initiated path while §10 blocks the execution principal; M5 idempotent replay is
  not tied to the owner or to the §11 read predicate) and six LOW findings (L1-L6). The r9 APOLLO
  verification returned `VERIFIED_WITH_GAPS` with one documentation gap: the ADR's `## Validation` and
  `## References` still cited only D-046/D-047 and omitted D-048. APOLLO's adapter mapping is
  non-acceptance, so the gate cannot pass at that head regardless of THEMIS.
- **Applicable authority and documents:** `AGENTS.md` (derived authority, stable denial codes, scoped
  SQL filtering, append-only history); ADR-004 §4/§6; ADR-005 §2; ADR-006 §4/§8; ADR-007; ADR-008 §7;
  the spec `docs/SQUADRON_PLATFORM_EXPANSION.md` §11; decisions `D-045`-`D-048`; issue #12.
- **Options considered:** (M2) (a) keep `404` for another owner's source and record it as a deliberate
  refinement of ADR-005 §2/ADR-006 §4, or (b) keep `403` and specify the read path that makes it
  honest. (M4) (a) claim a human-initiated run executes inline under the creator's principal, (b) state
  that all run execution is blocked on Z-2 and limit AC5 to the non-executing parts, or (c) mark the
  whole ADR blocked. (M5) (a) leave the key squadron-scoped and document authorization, or (b) scope
  uniqueness to the owner as well.
- **Decision:**
  - **09a (M2):** option (b). One owner-scoped rule, stated once in §11 and used at every entry point:
    list paths add `owner_id = principal` in SQL (no count/pagination leak); a single-row read applies
    the squadron predicate then the personal-scope policy and returns `403 forbidden_ownership` for
    another owner's run in the same squadron; a cross-squadron id stays `404`; the creation-time source
    check uses the same split and therefore needs a **squadron-scoped source lookup** confined to that
    check. Option (a) is rejected because it edits an accepted ADR's denial contract, which is
    owner-reserved.
  - **09b (M4):** option (b). §12 states that run *execution*, not only scheduled creation, needs the
    Z-2 principal, and AC5 records the limit. Option (a) is rejected as factually wrong: the runner has
    no live request, so no run executes inline under its creator. Option (c) is rejected as
    over-broad: the schema, catalog, repository, and routes are implementable and useful on their own.
  - **09c (M5):** option (b) plus an ordering rule: uniqueness is `(squadron_id, owner_id,
    idempotency_key)`, and a replay is authorized exactly like a fresh creation — permission and
    source-ownership checks before the idempotency lookup — with the returned run still filtered by
    §11.
  - **09d (M1, M3, L1-L6):** add the missing §3 rows for `running -> failed (abandoned)` and the
    mid-step `approval_required` refusal; reword the §1 `scope_team_id` note to name the per-type
    reference §2.1 defines; scope §6's "not a denial outcome" to the declared gated step; separate the
    `409 approval_required` action attempt from the parked-run `approval_expired` exit; state
    cancel-versus-last-step precedence; make W6's summary process-level from step rows and
    content-level only from `output_json`; add a supersession pointer at D-047 §07a; correct D-048
    §08c's "§11 already implements" sentence; and update the ADR's Validation/References to cite
    `D-045`-`D-049` (the r9 APOLLO gap).
  - **09e (nit):** state that in the first release the single `owner`-scoped type is admin-only, because
    `workflows:manage` is the only create authority.
- **Evidence examined:** r9 THEMIS review (`APPROVE_WITH_NOTES`, SHA `a81cade5...`), r9 APOLLO
  verification (`VERIFIED_WITH_GAPS`, same SHA), the ADR at that SHA, `AI-DECISIONS.md` D-045-D-048,
  `application/ports/persistence.py` and `adapters/persistence/sqlalchemy/repositories.py` (the
  existing `owner_id`-filtered source reads that cannot distinguish another owner's row from an absent
  one), `domain/authorization/permissions.py` and `policies.py`, and `.github/workflows/` (only
  `backend-ci.yml`, path-filtered to `backend/**`).
- **Rationale:** every r9 MEDIUM is either a genuine internal inconsistency or an overclaim, and each
  fix is a wording or table change that strengthens the document without widening scope. The two
  design choices (M2, M4) both resolve toward the already-accepted contract: keep the stable denial
  code and make the read path explicit; keep the Z-2 block and stop claiming implementability it
  forecloses.
- **Conditions, limits, and follow-up:** this decision authorizes no merge and does not accept ADR-010.
  Acceptance remains owner-reserved on issue #12. §10's execution principal and the §12 scheduler
  sentence remain blocked on `ZEUS-2026-12-10-02` (Z-2); `09b` extends the block's *scope* to
  execution and does not resolve it. The squadron-scoped source lookup is a new read path and must be
  reviewed as one when implemented.
- **Authority classification:** within delegated authority — interpreting accepted ADRs (ADR-005 §2,
  ADR-006 §4/§8) and correcting the ADR's own text. Option (a) under M2 was rejected precisely because
  it would have exceeded that authority.
- **ID hygiene:** `D-049` follows `D-048`; all of `D-045`-`D-049` are introduced by PR #226.
- **ATHENA next action:** push r10 on PR #226, then obtain fresh APOLLO and THEMIS review of the new
  head before any merge decision.

## D-050 — ADR-010 r14: `approval_rejected` authority, cancel predicate, and cross-ADR obligation

- **Decision IDs:** `ZEUS-2026-12-10-10` (`10a`-`10d`)
- **Timestamp:** 2026-12-10 (UTC)
- **Question / task:** PR #226, ADR-010 (`Proposed`), head `4c2fbe8138410f180512e524462a1c4b59436209`.
  The r12 THEMIS review returned `REJECT` for one MEDIUM — the `approval_rejected` exit added by r12 was
  missing from the §3 terminal `error_code` enumeration and from the §3 suspension arithmetic, so §3
  contradicted §1 — plus four LOWs and two NITs. The r13 THEMIS review (fresh and independent) returned
  `APPROVE_WITH_NOTES` with no blocking condition, restating the same §3 `error_code` omission as
  **F1** (LOW) and adding two NITs. Question: what is the correct text, and does adding a closed-enum
  value plus a new terminal transition require an adjudication record?
- **Options considered:**
  - **10a (`approval_rejected` authority):** (a) leave the value as a review-driven gap fill with no
    record; (b) record it here with its authority basis, as `D-047` §07c did for `cancelled`.
  - **10b (cancel predicate for the `owner`-scoped class):** (a) let `workflows:manage` cancel any run
    in the squadron, including another operator's capture run; (b) apply the same `403
    forbidden_ownership` / `404` split the read paths use, so management authority decides *whether* a
    cancel is allowed but never *which rows* the caller can reach; (c) leave the entry point unspecified.
  - **10c (§2.1 cross-ADR sentence):** (a) keep "must not land before that reconciliation is recorded
    here", a condition the same paragraph already satisfies; (b) restate it as a checkable obligation.
  - **10d (enum cardinality and wording):** (a) leave "three values" and the two `event` wordings as
    they stand; (b) name the three enum values, qualify `aggregate` by its fixed scope, and use one
    wording for `event`.
- **Decision:**
  - **10a:** option (b). `approval_rejected` is recorded here with its authority basis. It is not a new
    architecture decision: §1's closed enum already had to express *why* a parked run failed, and
    ADR-008's approval states include `rejected`/`invalidated`. It completes the r10 THEMIS M-2
    requirement that a rejected approval have a named exit.
  - **10b:** option (b). The `owner`-scoped class keeps one predicate at every entry point. A
    `workflows:manage` holder acting on another owner's `owner`-scoped run receives `403
    forbidden_ownership` in-squadron and `404` across squadrons, matching §11's existing sentence that
    no role widens the scope predicate. Option (a) is rejected because it would let an administrator
    act on content it cannot read, contradicting ADR-006 §4 and the `AGENTS.md` scope invariant. Option
    (c) is rejected because an unspecified entry point is exactly what the r12 THEMIS LOW found.
  - **10c:** option (b). The obligation is "the change that implements ADR-007 §1's series
    `scope`/`team_id` fields must change this derivation to read them in that same change" (wording
    corrected in r15, THEMIS LOW-1). Option (a) gates nothing.
  - **10d:** option (b). The enum has three values (`task`, `aggregate`, `owner`), and `aggregate` is
    qualified by its fixed scope; `event` is "outside the first-release enum" in both places.
- **Evidence examined:** the r12 THEMIS report (`REJECT`, SHA `1c6650d...`, posted on PR #226), the r13
  THEMIS report (`APPROVE_WITH_NOTES`, SHA `4c2fbe8...`), the ADR at both heads, `AI-DECISIONS.md`
  `D-045`-`D-049`, ADR-006 §4/§8, ADR-008 (approval states and §7 binding), and the `AGENTS.md`
  authorization invariants.
- **Rationale:** every finding is a consistency or traceability defect in the ADR's own text, not a
  design flaw. Fixing them in one revision removes the last self-contradiction in the state-machine
  contract and closes the decision-record gap the r12 review identified.
- **Conditions, limits, and follow-up:** this decision authorizes no merge and does not accept ADR-010.
  Acceptance remains owner-reserved on issue #12. The cancel predicate is stated for the `owner`-scoped
  class only; no other class gains a new denial path. (`D-051` §11a later widens this to the per-class
  predicate §11 already defines; that adds no denial code and no authorization path.)
- **Authority classification:** within delegated authority — interpreting accepted ADRs (ADR-005 §2,
  ADR-006 §4/§8) and the Proposed ADR-008 §7 approval binding this ADR depends on, plus correcting the
  ADR's own text. It creates no new architecture. (Corrected in r15: ADR-008 is Proposed, not
  accepted — r15 APOLLO F2 / THEMIS LOW-6.)
- **ID hygiene:** `D-050` follows `D-049`; all of `D-045`-`D-050` are introduced by PR #226.
- **ATHENA next action:** push r14 on PR #226 and obtain fresh independent APOLLO and THEMIS review of
  the new head before any merge decision.

## D-051 — ADR-010 r15: cancel reachability for every class, owner-not-`ACTIVE` lifecycle, and creation-time task visibility

- **Decision IDs:** `ZEUS-2026-12-10-11` (`11a`-`11f`)
- **Timestamp:** 2026-12-10 (UTC)
- **Question / task:** PR #226, ADR-010 (`Proposed`), head `10e6e395d66c91b8a6856bedbeda42322498a818`
  (r14). The r14 APOLLO verification returned `VERIFIED_WITH_GAPS` (twelve findings, all LOW or NIT) and
  the r14 THEMIS review returned `APPROVE_WITH_NOTES` (eight LOWs, four NITs, no blocking condition).
  Both independently found the same two record defects (the stale `## Validation` range and `D-050`
  calling the Proposed ADR-008 "accepted"), and THEMIS raised three design questions the ADR left
  unstated: what happens to an `owner`-scoped run whose owner leaves `ACTIVE`; whether the terminal
  no-op or the scope predicate wins; and whether a task reference is checked under the caller's
  visibility at creation. Question: what is the correct text, and which of these is a wording
  correction rather than a new architecture decision?
- **Options considered:**
  - **11a (cancel predicate scope):** (a) state the reachability predicate for the `owner`-scoped class
    only, as `D-050` did; (b) apply the per-class predicate §11 already defines for a read of that
    class, so every class behaves the same way.
  - **11b (terminal no-op versus predicate):** (a) leave the no-op unconditional; (b) state that the
    predicate is evaluated first, so an unreachable terminal run returns `403`/`404` and the `200`
    never confirms existence.
  - **11c (owner no longer `ACTIVE`):** (a) add a metadata-only `squadron_admin` cancel; (b) document
    the fail-closed lifecycle and rely on the §8 sweeps as the terminal actors, recording an admin
    path as open question W9.
  - **11d (task reference at creation):** (a) leave the `422` unqualified; (b) resolve the reference
    under the caller's ADR-006 §8 visibility so invisible and nonexistent are the same `422`.
  - **11e (per-step bound):** (a) leave the deadline guarantee contingent on a well-behaved step;
    (b) state that each step runs under a timeout bounded by the remaining `deadline_at`.
  - **11f (record and wording corrections):** (a) leave them; (b) correct the `## Validation` range,
    the `D-050` authority parenthetical and `ID hygiene` bullet, the §2.1 obligation wording, the §3
    attempts-exhausted row, and the §12 list row.
- **Decision:**
  - **11a:** option (b). §11 already defines one predicate per class, and §7/§11 already state that a
    role decides *whether* and the predicate decides *which rows*. Stating it once for the owner-scoped
    class invited the reading that a `team` or task-bound run could be cancelled by an administrator
    that cannot read it. This supersedes `D-050`'s condition that the cancel predicate is stated for
    the `owner`-scoped class only. It adds no new denial code and no new authorization path.
  - **11b:** option (b). Both outcomes cannot be true for the same input. Predicate-first is the only
    ordering consistent with §11's "the `403` is returned only for a row the scoped read actually
    returned" and with the "never confirm existence" discipline.
  - **11c:** option (b). The run is unreachable by design once its owner leaves `ACTIVE`; a role must
    never widen the predicate (ADR-006 §4, `AGENTS.md`). It is not a stuck run — every non-terminal
    state still exits without a human actor — and the membership transition already raises the
    `reassignment_required` attention item. A metadata-only admin cancel would be a new authorization
    path, which is an owner decision, so it is recorded as W9 rather than assumed.
  - **11d:** option (b). The ADR's own rule is that a `422` must not become an existence oracle across
    a scope boundary; resolving the reference under the caller's visibility makes invisible and
    nonexistent indistinguishable without widening any read.
  - **11e:** option (b). The §8 heartbeat keeps `updated_at` fresh, so the lease cannot rescue a hung
    step; without a per-step bound the "every non-terminal state has an exit" guarantee would depend
    on the step behaving.
  - **11f:** option (b). These are factual self-inconsistencies inside the document and its record,
    not design choices.
- **Evidence examined:** the r14 APOLLO report (`VERIFIED_WITH_GAPS`, SHA `10e6e39...`, posted on PR
  #226), the r14 THEMIS report (`APPROVE_WITH_NOTES`, SHA `10e6e39...`), the ADR at r14, `AI-DECISIONS.md`
  `D-045`-`D-050`, ADR-005 §2, ADR-006 §4/§8, ADR-007 §1 (Accepted), ADR-008 (Proposed, PR #217), and
  the `AGENTS.md` membership and authorization invariants.
- **Rationale:** two independent assurance runs converged on the same record defects, and THEMIS
  identified three places where a reader must guess an ordering or a lifecycle the ADR's own
  principles already imply. Each fix states the implication; none changes the closed `error_code`
  enum, a transition, or a denial code.
- **Conditions, limits, and follow-up:** this decision authorizes no merge and does not accept ADR-010.
  Acceptance remains owner-reserved on issue #12. W9 (metadata-only admin cancel for an `owner`-scoped
  run whose owner is not `ACTIVE`) and the `docs/adr/README.md` / ADR-010 label mismatch for ADR-008
  (r13 O1 / r14 THEMIS NIT-2) remain open for the owner. The per-step timeout is a design obligation on
  the implementer, not a new mechanism.
- **Authority classification:** within delegated authority — interpreting accepted ADRs (ADR-005 §2,
  ADR-006 §4/§8, ADR-007 §1), the Proposed ADR-008 §7 binding, and the `AGENTS.md` membership
  invariants, and correcting the ADR's own text. It creates no new architecture and no new
  authorization path; W9 is explicitly left to the owner.
- **ID hygiene:** `D-051` follows `D-050`; all of `D-045`-`D-051` are introduced by PR #226.
- **ATHENA next action:** push r15 on PR #226 and obtain fresh independent APOLLO and THEMIS review of
  the new head before any merge decision.

## D-052 — ADR-010 r16: cancel evaluation order and denial code, idempotency key scope, and reference posture

- **Decision IDs:** `ZEUS-2026-12-10-12` (`12a`-`12e`)
- **Timestamp:** 2026-12-10 (UTC)
- **Question / task:** PR #226, ADR-010 (`Proposed`), head
  `d54f53495ebb1a4a4e0d6eff7d5827c2e15ffd1d` (r15). The r15 THEMIS review returned `REJECT` with three
  MEDIUMs it treats as required changes: §7 gave every unreachable class the personal-scope denial
  code; §7 stated the scope predicate before the role check, reversing ADR-004 §4; and §5's
  idempotency uniqueness omitted `workflow_type`, so a cross-type key reuse could return the wrong
  run. The r15 APOLLO verification returned `VERIFIED_WITH_GAPS`, its only acceptance-criterion
  failure being the PR body's `action_type` row, plus LOW notes on the two reference postures and the
  per-step exit. Question: which of these are wording corrections inside existing accepted rules, and
  which would need owner authority?
- **Options considered:**
  - **12a (denial code per class):** (a) keep the generic `forbidden_ownership`; (b) name the class's
    own stable code, `forbidden_ownership` for the `owner`-scoped row and `forbidden_scope` for a
    `team`-scope or task-bound row.
  - **12b (evaluation order):** (a) predicate before the role check, as r15 read; (b) ADR-004 §4's
    fixed order — `ACTIVE` membership, then `workflows:manage`, then the per-class predicate, then
    the terminal no-op.
  - **12c (idempotency scope):** (a) `(squadron_id, owner_id, idempotency_key)`; (b) add
    `workflow_type`, and match `workflow_version` too, with a different type stated as `409`.
  - **12d (reference posture):** (a) leave the `422`-versus-`403` divergence unexplained; (b) state
    that a task reference is a scope selector validated at `422` (not a denial code) and an
    `owner`-scoped `source_id` is the subject of the run and is denied with the scope code, and state
    that creation authority does not imply readership of a team-scope run.
  - **12e (per-step exit):** (a) leave `step_failed` or `deadline_exceeded` ambiguous; (b) name which
    exit applies and note the timeout is derived from the remaining `deadline_at`.
- **Decision:**
  - **12a:** option (b). ADR-004 §4 and ADR-006 §4 already assign `forbidden_scope` to a non-reaching
    scope and reserve `forbidden_ownership` for personal scope; a generic code in §7 contradicted
    §11's own class-specific bullet and §12's stable set. This adds no code and no path.
  - **12b:** option (b). The invariant is ordered and short-circuiting; putting the predicate first
    would let a caller without `workflows:manage` distinguish reachable from nonexistent rows before
    the permission gate. Predicate-before-*no-op* is preserved; predicate-before-*permission* is
    rejected.
  - **12c:** option (b). Two catalog types share an input shape, so key plus digest is not a
    sufficient identity for a replay; a different type under the same key is a different creation
    request and is `409`, exactly like a different digest.
  - **12d:** option (b). Both postures are correct for their own reference kind; the ADR's defect was
    leaving the difference unstated, which invited an implementer to unify them in either direction.
  - **12e:** option (b). A guarantee that names two exits without saying which one applies is not
    checkable.
- **Evidence examined:** the r15 THEMIS report (`REJECT`, SHA `d54f534...`, posted on PR #226), the r15
  APOLLO report (`VERIFIED_WITH_GAPS`, same SHA), the ADR at r15, `AI-DECISIONS.md` `D-045`-`D-051`,
  ADR-004 §4, ADR-005 §2, ADR-006 §4/§8, and the `AGENTS.md` ordered-authorization invariant.
- **Rationale:** each of the three MEDIUMs is a contradiction between the r15 text and a rule the ADR
  already cites; the fixes restate the cited rule and change no enum, transition, or denial code.
  The idempotency change narrows a uniqueness key inside one type's own rows, which is a correctness
  fix, not a new authorization.
- **Conditions, limits, and follow-up:** this decision authorizes no merge and does not accept ADR-010.
  Acceptance remains owner-reserved on issue #12. W9 (metadata-only admin cancel) and the
  `docs/adr/README.md` / ADR-010 label mismatch for ADR-008 remain open for the owner. The PR body
  correction (removing the `action_type` claim and the stale r14 head) is a narrative fix, recorded
  here so the body and the diff stay honest.
- **Record-accuracy corrections (`r17`, per r16 THEMIS LOW-9 and NIT-5):** the evidence line above
  attributes the two reference postures and the per-step exit to the r15 APOLLO report; they were r15
  **THEMIS** LOW-1 and LOW-3, and the r15 APOLLO gaps were the `action_type` row, the stale r14 head,
  the `README.md` sentence, the ADR-008 label, and a pre-existing `D-044` line. 12a's "adds no code
  and no path" means no new code *value* and no new path: it changes the code returned for a
  `team`-scope cancel from `forbidden_ownership` to `forbidden_scope`. 12c's uniqueness tuple is
  superseded by `D-053` (`13c`).
- **Authority classification:** within delegated authority — reconciling the ADR with accepted ADR-004
  §4, ADR-005 §2, and ADR-006 §4/§8, and correcting the ADR's own text. It creates no new
  architecture and no new authorization path.
- **ID hygiene:** `D-052` follows `D-051`; all of `D-045`-`D-052` are introduced by PR #226.
- **ATHENA next action:** push r16 on PR #226 and obtain fresh independent APOLLO and THEMIS review of
  the new head before any merge decision.

## D-053 — ADR-010 r17: personal-scope task references, the read/cancel mechanism, and idempotency atomicity

- **Decision IDs:** `ZEUS-2026-12-10-13` (`13a`-`13e`)
- **Timestamp:** 2026-12-10 (UTC)
- **Question / task:** PR #226, ADR-010 (`Proposed`), head
  `30cd5f100432e7d404e07658d816391be04f1ec2` (r16). The r16 THEMIS review returned `REJECT` with two
  MEDIUMs it treats as required changes: §7 assigns `forbidden_scope` to every task-bound row although
  a task-bound run over a `personal`-scope task is a personal-scope denial, and §7's `403` for
  `team`/task-bound rows is unreachable under §11's SQL-filter read, with §11 and §12 stating
  different mechanisms. The r16 APOLLO verification returned `VERIFIED_WITH_GAPS` on the same SHA
  (a stale PR-body diffstat, the missing `D-052` reference, and the `workflow_version` wording).
  Question: which fix applies to each MEDIUM, and which LOW findings are in-scope corrections rather
  than new work?
- **Options considered:**
  - **13a (personal-scope task reference):** (a) reject a `task_id` that names a `personal`-scope task
    at creation with the same uniform `422`; (b) admit it, assign the referenced task's own ADR-006 §4
    denial code, narrow §2.1's absolute claim, and require an ADR-008 delegation for execution.
  - **13b (read and cancel mechanism):** (a) state one mechanism per path — the list applies the class
    predicate in SQL, the single-row read and cancel apply the squadron predicate in SQL and then the
    same policy — and widen the "squadron-scoped lookup" sentence to cover them; (b) map absence to
    `404` for `team`/task-bound rows and reserve `403` for the `owner` class.
  - **13c (idempotency):** (a) keep `workflow_type` in the unique tuple and compare
    `workflow_version` in the replay match; (b) make the unique index
    `(squadron_id, owner_id, idempotency_key)` and compare `workflow_type` and `input_digest` in the
    replay match only.
  - **13d (per-step exit):** (a) state the bound is exactly `deadline_at`, so the exit is always
    `deadline_exceeded`; (b) add a catalog `timeout_seconds` clamped to the remaining budget, so
    `step_failed` has a defined trigger.
  - **13e (remaining findings):** address every r16 APOLLO gap and THEMIS LOW/NIT in this revision, or
    defer some.
- **Decision:**
  - **13a:** option (a). The ADR already states that no first-release type reads personal-scope *task*
    data and that the §10 execution principal has no owner relationship; admitting the case would make
    both claims false, create a run that can never execute even after Z-2, and leave §7's class code
    wrong for that input. Rejecting it at creation keeps one uniform `422` (no existence oracle), keeps
    §7's `forbidden_scope` correct for every task-bound row, and defers personal-scope task-bound runs
    to a revision that carries an explicit ADR-008 delegation (W7).
  - **13b:** option (a). `AGENTS.md` requires an in-squadron scope denial to return `403` and reserves
    `404` for cross-squadron reads, so option (b) would contradict a repository invariant. §12 already
    describes the lookup-then-policy mechanism and §11 already applies it to the `owner` class, so the
    defect was two statements of one mechanism; the ADR now states it once per path and the
    squadron-scoped lookup is named for the source check and the single-row read/cancel paths. No new
    authorization path and no new denial code.
  - **13c:** option (b). With `workflow_type` inside the unique index a same-key/different-type request
    violates nothing, so two concurrent requests can both insert and "never a second run" is not
    enforced by the schema; moving the comparison into the replay match makes it atomic. Version is
    server-chosen, so comparing it turned an identical client retry after a catalog bump into a false
    `409`; the retry now returns the stored run, and a caller wanting the new version sends a new key.
  - **13d:** option (b). Option (a) would make `step_failed` unreachable, and `D-052` `12e` requires a
    named, checkable exit. A catalog `timeout_seconds` clamped to the remaining budget gives the
    `step_failed` branch a defined trigger while keeping the deadline bound absolute.
  - **13e:** every r16 APOLLO gap and THEMIS LOW/NIT is corrected here, plus W10 for the stranded
    `output_json` disposition. Deferring text-only corrections has cost two extra review cycles
    already; leaving them would invite the same finding again.
- **Evidence examined:** the r16 THEMIS report (`REJECT`, SHA `30cd5f1...`, PR #226 comment
  `7596812403`), the r16 APOLLO report (`VERIFIED_WITH_GAPS`, same SHA, comment `7596695101`), the ADR
  at r16, `D-045`-`D-052`, ADR-004 §4/§6, ADR-005 §2, ADR-006 §4/§8, and `AGENTS.md`'s authorization,
  scope, and read-path invariants.
- **Rationale:** both MEDIUMs are contradictions between the ADR's own text and a rule it already
  cites, so both are corrections inside accepted architecture rather than new design. Where THEMIS
  recommended the smaller option (13a) the recommendation is adopted; where it recommended `404` for
  in-squadron denials (13b option (b)) the `AGENTS.md` invariant governs instead, and that is recorded
  as a documented disagreement with a non-blocking recommendation, not a suppression of the finding.
- **Conditions, limits, and follow-up:** this decision authorizes no merge and does not accept ADR-010.
  Acceptance remains owner-reserved on issue #12. W9 (metadata-only admin cancel) and W10 (stranded
  `output_json` read disposition) stay open for the owner, as does the `docs/adr/README.md` /
  ADR-008 label mismatch recorded in `D-052`.
- **Authority classification:** within delegated authority — interpreting ADR-004 §4/§6, ADR-005 §2,
  ADR-006 §4/§8, and `AGENTS.md`, and reconciling ADR-010's own text. It changes no enum, transition,
  route, or authorization path and adds no code value.
- **ID hygiene:** `D-053` follows `D-052`; all of `D-045`-`D-053` are introduced by PR #226.
- **ATHENA next action:** push r17 on PR #226 and obtain fresh independent APOLLO and THEMIS review of
  the new head before any merge decision.
