import type {
  Briefing,
  CalendarAgenda,
  CalendarEvent,
  CalendarStatus,
  Category,
  Dashboard,
  EmailMessage,
  EmailSummary,
  MailboxStatus,
  Settings,
  SquadronMember,
  SquadronMemberTasks,
  SquadronOverview,
  Task,
} from "../types";

export function makeTask(overrides: Partial<Task> = {}): Task {
  return {
    id: "t1",
    owner_id: "maverick",
    title: "Prepare Monday morning detachment brief",
    description: null,
    category: "Detachment Operations",
    status: "open",
    priority: "normal",
    due_date: "2026-03-10",
    created_at: "2026-03-01T12:00:00",
    updated_at: "2026-03-01T12:00:00",
    completed_at: null,
    series_id: null,
    occurrence_number: 1,
    scope: "personal",
    squadron_id: null,
    team_id: null,
    work_type: null,
    effort_hours: null,
    assignee: null,
    collaborator_ids: [],
    watcher_ids: [],
    recurrence: null,
    urgency: "due",
    days_until_due: 0,
    ...overrides,
  };
}

export function makeDashboard(overrides: Partial<Dashboard> = {}): Dashboard {
  return {
    today: "2026-03-10",
    timezone: "America/New_York",
    greeting_name: "Maverick",
    warning_window_days: 3,
    watch_label: "3-Day Watch",
    readiness_summary: "2 responsibilities require attention today.",
    counts: { overdue: 1, due: 1, watch: 1, horizon: 2, completed_this_week: 3 },
    today_tasks: [],
    watch_tasks: [],
    horizon_tasks: [],
    ...overrides,
  };
}

export function makeBriefing(overrides: Partial<Briefing> = {}): Briefing {
  return {
    date: "2026-03-10",
    timezone: "America/New_York",
    today: [],
    upcoming: [],
    overdue: [],
    recurring_obligations: [],
    look_ahead: "Quiet week ahead.",
    ...overrides,
  };
}

export function makeCategory(name: string, overrides: Partial<Category> = {}): Category {
  return { id: name.toLowerCase().replace(/\s+/g, "-"), name, active: true, is_default: false, ...overrides };
}

export function makeSettings(overrides: Partial<Settings> = {}): Settings {
  return {
    warning_window_days: 3,
    timezone: "America/New_York",
    categories: [
      makeCategory("Flight Administration", { is_default: true }),
      makeCategory("Maintenance", { is_default: true }),
      makeCategory("General", { is_default: true }),
    ],
    ...overrides,
  };
}

export function makeCalendarEvent(overrides: Partial<CalendarEvent> = {}): CalendarEvent {
  return {
    id: "ev1",
    uid: "uid-1",
    calendar_id: "/detachment/",
    summary: "Detachment flight quarters",
    start: "2026-03-10T07:30:00-04:00",
    end: "2026-03-10T08:15:00-04:00",
    all_day: false,
    location: "Ready room",
    description: null,
    task_id: null,
    captured: false,
    ...overrides,
  };
}

export function makeCalendarAgenda(overrides: Partial<CalendarAgenda> = {}): CalendarAgenda {
  return {
    date: "2026-03-10",
    timezone: "America/New_York",
    window_days: 7,
    available: true,
    events: [],
    detail: null,
    ...overrides,
  };
}

export function makeCalendarStatus(overrides: Partial<CalendarStatus> = {}): CalendarStatus {
  return {
    available: true,
    provider: "caldav",
    calendar_id: "detachment",
    cached_events: 0,
    last_synced_at: "2026-03-10T13:00:00",
    detail: null,
    ...overrides,
  };
}

export function makeEmailSummary(overrides: Partial<EmailSummary> = {}): EmailSummary {
  return {
    message_id: "<m1@x>",
    sender: "ops@detachment.demo",
    subject: "Tow bar inspection",
    received_at: "2026-03-10T13:00:00",
    snippet: "Confirm the window with the machine shop.",
    captured: false,
    task_id: null,
    ...overrides,
  };
}

export function makeEmailMessage(overrides: Partial<EmailMessage> = {}): EmailMessage {
  return {
    message_id: "<m1@x>",
    sender: "ops@detachment.demo",
    subject: "Tow bar inspection",
    received_at: "2026-03-10T13:00:00",
    body: "Full body: please confirm the inspection window with the machine shop.",
    captured: false,
    task_id: null,
    ...overrides,
  };
}

export function makeMailboxStatus(overrides: Partial<MailboxStatus> = {}): MailboxStatus {
  return {
    available: true,
    provider: "imap",
    mailbox: "INBOX",
    message_count: 0,
    captured_count: 0,
    detail: null,
    ...overrides,
  };
}

export function makeSquadronMember(overrides: Partial<SquadronMember> = {}): SquadronMember {
  return {
    user_id: "goose",
    display_name: "Goose Bradshaw",
    role: "officer",
    membership_status: "active",
    team_ids: ["team-ops"],
    team_names: ["Operations"],
    duty_position_ids: ["pos-duty-officer"],
    duty_position_names: ["Duty Officer"],
    open_task_count: 3,
    overdue_task_count: 1,
    owned_open_task_count: 1,
    assigned_open_task_count: 2,
    ...overrides,
  };
}

export function makeSquadronOverview(overrides: Partial<SquadronOverview> = {}): SquadronOverview {
  const goose = makeSquadronMember();
  const iceman = makeSquadronMember({
    user_id: "iceman",
    display_name: "Iceman Kazansky",
    role: "team_lead",
    team_ids: ["team-mx"],
    team_names: ["Maintenance"],
    duty_position_ids: ["pos-maint-control"],
    duty_position_names: ["Maintenance Control"],
    open_task_count: 2,
    overdue_task_count: 0,
  });
  return {
    squadron_id: "sqn-vfa101",
    squadron_name: "VFA-101 Detachment, Ready Room",
    today: "2026-03-10",
    timezone: "America/New_York",
    warning_window_days: 3,
    active_member_count: 2,
    team_count: 2,
    open_task_count: 5,
    overdue_task_count: 1,
    unassigned_task_count: 1,
    summary: "5 open task(s), 1 overdue, 1 unassigned across 2 active member(s) in 2 team(s).",
    members: [goose, iceman],
    teams: [
      { id: "team-ops", name: "Operations", member_count: 1, open_task_count: 3, overdue_task_count: 1 },
      { id: "team-mx", name: "Maintenance", member_count: 1, open_task_count: 2, overdue_task_count: 0 },
    ],
    duty_positions: [
      {
        id: "pos-duty-officer",
        name: "Duty Officer",
        team_id: "team-ops",
        team_name: "Operations",
        holder_id: "goose",
        holder_display_name: "Goose Bradshaw",
        vacant: false,
      },
      {
        id: "pos-safety-officer",
        name: "Safety Officer",
        team_id: "team-ops",
        team_name: "Operations",
        holder_id: null,
        holder_display_name: null,
        vacant: true,
      },
    ],
    unassigned_tasks: [
      makeTask({
        id: "unassigned-1",
        title: "Consolidate monthly readiness report",
        assignee: null,
        scope: "squadron",
        team_id: "team-ops",
        urgency: "up_next",
        days_until_due: 5,
      }),
    ],
    ...overrides,
  };
}

export function makeSquadronMemberTasks(
  overrides: Partial<SquadronMemberTasks> = {},
): SquadronMemberTasks {
  return {
    member: makeSquadronMember(),
    tasks: [
      makeTask({
        id: "ops-overdue",
        title: "Prepare Monday morning detachment brief",
        owner_id: "maverick",
        assignee: { kind: "user", id: "goose" },
        scope: "squadron",
        team_id: "team-ops",
        urgency: "overdue",
        days_until_due: -2,
        work_type: "mission_support",
        effort_hours: 2.5,
        description: "Weekly brief: flying schedule, maintenance status, and admin items.",
      }),
      makeTask({
        id: "ops-open",
        title: "Verify night-flying currency",
        owner_id: "maverick",
        assignee: { kind: "user", id: "goose" },
        scope: "squadron",
        team_id: "team-ops",
        urgency: "up_next",
        days_until_due: 2,
      }),
    ],
    total: 2,
    ...overrides,
  };
}
