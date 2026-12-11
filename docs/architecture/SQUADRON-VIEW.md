# Squadron View

Status: implemented read-only view.
Related: ADR-006 (task scope and sharing), ADR-004 (permissions), ADR-009
(ASK GOOSE context).

## Purpose

The Squadron View gives an authorized operator one read-only place to see the
squadron roster, team and duty-position relationships, and the work each member
is responsible for. It is a **read model**: it does not create, assign, edit,
complete, or delete tasks.

## Layers

```text
GET /api/squadron
GET /api/squadron/members/{user_id}/tasks
        |
        v
api/routers/squadron.py        thin transport mapping only
        |
        v
application/services/squadron_view.py
  - authorize the read
  - resolve the roster projection
  - build TaskVisibilityCriteria
  - count and group visible tasks
        |
        v
application/services/_task_visibility.py
  - one place that turns a roster + principal into TaskVisibilityCriteria
        |
        v
application/ports/persistence.py
  - TaskRepository.list_visible_in_squadron(criteria, ...)
        |
        v
adapters/persistence/sqlalchemy/repositories.py
  - filters owner, shares, team, squadron, and duty-position visibility in SQL
```

The service returns `SquadronOverviewDTO` and `SquadronMemberTasksDTO`
(`application/dto/squadron.py`). The router maps those to response schemas in
`schemas/responses/__init__.py`. The frontend consumes the transport types in
`frontend/src/types/index.ts` and renders
`frontend/src/features/squadron/SquadronView.tsx`.

## Visibility

`TaskVisibilityCriteria` carries the squadron id, the actor id, the actor's
team ids, and the actor's duty-position ids. It is built once from the roster
projection by `visibility_for`, then applied in SQL. The repository includes a
task when any of these is true:

- the actor owns it;
- it is squadron-scoped in the actor's squadron;
- the actor is a named collaborator or watcher (a share applies to any scope);
- it is assigned to the actor as a user;
- it is team-scoped to one of the actor's teams, or assigned to one of those
  teams;
- it is assigned to one of the actor's duty positions.

A team-scoped task is never widened to the whole squadron. Personal tasks owned
by someone else are not fetched. Cross-squadron rows are excluded by the
`squadron_id` predicate. The same criteria drive the ASK GOOSE context
assembler, so the view and the conversational context cannot disagree about
what the operator may read.

Every task-creation path tags `squadron_id`: plain creation resolves it from the
actor's roster, a recurrence successor inherits it from the completed
occurrence, and calendar/email capture resolves it from the actor's roster.
Legacy rows created before the squadron backfill (#32) have a null
`squadron_id`; the read path keeps an actor's **own** null-tenant rows visible
so they do not disappear, while other users' null-tenant rows stay hidden.
That compatibility clause is temporary and is removed when the backfill lands.

## Counts

The overview counts are computed from the same visible-task set:

- open and overdue tasks;
- unassigned tasks (no assignee) plus tasks assigned to a vacant duty position;
- per-member open, overdue, owned-open, and user-assigned-open counts;
  duty-position-assigned tasks count toward the holder's open total;
- per-team open and overdue counts.

A count is therefore a count of authorized rows, not a count of every row in
the database. The frontend repeats that qualification next to the tiles.

## Member task list

`GET /api/squadron/members/{user_id}/tasks` returns tasks where the member is
the accountable owner, a user assignee, or the holder of the duty position the
task is assigned to, still filtered by the caller's visibility. Query
parameters:

- `status`: `open`, `completed`, or `all` (default `open`);
- `overdue=true`: force the open set and keep only overdue tasks.

The member must be in the caller's roster projection. An unknown member returns
`404`; a caller with no ACTIVE membership returns `403
forbidden_membership`.

## Frontend

The Squadron tab provides:

- squadron, member, team, open, overdue, and unassigned counts;
- a searchable roster grouped by team, with role, team, and duty-position
  labels;
- a member detail pane with open/completed/all and overdue-only filters;
- task cards showing the server-derived urgency, scope, owner, assignee, due
  date, and planning estimate;
- team and duty-position summaries, including vacant positions;
- the unassigned squadron-task list.

The frontend does not recompute urgency, scope, visibility, or counts. It maps
server values to labels and styles. A task's "Open task" control is shown only
when the viewer is the accountable owner; the view itself is read-only.

## ASK GOOSE

`JevContextAssembler` now uses the same `visibility_for` helper and the same
`list_visible_in_squadron` repository method. The bundle remains bounded
(30 open tasks, 10 closed tasks, 10 series, 40 roster records per kind, and a
60,000-character budget) and reports `omitted` counts. The provider still
receives only the assembled context; it has no database access and no tools.

Task citations carry the task's accountable owner id. The UI renders a
citation link only when the viewer owns the cited task, because
`GET /api/tasks/{id}` remains owner-scoped. A foreign-owned citation is shown
as evidence but is not clickable; this is fail-closed and avoids a 404. Making
task-by-id visibility-aware is a follow-up under the same ADR-006 policy.

## Limitations

- Display names in the roster are derived from the current membership
  projection; there is no separate user-profile store.
- The member task list is not paginated yet. The overview is bounded by the
  squadron size and the visible task count.
- The ASK GOOSE bundle is capped. The deterministic provider may describe the
  capped set without repeating the `omitted` count; the API exposes it in
  `context_summary.omitted`.
- ASK GOOSE series context is still owner-scoped: recurrence rules are read by
  owner, so a shared/team recurring task can appear without its rule/series
  metadata. This under-discloses, never over-discloses; it is a follow-up.
- No write actions are exposed from this view.
