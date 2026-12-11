import { useEffect, useMemo, useState } from "react";

import { describeDue, formatLongDate, formatShortDate } from "../../lib/dates";
import { api, ApiError } from "../../services/apiClient";
import type {
  SquadronDutyPosition,
  SquadronMember,
  SquadronMemberTasks,
  SquadronOverview,
  Task,
} from "../../types";

type StatusFilter = "open" | "completed" | "all";

export interface SquadronViewProps {
  currentUserId: string;
  onOpenTask: (taskId: string) => void;
}

function memberLabel(member: SquadronMember): string {
  return member.team_names.length ? member.team_names.join(", ") : "No team";
}

function assigneeLabel(
  task: Task,
  memberNames: Map<string, string>,
  teamNames: Map<string, string>,
  positions: Map<string, SquadronDutyPosition>,
): string {
  if (!task.assignee) return "Unassigned";
  if (task.assignee.kind === "user") {
    return memberNames.get(task.assignee.id) ?? task.assignee.id;
  }
  if (task.assignee.kind === "team") {
    return teamNames.get(task.assignee.id) ?? task.assignee.id;
  }
  const position = positions.get(task.assignee.id);
  if (!position) return task.assignee.id;
  if (position.vacant) return `${position.name} (vacant)`;
  return position.holder_display_name
    ? `${position.name} — ${position.holder_display_name}`
    : position.name;
}

interface TaskCardProps {
  task: Task;
  ownerName: string;
  teamName: string | null;
  assignee: string;
  currentUserId: string;
  expanded: boolean;
  onToggle: (taskId: string) => void;
  onOpenTask: (taskId: string) => void;
}

function SquadronTaskCard({
  task,
  ownerName,
  teamName,
  assignee,
  currentUserId,
  expanded,
  onToggle,
  onOpenTask,
}: TaskCardProps) {
  return (
    <article className={`squadron-task urgency-${task.urgency} ${expanded ? "expanded" : ""}`}>
      <div className="squadron-task-main">
        <div className="squadron-task-head">
          <h4>{task.title}</h4>
          <div className="squadron-task-badges">
            <span className={`pill priority-${task.priority}`}>{task.priority}</span>
            <span className="pill">{task.status}</span>
            {task.urgency === "overdue" && <span className="badge critical">Overdue</span>}
            {task.urgency === "due" && <span className="badge warning">Due</span>}
          </div>
        </div>
        <div className="task-meta">
          <span>{task.category}</span>
          <span>
            {task.due_date
              ? `${formatShortDate(task.due_date)} · ${describeDue(task.days_until_due)}`
              : "No due date"}
          </span>
          <span>Scope: {task.scope}</span>
          <span>Owner: {ownerName}</span>
          <span>Assignee: {assignee}</span>
          {teamName && <span>Team: {teamName}</span>}
        </div>
        {task.description && !expanded && <p className="task-desc">{task.description}</p>}
        {expanded && (
          <div className="squadron-task-detail">
            <p>{task.description || "No description recorded."}</p>
            <dl>
              <div>
                <dt>Work type</dt>
                <dd>{task.work_type || "Not classified"}</dd>
              </div>
              <div>
                <dt>Planning estimate</dt>
                <dd>
                  {task.effort_hours === null
                    ? "Not recorded"
                    : `${task.effort_hours}h (estimate, not measured time)`}
                </dd>
              </div>
              <div>
                <dt>Created</dt>
                <dd>{task.created_at.slice(0, 10)}</dd>
              </div>
              <div>
                <dt>Updated</dt>
                <dd>{task.updated_at.slice(0, 10)}</dd>
              </div>
            </dl>
          </div>
        )}
      </div>
      <div className="squadron-task-actions">
        <button
          type="button"
          className="btn btn-sm"
          aria-expanded={expanded}
          onClick={() => onToggle(task.id)}
        >
          {expanded ? "Hide details" : "Details"}
        </button>
        {task.owner_id === currentUserId && (
          <button
            type="button"
            className="btn btn-sm primary"
            onClick={() => onOpenTask(task.id)}
          >
            Open task
          </button>
        )}
      </div>
    </article>
  );
}

function MemberButton({
  member,
  selected,
  onSelect,
}: {
  member: SquadronMember;
  selected: boolean;
  onSelect: (userId: string) => void;
}) {
  return (
    <button
      type="button"
      className={`squadron-member ${selected ? "active" : ""}`}
      aria-pressed={selected}
      onClick={() => onSelect(member.user_id)}
    >
      <span className="squadron-member-main">
        <span className="squadron-member-name">{member.display_name}</span>
        <span className="squadron-member-meta">
          {member.role} · {memberLabel(member)}
          {member.duty_position_names.length
            ? ` · ${member.duty_position_names.join(", ")}`
            : ""}
        </span>
      </span>
      <span className="squadron-member-counts">
        <span>{member.open_task_count} open</span>
        <span className={member.overdue_task_count ? "critical" : ""}>
          {member.overdue_task_count} overdue
        </span>
      </span>
    </button>
  );
}

export function SquadronView({ currentUserId, onOpenTask }: SquadronViewProps) {
  const [overview, setOverview] = useState<SquadronOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const [search, setSearch] = useState("");
  const [teamFilter, setTeamFilter] = useState("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [memberTasks, setMemberTasks] = useState<SquadronMemberTasks | null>(null);
  const [memberLoading, setMemberLoading] = useState(false);
  const [memberError, setMemberError] = useState<string | null>(null);
  const [memberReloadToken, setMemberReloadToken] = useState(0);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("open");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [expandedTaskId, setExpandedTaskId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    api
      .getSquadronOverview()
      .then((data) => {
        if (cancelled) return;
        setOverview(data);
        setSelectedId((previous) => {
          if (previous && data.members.some((member) => member.user_id === previous)) {
            return previous;
          }
          return data.members[0]?.user_id ?? null;
        });
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : "Unable to load the squadron view.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [reloadToken]);

  useEffect(() => {
    if (!selectedId) {
      setMemberTasks(null);
      return;
    }
    let cancelled = false;
    setMemberLoading(true);
    setMemberError(null);
    api
      .getSquadronMemberTasks(selectedId, { status: statusFilter, overdue: overdueOnly })
      .then((data) => {
        if (!cancelled) setMemberTasks(data);
      })
      .catch((err) => {
        if (!cancelled) {
          setMemberError(err instanceof ApiError ? err.message : "Unable to load member tasks.");
        }
      })
      .finally(() => {
        if (!cancelled) setMemberLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [selectedId, statusFilter, overdueOnly, memberReloadToken]);

  const memberNames = useMemo(
    () =>
      new Map(
        (overview?.members ?? []).map((member) => [member.user_id, member.display_name]),
      ),
    [overview],
  );
  const teamNames = useMemo(
    () => new Map((overview?.teams ?? []).map((team) => [team.id, team.name])),
    [overview],
  );
  const positions = useMemo(
    () =>
      new Map(
        (overview?.duty_positions ?? []).map((position) => [position.id, position]),
      ),
    [overview],
  );

  const filteredMembers = useMemo(() => {
    if (!overview) return [];
    const needle = search.trim().toLowerCase();
    return overview.members.filter((member) => {
      const matchesTeam = teamFilter === "all" || member.team_ids.includes(teamFilter);
      if (!matchesTeam) return false;
      if (!needle) return true;
      const haystack = [
        member.display_name,
        member.user_id,
        member.role,
        ...member.team_names,
        ...member.duty_position_names,
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(needle);
    });
  }, [overview, search, teamFilter]);

  const grouped = useMemo(() => {
    if (!overview) return { groups: [], noTeam: [] as SquadronMember[] };
    const knownTeamIds = new Set(overview.teams.map((team) => team.id));
    const groups = overview.teams
      .map((team) => ({
        team,
        members: filteredMembers.filter((member) =>
          teamFilter === "all"
            ? member.team_ids[0] === team.id
            : member.team_ids.includes(team.id),
        ),
      }))
      .filter((group) => group.members.length > 0);
    const noTeam = filteredMembers.filter(
      (member) =>
        member.team_ids.length === 0 ||
        !member.team_ids.some((teamId) => knownTeamIds.has(teamId)),
    );
    return { groups, noTeam };
  }, [overview, filteredMembers, teamFilter]);

  const selectedMember =
    overview?.members.find((member) => member.user_id === selectedId) ??
    memberTasks?.member ??
    null;

  function toggleTask(taskId: string) {
    setExpandedTaskId((current) => (current === taskId ? null : taskId));
  }

  function taskCard(task: Task) {
    return (
      <SquadronTaskCard
        key={task.id}
        task={task}
        ownerName={memberNames.get(task.owner_id) ?? task.owner_id}
        teamName={task.team_id ? teamNames.get(task.team_id) ?? task.team_id : null}
        assignee={assigneeLabel(task, memberNames, teamNames, positions)}
        currentUserId={currentUserId}
        expanded={expandedTaskId === task.id}
        onToggle={toggleTask}
        onOpenTask={onOpenTask}
      />
    );
  }

  if (loading && !overview) {
    return <div className="status">Loading squadron view…</div>;
  }

  if (!overview) {
    return (
      <div className="status">
        <p>{error ?? "Unable to load the squadron view."}</p>
        <button className="btn primary" onClick={() => setReloadToken((value) => value + 1)}>
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="squadron-view">
      <header className="squadron-header">
        <div>
          <h1>Squadron</h1>
          <p className="squadron-subtitle">
            {overview.squadron_name} · {formatLongDate(overview.today)} · {overview.timezone}
          </p>
        </div>
        <button
          className="btn"
          disabled={loading}
          onClick={() => setReloadToken((value) => value + 1)}
        >
          {loading ? "Refreshing…" : "Refresh"}
        </button>
      </header>

      <p className="readiness">{overview.summary}</p>
      <p className="squadron-visibility-note">
        Counts reflect the tasks you are authorized to see. Team-scoped work stays within its team;
        personal and shared work stays with its owner and named shares.
      </p>

      <div className="counts squadron-counts" role="group" aria-label="Squadron counts">
        <div className="count-tile">
          <div className="n">{overview.active_member_count}</div>
          <div className="l">Active members</div>
        </div>
        <div className="count-tile">
          <div className="n">{overview.team_count}</div>
          <div className="l">Teams</div>
        </div>
        <div className="count-tile">
          <div className="n">{overview.open_task_count}</div>
          <div className="l">Open tasks</div>
        </div>
        <div className="count-tile critical">
          <div className="n">{overview.overdue_task_count}</div>
          <div className="l">Overdue</div>
        </div>
        <div className="count-tile warning">
          <div className="n">{overview.unassigned_task_count}</div>
          <div className="l">Unassigned / vacant</div>
        </div>
      </div>

      {error && (
        <div className="error-banner">
          <span>{error}</span>
          <button className="btn btn-sm" onClick={() => setReloadToken((value) => value + 1)}>
            Retry
          </button>
        </div>
      )}

      <div className="squadron-grid">
        <section className="panel squadron-roster-panel" aria-label="Squadron roster">
          <div className="panel-head">
            <h2 className="panel-title">
              Roster <span className="count">{filteredMembers.length}</span>
            </h2>
          </div>
          <div className="squadron-filters">
            <input
              type="text"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search name, role, team, or duty position"
              aria-label="Search roster"
            />
            <select
              value={teamFilter}
              onChange={(event) => setTeamFilter(event.target.value)}
              aria-label="Filter by team"
            >
              <option value="all">All teams</option>
              {overview.teams.map((team) => (
                <option key={team.id} value={team.id}>
                  {team.name}
                </option>
              ))}
            </select>
          </div>
          <div className="squadron-roster">
            {grouped.groups.map(({ team, members }) => (
              <div className="squadron-team-group" key={team.id}>
                <div className="squadron-team-head">
                  <h3>{team.name}</h3>
                  <span>
                    {members.length} member(s) · {team.open_task_count} open ·{" "}
                    {team.overdue_task_count} overdue
                  </span>
                </div>
                {members.map((member) => (
                  <MemberButton
                    key={member.user_id}
                    member={member}
                    selected={member.user_id === selectedId}
                    onSelect={setSelectedId}
                  />
                ))}
              </div>
            ))}
            {grouped.noTeam.length > 0 && (
              <div className="squadron-team-group">
                <div className="squadron-team-head">
                  <h3>No team</h3>
                  <span>{grouped.noTeam.length} member(s)</span>
                </div>
                {grouped.noTeam.map((member) => (
                  <MemberButton
                    key={member.user_id}
                    member={member}
                    selected={member.user_id === selectedId}
                    onSelect={setSelectedId}
                  />
                ))}
              </div>
            )}
            {filteredMembers.length === 0 && (
              <p className="panel-empty">No members match this search.</p>
            )}
          </div>
        </section>

        <section className="panel squadron-detail-panel" aria-label="Member task view">
          {selectedMember ? (
            <>
              <div className="squadron-member-head">
                <div>
                  <h2>{selectedMember.display_name}</h2>
                  <p className="squadron-member-subtitle">
                    {selectedMember.role} · {selectedMember.membership_status} ·{" "}
                    {memberLabel(selectedMember)}
                    {selectedMember.duty_position_names.length
                      ? ` · ${selectedMember.duty_position_names.join(", ")}`
                      : ""}
                  </p>
                </div>
                <div className="squadron-member-counts">
                  <span>
                    <strong>{selectedMember.open_task_count}</strong> open
                  </span>
                  <span className={selectedMember.overdue_task_count ? "critical" : ""}>
                    <strong>{selectedMember.overdue_task_count}</strong> overdue
                  </span>
                  <span>
                    <strong>{selectedMember.owned_open_task_count}</strong> owned
                  </span>
                  <span>
                    <strong>{selectedMember.assigned_open_task_count}</strong> assigned
                  </span>
                </div>
              </div>

              <div className="squadron-filters">
                <div
                  className="squadron-status-filter"
                  role="group"
                  aria-label="Task status filter"
                >
                  {(["open", "completed", "all"] as const).map((value) => (
                    <button
                      key={value}
                      type="button"
                      className={`btn btn-sm ${statusFilter === value ? "primary" : ""}`}
                      aria-pressed={statusFilter === value}
                      onClick={() => setStatusFilter(value)}
                    >
                      {value === "all" ? "All" : value === "open" ? "Open" : "Completed"}
                    </button>
                  ))}
                </div>
                <button
                  type="button"
                  className={`btn btn-sm ${overdueOnly ? "primary" : ""}`}
                  aria-pressed={overdueOnly}
                  onClick={() => setOverdueOnly((value) => !value)}
                >
                  Overdue only
                </button>
              </div>

              {memberLoading && <p className="panel-empty">Loading tasks…</p>}
              {memberError && (
                <div className="error-banner">
                  <span>{memberError}</span>
                  <button
                    className="btn btn-sm"
                    onClick={() => setMemberReloadToken((value) => value + 1)}
                  >
                    Retry
                  </button>
                </div>
              )}
              {!memberLoading && !memberError && memberTasks && (
                <div className="squadron-task-list">
                  {memberTasks.tasks.length > 0 ? (
                    memberTasks.tasks.map(taskCard)
                  ) : (
                    <p className="panel-empty">No tasks match this filter.</p>
                  )}
                </div>
              )}
            </>
          ) : (
            <p className="panel-empty">Select a squadron member to see their tasks.</p>
          )}
        </section>
      </div>

      <section className="panel">
        <div className="panel-head">
          <h2 className="panel-title">
            Teams <span className="count">{overview.teams.length}</span>
          </h2>
        </div>
        <div className="squadron-team-grid">
          {overview.teams.map((team) => (
            <div className="squadron-team-card" key={team.id}>
              <h3>{team.name}</h3>
              <div className="squadron-team-stats">
                <span>{team.member_count} member(s)</span>
                <span>{team.open_task_count} open</span>
                <span className={team.overdue_task_count ? "critical" : ""}>
                  {team.overdue_task_count} overdue
                </span>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="panel">
        <div className="panel-head">
          <h2 className="panel-title">
            Duty positions <span className="count">{overview.duty_positions.length}</span>
          </h2>
        </div>
        <div className="squadron-position-grid">
          {overview.duty_positions.map((position) => (
            <div
              className={`squadron-position ${position.vacant ? "vacant" : ""}`}
              key={position.id}
            >
              <div>
                <h3>{position.name}</h3>
                <p>{position.team_name ?? "No team"}</p>
              </div>
              <div className="squadron-position-holder">
                <span className={`badge ${position.vacant ? "critical" : "ok"}`}>
                  {position.vacant ? "Vacant" : "Filled"}
                </span>
                <span>{position.holder_display_name ?? "No current holder"}</span>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="panel" aria-label="Unassigned squadron tasks">
        <div className="panel-head">
          <h2 className="panel-title">
            Unassigned squadron tasks{" "}
            <span className="count">{overview.unassigned_tasks.length}</span>
          </h2>
        </div>
        {overview.unassigned_tasks.length > 0 ? (
          <div className="squadron-task-list">{overview.unassigned_tasks.map(taskCard)}</div>
        ) : (
          <p className="panel-empty">No unassigned squadron tasks.</p>
        )}
      </section>
    </div>
  );
}
