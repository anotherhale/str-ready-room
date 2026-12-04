"""Task-related enumerations."""
from __future__ import annotations

from enum import Enum


class TaskStatus(str, Enum):
    OPEN = "open"
    COMPLETED = "completed"


class TaskScope(str, Enum):
    """A task's visibility scope (ADR-006 §1).

    ``duty_position`` is an *assignee kind*, never a fifth task scope.
    """

    PERSONAL = "personal"
    SHARED = "shared"
    TEAM = "team"
    SQUADRON = "squadron"


class AssigneeKind(str, Enum):
    """The kind of target a task assignee names (ADR-006 §2)."""

    USER = "user"
    TEAM = "team"
    DUTY_POSITION = "duty_position"


class Priority(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


class Urgency(str, Enum):
    """Derived urgency.  Never persisted as an editable task field."""

    OVERDUE = "overdue"
    DUE = "due"
    WATCH = "watch"
    UP_NEXT = "up_next"
    NORMAL = "normal"
    COMPLETED = "completed"


class Frequency(str, Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    QUARTERLY = "quarterly"
    YEARLY = "yearly"


class EndType(str, Enum):
    NEVER = "never"
    COUNT = "count"
    ON_DATE = "on_date"
