// Typed mirrors of the backend transport contract.  These are *contract*
// types only — all urgency and recurrence values are derived by the backend
// and consumed here verbatim.  No business rules live in this file.

export type Urgency = "overdue" | "due" | "watch" | "up_next" | "normal" | "completed";

export type TaskStatus = "open" | "completed";

export type Priority = "low" | "normal" | "high" | "critical";

export type Frequency = "daily" | "weekly" | "monthly" | "quarterly" | "yearly";

export type EndType = "never" | "count" | "on_date";

export interface RecurrenceSummary {
  rule_id: string;
  name: string;
  frequency: Frequency;
  interval: number;
  day_of_week: number | null;
  end_type: EndType;
  active: boolean;
  occurrences_generated: number;
  next_occurrence: string | null;
}

export interface Task {
  id: string;
  owner_id: string;
  title: string;
  description: string | null;
  category: string;
  status: TaskStatus;
  priority: Priority;
  due_date: string | null;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  series_id: string | null;
  occurrence_number: number;
  scope: "personal" | "shared" | "team" | "squadron";
  squadron_id: string | null;
  team_id: string | null;
  work_type: string | null;
  effort_hours: number | null;
  assignee: { kind: "user" | "team" | "duty_position"; id: string } | null;
  collaborator_ids: string[];
  watcher_ids: string[];
  recurrence: RecurrenceSummary | null;
  urgency: Urgency;
  days_until_due: number | null;
}

export interface TaskListResponse {
  items: Task[];
  total: number;
}

// -- Squadron View ---------------------------------------------------------
export interface SquadronMember {
  user_id: string;
  display_name: string;
  role: string;
  membership_status: string;
  team_ids: string[];
  team_names: string[];
  duty_position_ids: string[];
  duty_position_names: string[];
  open_task_count: number;
  overdue_task_count: number;
  owned_open_task_count: number;
  assigned_open_task_count: number;
}

export interface SquadronTeam {
  id: string;
  name: string;
  member_count: number;
  open_task_count: number;
  overdue_task_count: number;
}

export interface SquadronDutyPosition {
  id: string;
  name: string;
  team_id: string | null;
  team_name: string | null;
  holder_id: string | null;
  holder_display_name: string | null;
  vacant: boolean;
}

export interface SquadronOverview {
  squadron_id: string;
  squadron_name: string;
  today: string;
  timezone: string;
  warning_window_days: number;
  active_member_count: number;
  team_count: number;
  open_task_count: number;
  overdue_task_count: number;
  unassigned_task_count: number;
  summary: string;
  members: SquadronMember[];
  teams: SquadronTeam[];
  duty_positions: SquadronDutyPosition[];
  unassigned_tasks: Task[];
}

export interface SquadronMemberTasks {
  member: SquadronMember;
  tasks: Task[];
  total: number;
}

export interface Counts {
  overdue: number;
  due: number;
  watch: number;
  horizon: number;
  completed_this_week: number;
}

export interface Dashboard {
  today: string;
  timezone: string;
  greeting_name: string;
  warning_window_days: number;
  watch_label: string;
  readiness_summary: string;
  counts: Counts;
  today_tasks: Task[];
  watch_tasks: Task[];
  horizon_tasks: Task[];
}

export interface Briefing {
  date: string;
  timezone: string;
  today: Task[];
  upcoming: Task[];
  overdue: Task[];
  recurring_obligations: Task[];
  look_ahead: string;
}

export interface Category {
  id: string;
  name: string;
  active: boolean;
  is_default: boolean;
}

export interface Settings {
  warning_window_days: number;
  timezone: string;
  categories: Category[];
}

export interface TimezonesResponse {
  timezones: string[];
  default_timezone: string;
}

export interface RecurrenceOverviewItem {
  rule_id: string;
  name: string;
  frequency: Frequency;
  interval: number;
  day_of_week: number | null;
  end_type: EndType;
  active: boolean;
  occurrences_generated: number;
  next_occurrence: string | null;
}

export interface UpcomingOccurrence {
  name: string;
  date: string;
}

export interface RecurrenceOverview {
  rules: RecurrenceOverviewItem[];
  upcoming: UpcomingOccurrence[];
}

export interface RecurrenceInput {
  name: string;
  frequency: Frequency;
  interval?: number;
  day_of_week?: number | null;
  anchor_date?: string | null;
  end_type?: EndType;
  end_count?: number | null;
  end_date?: string | null;
  active?: boolean;
}

export interface TaskCreateInput {
  title: string;
  category: string;
  priority?: Priority;
  description?: string | null;
  due_date?: string | null;
  recurrence?: RecurrenceInput | null;
}

export interface TaskUpdateInput {
  title?: string;
  category?: string;
  priority?: Priority;
  description?: string | null;
  description_set?: boolean;
  due_date?: string | null;
  due_date_set?: boolean;
  recurrence?: RecurrenceInput | null;
  recurrence_set?: boolean;
}

export interface Principal {
  id: string;
  display_name: string;
  timezone: string;
  roles: string[];
}

export interface ResetSummary {
  tasks_deleted: number;
  rules_deleted: number;
  categories_restored: number;
  mailbox_cleared: number;
  calendar_cleared: number;
}

export interface DemoArrival {
  email_delivered: boolean;
  email_detail: string;
  calendar_delivered: boolean;
  calendar_detail: string;
}

export interface Health {
  status: string;
  environment: string;
  database_adapter: string;
  auth_provider: string;
}

// -- calendar -------------------------------------------------------------
export interface CalendarEvent {
  id: string;
  uid: string;
  calendar_id: string;
  summary: string;
  start: string;
  end: string | null;
  all_day: boolean;
  location: string | null;
  description: string | null;
  task_id: string | null;
  captured: boolean;
}

export interface CalendarAgenda {
  date: string;
  timezone: string;
  window_days: number;
  available: boolean;
  events: CalendarEvent[];
  detail: string | null;
}

export interface CalendarStatus {
  available: boolean;
  provider: string | null;
  calendar_id: string | null;
  cached_events: number;
  last_synced_at: string | null;
  detail: string | null;
}

export interface CalendarSyncResult {
  fetched: number;
  created: number;
  updated: number;
  pruned: number;
  synced_at: string;
}

export interface CalendarEventInput {
  summary: string;
  start: string;
  end?: string | null;
  all_day?: boolean;
  location?: string | null;
  description?: string | null;
  calendar_id?: string | null;
}

export interface CalendarCaptureInput {
  category?: string;
  priority?: Priority;
  due_date?: string | null;
  title?: string;
  description?: string | null;
}

// -- email ----------------------------------------------------------------
export interface EmailSummary {
  message_id: string;
  sender: string;
  subject: string;
  received_at: string | null;
  snippet: string;
  captured: boolean;
  task_id: string | null;
}

export interface EmailMessage {
  message_id: string;
  sender: string;
  subject: string;
  received_at: string | null;
  body: string;
  captured: boolean;
  task_id: string | null;
}

export interface MailboxStatus {
  available: boolean;
  provider: string | null;
  mailbox: string | null;
  message_count: number;
  captured_count: number;
  detail: string | null;
}

export interface EmailCaptureInput {
  category?: string;
  priority?: Priority;
  due_date?: string | null;
  title?: string;
}

// -- ASK GOOSE -------------------------------------------------------------
export interface JevCitation {
  citation_id: string;
  kind: string;
  id: string;
  title: string;
  detail: string;
  task_id: string | null;
  owner_id: string | null;
}

export interface JevDecisionProvenance {
  decision_type: string;
  context_hash: string;
  context_schema_version: string;
  classification_ceiling: string;
  provider: string;
  provider_version: string;
  contract_version: string;
  confidence: number;
  threshold: number;
  policy_version: string;
  timeout_seconds: number;
  outcome: string;
  abstention_reason: string | null;
  latency_ms: number;
  correlation_id: string | null;
  excluded_fields: string[];
  over_cap_fields: string[];
  withheld_fields: { name: string; reason: string }[];
  resource_refs: string[];
}

export interface JevIntentRouting {
  intent: string;
  source: "decision" | "abstained" | "fallback";
  confidence: number | null;
  abstention_reason: string | null;
  provenance: JevDecisionProvenance | null;
}

export interface JevAnswer {
  available: boolean;
  answer: string;
  citations: JevCitation[];
  provider: string;
  provider_kind: "live" | "deterministic_fake" | "none";
  grounded: boolean;
  warnings: string[];
  context_summary: {
    today: string;
    timezone: string;
    squadron_id: string | null;
    squadron_name: string | null;
    item_counts: Record<string, number>;
    omitted: Record<string, number>;
    generated_at: string;
    basis: string;
  };
  detail: string | null;
  routing?: JevIntentRouting | null;
}

export interface JevStatus {
  available: boolean;
  provider: string | null;
  provider_kind: "live" | "deterministic_fake" | "none";
  detail: string | null;
}

export interface JevHistoryTurn {
  role: "user" | "assistant";
  content: string;
}
