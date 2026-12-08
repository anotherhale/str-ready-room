"""Deterministic synthetic squadron scenario for the ASK GOOSE demo.

Fictional names and data only.  The scenario is intentionally richer than the
original single-operator seed so the four demo questions have real records to
reason over: multiple teams, duty positions (including a vacancy), uneven
assignments, administrative work competing with mission work, recurring
responsibilities, unassigned work, and recent completion history.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

from ...domain.squadron.entities import Membership, Squadron
from ...domain.squadron.enums import MembershipStatus, SquadronRole
from ...domain.squadron.teams import DutyPosition, DutyPositionAssignment, Team, TeamMembership
from ...domain.tasks.entities import RecurrenceRule, Task
from ...domain.tasks.enums import EndType, Frequency, Priority, TaskScope
from ...domain.tasks.value_objects import Assignee
from ..ports.clock import IdGenerator
from ..ports.persistence import DatabasePort

SQUADRON_ID = "sqn-vfa101"
SQUADRON_NAME = "VFA-101 Detachment, Ready Room"

TEAM_OPS = "team-ops"
TEAM_MX = "team-mx"
TEAM_TRAINING = "team-training"
TEAM_ADMIN = "team-admin"
TEAM_LOG = "team-log"

POS_DUTY_OFFICER = "pos-duty-officer"
POS_MAINT_CONTROL = "pos-maint-control"
POS_ADMIN_NCO = "pos-admin-nco"
POS_LOG_CHIEF = "pos-log-chief"
POS_TRAINING_OFFICER = "pos-training-officer"
POS_SAFETY_OFFICER = "pos-safety-officer"

_TEAMS = (
    (TEAM_OPS, "Operations"),
    (TEAM_MX, "Maintenance"),
    (TEAM_TRAINING, "Training"),
    (TEAM_ADMIN, "Administration"),
    (TEAM_LOG, "Logistics"),
)

#: user_id -> (role, team_id, duty_position_id or None)
_MEMBERS: tuple[tuple[str, SquadronRole, str, str | None], ...] = (
    ("maverick", SquadronRole.SQUADRON_ADMIN, TEAM_OPS, None),
    ("goose", SquadronRole.OFFICER, TEAM_OPS, POS_DUTY_OFFICER),
    ("rooster", SquadronRole.MEMBER, TEAM_OPS, None),
    ("viper", SquadronRole.MEMBER, TEAM_OPS, None),
    ("iceman", SquadronRole.TEAM_LEAD, TEAM_MX, POS_MAINT_CONTROL),
    ("slider", SquadronRole.MEMBER, TEAM_MX, None),
    ("merlin", SquadronRole.MEMBER, TEAM_TRAINING, POS_TRAINING_OFFICER),
    ("cougar", SquadronRole.MEMBER, TEAM_TRAINING, None),
    ("hollywood", SquadronRole.TEAM_LEAD, TEAM_ADMIN, POS_ADMIN_NCO),
    ("bob", SquadronRole.MEMBER, TEAM_ADMIN, None),
    ("charlie", SquadronRole.MEMBER, TEAM_ADMIN, None),
    ("phoenix", SquadronRole.MEMBER, TEAM_LOG, POS_LOG_CHIEF),
    ("sundown", SquadronRole.MEMBER, TEAM_LOG, None),
    ("wolfman", SquadronRole.READ_ONLY, TEAM_OPS, None),
)


def seed_roster(uow: DatabasePort, principal, now: datetime) -> None:  # noqa: ANN001
    """Create the squadron, teams, members, and duty positions idempotently."""
    if uow.squadron.exists_any():
        return
    uow.squadron.save_squadron(Squadron.create(id=SQUADRON_ID, name=SQUADRON_NAME, now=now))
    for team_id, name in _TEAMS:
        uow.squadron.save_team(Team.create(id=team_id, squadron_id=SQUADRON_ID, name=name, now=now))
    positions = (
        (POS_DUTY_OFFICER, "Duty Officer", TEAM_OPS),
        (POS_MAINT_CONTROL, "Maintenance Control", TEAM_MX),
        (POS_TRAINING_OFFICER, "Training Officer", TEAM_TRAINING),
        (POS_ADMIN_NCO, "Admin NCO", TEAM_ADMIN),
        (POS_LOG_CHIEF, "Logistics Chief", TEAM_LOG),
        (POS_SAFETY_OFFICER, "Safety Officer", TEAM_OPS),
    )
    for duty_position_id, name, team_id in positions:
        uow.squadron.save_duty_position(
            DutyPosition.create(
                id=duty_position_id,
                squadron_id=SQUADRON_ID,
                name=name,
                team_id=team_id,
                now=now,
            )
        )
    for index, (user_id, role, team_id, position_id) in enumerate(_MEMBERS):
        membership = Membership(
            id=f"mem-{user_id}",
            squadron_id=SQUADRON_ID,
            user_id=user_id,
            role=role,
            status=MembershipStatus.ACTIVE,
            created_at=now,
            updated_at=now,
            invited_by="maverick",
            invited_at=now,
            activated_at=now,
        )
        uow.squadron.save_membership(membership)
        uow.squadron.save_team_membership(
            TeamMembership.join(id=f"tm-{index}", team_id=team_id, user_id=user_id, now=now),
            squadron_id=SQUADRON_ID,
        )
        if position_id is not None:
            uow.squadron.save_assignment(
                DutyPositionAssignment(
                    id=f"dpa-{user_id}",
                    duty_position_id=position_id,
                    user_id=user_id,
                    started_at=now - timedelta(days=90),
                ),
                squadron_id=SQUADRON_ID,
            )


def seed_squadron_tasks(
    *,
    uow: DatabasePort,
    principal,  # noqa: ANN001
    now: datetime,
    today: date,
    ids: IdGenerator,
    monday_rule: RecurrenceRule,
    monday_first: date,
    friday_rule: RecurrenceRule,
    friday_first: date,
    currency_rule: RecurrenceRule,
) -> None:
    """Create recurring rules and 40+ synthetic tasks with real provenance."""
    extra_rules = _extra_rules(principal, now, today, ids, uow)
    rules = {
        "monday": monday_rule,
        "friday": friday_rule,
        "currency": currency_rule,
        **extra_rules,
    }
    first_dates = {"monday": monday_first, "friday": friday_first}

    def add(
        *,
        title: str,
        category: str,
        work_type: str,
        due_date: date,
        priority: Priority,
        effort_hours: float,
        assignee: str | None = None,
        assignee_position: str | None = None,
        team_id: str | None = None,
        description: str,
        rule: RecurrenceRule | None = None,
        occurrence_number: int = 1,
        scope: TaskScope = TaskScope.SQUADRON,
    ) -> Task:
        assignee_obj = None
        if assignee is not None:
            assignee_obj = Assignee.user(assignee)
        elif assignee_position is not None:
            assignee_obj = Assignee.duty_position(assignee_position)
        task = Task.create(
            id=ids.new_id(),
            owner_id=principal.id,
            title=title,
            category=category,
            now=now,
            priority=priority,
            description=description,
            due_date=due_date,
            series_id=ids.new_id() if rule is not None else None,
            recurrence_rule_id=rule.id if rule is not None else None,
            occurrence_number=occurrence_number,
            scope=scope,
            squadron_id=SQUADRON_ID,
            assignee=assignee_obj,
            team_id=team_id,
            work_type=work_type,
            effort_hours=effort_hours,
        )
        uow.tasks.save(task)
        return task

    # -- recurring occurrences ----------------------------------------
    add(
        title="Prepare Monday morning detachment brief",
        category="Detachment Operations", work_type="mission_support",
        due_date=first_dates["monday"], priority=Priority.HIGH, effort_hours=2.5,
        assignee="goose", team_id=TEAM_OPS,
        description="Weekly brief: flying schedule, maintenance status, and admin items.",
        rule=rules["monday"],
    )
    add(
        title="Publish Friday status roll-up",
        category="Detachment Operations", work_type="administrative",
        due_date=first_dates["friday"], priority=Priority.NORMAL, effort_hours=2.0,
        assignee="hollywood", team_id=TEAM_ADMIN,
        description="Consolidate the week's status for the ready room board.",
        rule=rules["friday"],
    )
    add(
        title="Prepare quarterly currency paperwork",
        category="Flight Administration", work_type="administrative",
        due_date=currency_rule.anchor_date, priority=Priority.NORMAL, effort_hours=4.0,
        assignee="hollywood", team_id=TEAM_ADMIN,
        description="Gather currency evidence for the quarter and route for review.",
        rule=currency_rule,
    )
    add(
        title="Reconcile weekly maintenance discrepancies",
        category="Maintenance", work_type="mission",
        due_date=today + timedelta(days=1), priority=Priority.HIGH, effort_hours=3.0,
        assignee="iceman", team_id=TEAM_MX,
        description="Review open discrepancies and assign corrective actions.",
        rule=rules["maintenance"],
    )
    add(
        title="Update training tracker for the week",
        category="Training", work_type="administrative",
        due_date=today + timedelta(days=2), priority=Priority.NORMAL, effort_hours=2.0,
        assignee="merlin", team_id=TEAM_TRAINING,
        description="Record completed training and flag expiring qualifications.",
        rule=rules["training"],
    )
    add(
        title="Reconcile logistics requisitions",
        category="Logistics", work_type="administrative",
        due_date=today + timedelta(days=3), priority=Priority.NORMAL, effort_hours=2.0,
        assignee="phoenix", team_id=TEAM_LOG,
        description="Match requisitions to supply run manifests and resolve gaps.",
        rule=rules["logistics"],
    )
    add(
        title="Review safety bulletin acknowledgements",
        category="Safety", work_type="administrative",
        due_date=today + timedelta(days=4), priority=Priority.NORMAL, effort_hours=1.0,
        team_id=TEAM_OPS,
        description="Chase outstanding acknowledgements across the squadron.",
        rule=rules["safety"],
    )
    add(
        title="Update duty roster for the next period",
        category="Personnel", work_type="administrative",
        due_date=today + timedelta(days=5), priority=Priority.NORMAL, effort_hours=3.0,
        team_id=TEAM_ADMIN,
        description="Build and publish the next duty roster.",
        rule=rules["duty"],
    )

    # -- open one-off work --------------------------------------------
    add(
        title="Review maintenance documentation requiring sign-off",
        category="Maintenance", work_type="mission",
        due_date=today, priority=Priority.HIGH, effort_hours=2.0,
        assignee="iceman", team_id=TEAM_MX,
        description="Two discrepancy write-ups awaiting detachment officer signature.",
    )
    add(
        title="Submit updated detachment training records",
        category="Personnel", work_type="administrative",
        due_date=today - timedelta(days=2), priority=Priority.CRITICAL, effort_hours=3.0,
        assignee="hollywood", team_id=TEAM_ADMIN,
        description="Training jacket updates overdue to the squadron admin office.",
    )
    add(
        title="Contact machine shop regarding tow bar inspection",
        category="Maintenance", work_type="mission_support",
        due_date=today + timedelta(days=2), priority=Priority.HIGH, effort_hours=1.5,
        assignee="slider", team_id=TEAM_MX,
        description="Confirm inspection window before the next evolution.",
    )
    add(
        title="Review upcoming personnel qualification paperwork",
        category="Personnel", work_type="administrative",
        due_date=today + timedelta(days=3), priority=Priority.NORMAL, effort_hours=2.5,
        assignee="bob", team_id=TEAM_ADMIN,
        description="Two qualification packages need detachment officer review.",
    )
    add(
        title="Review next week's administrative requirements",
        category="Flight Administration", work_type="administrative",
        due_date=today + timedelta(days=10), priority=Priority.NORMAL, effort_hours=2.0,
        assignee="charlie", team_id=TEAM_ADMIN,
        description="Scan the upcoming week for admin deadlines and dependencies.",
    )
    add(
        title="Inventory detachment logistics consumables",
        category="Logistics", work_type="mission_support",
        due_date=today + timedelta(days=21), priority=Priority.LOW, effort_hours=4.0,
        assignee="sundown", team_id=TEAM_LOG,
        description="Count consumables and flag anything below the reorder threshold.",
    )
    add(
        title="Reconcile squadron fuel card receipts",
        category="Flight Administration", work_type="administrative",
        due_date=today + timedelta(days=1), priority=Priority.HIGH, effort_hours=2.0,
        assignee="bob", team_id=TEAM_ADMIN,
        description="Match receipts to sorties and flag missing documentation.",
    )
    add(
        title="Update aircrew flight-hour spreadsheet",
        category="Flight Administration", work_type="administrative",
        due_date=today + timedelta(days=4), priority=Priority.NORMAL, effort_hours=1.5,
        assignee="charlie", team_id=TEAM_ADMIN,
        description="Reconcile flight hours before the monthly report.",
    )
    add(
        title="Verify night-flying currency for three pilots",
        category="Detachment Operations", work_type="mission",
        due_date=today + timedelta(days=2), priority=Priority.HIGH, effort_hours=3.0,
        assignee="goose", team_id=TEAM_OPS,
        description="Check currencies and schedule any required sorties.",
    )
    add(
        title="Coordinate next week's flying schedule",
        category="Detachment Operations", work_type="mission",
        due_date=today + timedelta(days=5), priority=Priority.HIGH, effort_hours=4.0,
        assignee="rooster", team_id=TEAM_OPS,
        description="Build the flying schedule around maintenance and currency requirements.",
    )
    add(
        title="Review hazardous cargo paperwork",
        category="Logistics", work_type="administrative",
        due_date=today - timedelta(days=1), priority=Priority.CRITICAL, effort_hours=1.5,
        assignee_position=POS_LOG_CHIEF, team_id=TEAM_LOG,
        description="Overdue cargo declaration needs review before the next supply run.",
    )
    add(
        title="Schedule simulator sessions for new joiners",
        category="Training", work_type="mission_support",
        due_date=today + timedelta(days=7), priority=Priority.NORMAL, effort_hours=2.0,
        assignee="cougar", team_id=TEAM_TRAINING,
        description="Book simulator slots and notify the new aircrew.",
    )
    add(
        title="Consolidate monthly readiness report",
        category="Detachment Operations", work_type="administrative",
        due_date=today + timedelta(days=9), priority=Priority.HIGH, effort_hours=5.0,
        team_id=TEAM_OPS,
        description="Unassigned: pull readiness inputs from each team into one report.",
    )
    add(
        title="Coordinate supply run with logistics",
        category="Logistics", work_type="mission_support",
        due_date=today + timedelta(days=8), priority=Priority.NORMAL, effort_hours=2.0,
        assignee="phoenix", team_id=TEAM_LOG,
        description="Confirm the manifest and pickup window for the next supply run.",
    )
    add(
        title="Audit tool control inventory",
        category="Maintenance", work_type="mission",
        due_date=today + timedelta(days=12), priority=Priority.NORMAL, effort_hours=3.0,
        assignee="slider", team_id=TEAM_MX,
        description="Spot-check tool control records against the physical inventory.",
    )
    add(
        title="Prepare squadron awards package",
        category="Personnel", work_type="administrative",
        due_date=today + timedelta(days=15), priority=Priority.NORMAL, effort_hours=6.0,
        assignee="hollywood", team_id=TEAM_ADMIN,
        description="Compile citations and route the awards package for review.",
    )
    add(
        title="Confirm deployment medical screenings",
        category="Personnel", work_type="administrative",
        due_date=today - timedelta(days=3), priority=Priority.HIGH, effort_hours=2.0,
        assignee="bob", team_id=TEAM_ADMIN,
        description="Overdue medical screening confirmations for deploying members.",
    )
    add(
        title="Plan range access for next month",
        category="Detachment Operations", work_type="mission",
        due_date=today + timedelta(days=14), priority=Priority.NORMAL, effort_hours=3.0,
        assignee="rooster", team_id=TEAM_OPS,
        description="Coordinate range dates and range control requirements.",
    )
    add(
        title="Update squadron sharepoint permissions",
        category="Flight Administration", work_type="administrative",
        due_date=today + timedelta(days=6), priority=Priority.LOW, effort_hours=1.0,
        assignee="charlie", team_id=TEAM_ADMIN,
        description="Remove departing members and add new joiners.",
    )
    add(
        title="Reconcile training completion against syllabus",
        category="Training", work_type="administrative",
        due_date=today + timedelta(days=4), priority=Priority.NORMAL, effort_hours=2.5,
        assignee="merlin", team_id=TEAM_TRAINING,
        description="Compare completion records to the current syllabus.",
    )
    add(
        title="Brief new joiners on squadron procedures",
        category="Training", work_type="mission_support",
        due_date=today + timedelta(days=6), priority=Priority.NORMAL, effort_hours=2.0,
        assignee="cougar", team_id=TEAM_TRAINING,
        description="Deliver the local procedures brief and record attendance.",
    )
    add(
        title="Review fuel spill response checklist",
        category="Safety", work_type="mission_support",
        due_date=today + timedelta(days=11), priority=Priority.NORMAL, effort_hours=1.5,
        assignee_position=POS_SAFETY_OFFICER, team_id=TEAM_OPS,
        description="Vacant Safety Officer position; checklist review is unowned.",
    )
    add(
        title="Coordinate aircrew physicals",
        category="Personnel", work_type="administrative",
        due_date=today + timedelta(days=13), priority=Priority.NORMAL, effort_hours=2.0,
        assignee="bob", team_id=TEAM_ADMIN,
        description="Schedule annual physicals and track completion.",
    )
    add(
        title="Review maintenance training records",
        category="Training", work_type="administrative",
        due_date=today + timedelta(days=8), priority=Priority.NORMAL, effort_hours=2.0,
        assignee="merlin", team_id=TEAM_TRAINING,
        description="Verify maintenance qualifications are current.",
    )
    add(
        title="Consolidate weekly ops and maintenance status",
        category="Detachment Operations", work_type="administrative",
        due_date=today + timedelta(days=2), priority=Priority.HIGH, effort_hours=2.5,
        assignee="goose", team_id=TEAM_OPS,
        description="Duplicate roll-up opportunity: merge with Friday status report.",
    )
    add(
        title="Chase overdue supply requisitions",
        category="Logistics", work_type="administrative",
        due_date=today - timedelta(days=2), priority=Priority.HIGH, effort_hours=1.5,
        assignee="sundown", team_id=TEAM_LOG,
        description="Several requisitions are past the supply cutoff.",
    )
    add(
        title="Update squadron contact roster",
        category="Personnel", work_type="administrative",
        due_date=today + timedelta(days=16), priority=Priority.LOW, effort_hours=1.0,
        assignee="charlie", team_id=TEAM_ADMIN,
        description="Refresh phone numbers and duty contacts.",
    )
    add(
        title="Inspect ground support equipment",
        category="Maintenance", work_type="mission",
        due_date=today + timedelta(days=9), priority=Priority.HIGH, effort_hours=3.5,
        assignee="iceman", team_id=TEAM_MX,
        description="Inspect GSE before the next flying period.",
    )
    add(
        title="Plan next quarter's training calendar",
        category="Training", work_type="mission_support",
        due_date=today + timedelta(days=20), priority=Priority.NORMAL, effort_hours=3.0,
        assignee="merlin", team_id=TEAM_TRAINING,
        description="Draft the quarterly training plan for review.",
    )

    # -- recent completed history -------------------------------------
    completed = (
        (
            "Update detachment leave plan for the coming month",
            "Personnel",
            "administrative",
            "hollywood",
            2.0,
            1,
            TEAM_ADMIN,
        ),
        ("File monthly flying-hour report", "Flight Administration", "administrative", "bob", 1.5, 4, TEAM_ADMIN),
        ("Complete tow bar inspection", "Maintenance", "mission", "slider", 2.0, 6, TEAM_MX),
        ("Reconcile supply requisitions", "Logistics", "mission_support", "phoenix", 1.5, 9, TEAM_LOG),
        ("Publish weekly ops schedule", "Detachment Operations", "mission", "goose", 1.0, 2, TEAM_OPS),
        ("Review safety stand-down notes", "Safety", "administrative", "iceman", 1.0, 12, TEAM_MX),
        ("Complete quarterly training audit", "Training", "administrative", "merlin", 2.0, 8, TEAM_TRAINING),
        ("Update maintenance qualification tracker", "Maintenance", "administrative", "iceman", 1.5, 15, TEAM_MX),
        ("Reconcile travel card statement", "Flight Administration", "administrative", "charlie", 1.0, 11, TEAM_ADMIN),
    )
    for title, category, work_type, assignee, effort, days_ago, team_id in completed:
        task = Task.create(
            id=ids.new_id(),
            owner_id=principal.id,
            title=title,
            category=category,
            now=now,
            priority=Priority.NORMAL,
            description="Completed synthetic record retained for trend context.",
            due_date=today - timedelta(days=days_ago),
            scope=TaskScope.SQUADRON,
            squadron_id=SQUADRON_ID,
            assignee=Assignee.user(assignee),
            team_id=team_id,
            work_type=work_type,
            effort_hours=effort,
        )
        task.complete(now - timedelta(days=days_ago))
        uow.tasks.save(task)


def _extra_rules(
    principal,  # noqa: ANN001
    now: datetime,
    today: date,
    ids: IdGenerator,
    uow: DatabasePort,
) -> dict[str, RecurrenceRule]:
    specs = (
        ("maintenance", "Weekly maintenance discrepancy review", Frequency.WEEKLY, 1, 0, today + timedelta(days=1)),
        ("training", "Weekly training tracker update", Frequency.WEEKLY, 1, 2, today + timedelta(days=2)),
        ("logistics", "Weekly logistics requisition reconciliation", Frequency.WEEKLY, 1, 3, today + timedelta(days=3)),
        ("safety", "Weekly safety bulletin review", Frequency.WEEKLY, 1, 4, today + timedelta(days=4)),
        ("duty", "Biweekly duty roster update", Frequency.WEEKLY, 2, 5, today + timedelta(days=5)),
    )
    rules: dict[str, RecurrenceRule] = {}
    for key, name, frequency, interval, weekday, next_date in specs:
        rule = RecurrenceRule(
            id=ids.new_id(),
            owner_id=principal.id,
            name=name,
            frequency=frequency,
            interval=interval,
            day_of_week=weekday,
            anchor_date=next_date,
            end_type=EndType.NEVER,
            active=True,
            created_at=now,
            occurrences_generated=1,
            next_occurrence=next_date,
        )
        uow.recurrence_rules.save(rule)
        rules[key] = rule
    return rules
