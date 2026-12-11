"""Deterministic, offline Jev provider used by demos and tests.

This is a real second adapter, not a mock.  It parses the bounded context
envelope the conversation service supplies and answers only from those records.
It is deliberately labelled ``deterministic_fake`` by the application: it is not
a live language model and never pretends to be one.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

from ...application.ports.ai import ChatMessage, ChatRequest, ChatResponse

_MARKER = "CONTEXT_JSON:"
_END = "\nEND_CONTEXT"
_QUESTION_RE = re.compile(r"QUESTION:\s*(.*?)(?:\n\n|\Z)", re.DOTALL)
_URGENCY_ORDER = {"overdue": 0, "due": 1, "watch": 2, "up_next": 3, "normal": 4, "completed": 5}
_ADMIN_WORK_TYPES = {"administrative", "mission_support"}


def _urgency_rank(task: dict[str, Any]) -> int:
    urgency = task.get("urgency")
    return _URGENCY_ORDER.get(urgency, 9) if isinstance(urgency, str) else 9


class FakeJevProvider:
    @property
    def name(self) -> str:
        return "fake"

    @property
    def available(self) -> bool:
        return True

    @property
    def status_detail(self) -> str | None:
        return None

    def complete(self, request: ChatRequest) -> ChatResponse:
        if request.max_output_tokens < 1 or request.timeout_seconds <= 0:
            raise ValueError("output token and timeout limits must be positive")
        text = request.messages[-1].content if request.messages else ""
        question = self._question(text)
        envelope = self._envelope(text)
        if envelope is None or not envelope.get("items"):
            return self._reply("I cannot answer from the authorised context I was given.")
        return self._reply(self._answer(question, envelope))

    @staticmethod
    def _reply(content: str) -> ChatResponse:
        return ChatResponse(
            message=ChatMessage(role="assistant", content=content),
            finish_reason="stop",
            usage={"prompt_tokens": 0, "completion_tokens": 0},
        )

    @staticmethod
    def _question(text: str) -> str:
        match = _QUESTION_RE.search(text)
        return " ".join(match.group(1).split()) if match else ""

    @staticmethod
    def _envelope(text: str) -> dict[str, Any] | None:
        start = text.find(_MARKER)
        if start < 0:
            return None
        start += len(_MARKER)
        end = text.find(_END, start)
        raw = text[start:end] if end >= 0 else text[start:]
        try:
            parsed = json.loads(raw)
        except ValueError:
            return None
        return parsed if isinstance(parsed, dict) else None

    # -- answer shapes -------------------------------------------------
    def _answer(self, question: str, envelope: dict[str, Any]) -> str:
        q = question.casefold()
        admin_words = ("administrative", "mission-critical", "mission critical", "spending", "admin work")
        if any(word in q for word in admin_words):
            return self._administrative_load(envelope)
        if any(word in q for word in ("streamline", "top three", "process", "improve", "bottleneck")):
            return self._streamline(envelope)
        if any(word in q for word in ("delegate", "delegat", "hand off", "assign to", "my squad")):
            return self._delegation(envelope)
        if any(word in q for word in ("capacity", "more work", "workload", "bandwidth", "who appears")):
            return self._capacity(envelope)
        return self._overview(envelope)

    def _administrative_load(self, envelope: dict[str, Any]) -> str:
        open_tasks = self._open_tasks(envelope)
        if not open_tasks:
            return "There are no open tasks in the authorised context to analyse."
        admin = [t for t in open_tasks if (t.get("work_type") or "") in _ADMIN_WORK_TYPES]
        mission = [t for t in open_tasks if t.get("work_type") == "mission"]
        effort_known = [t for t in open_tasks if t.get("effort_hours") is not None]
        admin_hours = sum(t["effort_hours"] for t in admin if t.get("effort_hours") is not None)
        mission_hours = sum(t["effort_hours"] for t in mission if t.get("effort_hours") is not None)
        total_hours = admin_hours + mission_hours
        total_known_hours = sum(t["effort_hours"] for t in effort_known)
        task_share = (len(admin) / len(open_tasks) * 100) if open_tasks else 0
        hour_share = (admin_hours / total_hours * 100) if total_hours else 0

        categories: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for task in admin:
            categories[task.get("category") or "Uncategorised"].append(task)
        ranked = sorted(categories.items(), key=lambda kv: (-len(kv[1]), kv[0]))

        lines = [
            "Basis: this is not measured time. The authorised records contain no time tracking; "
            "the analysis uses open task counts, due dates, recurrence, and planning effort estimates.",
            "",
            f"Administrative and mission-support work accounts for {len(admin)} of {len(open_tasks)} open tasks "
            f"({task_share:.0f}%).",
        ]
        unclassified = len(open_tasks) - len(admin) - len(mission)
        if unclassified:
            lines.append(
                f"{unclassified} open task(s) have no work classification and are excluded from this split."
            )
        if effort_known:
            lines.append(
                f"Using effort estimates where present, administrative work is about {admin_hours:g} of "
                f"{total_hours:g} estimated hours ({hour_share:.0f}%); {len(effort_known)} of "
                f"{len(open_tasks)} open tasks carry an estimate."
            )
        else:
            lines.append("No open task carries an effort estimate, so only task volume can be compared.")
        if total_known_hours and len(effort_known) < len(open_tasks):
            lines.append(
                f"{len(open_tasks) - len(effort_known)} open tasks have no effort estimate, so the hour split "
                "understates the total."
            )
        if ranked:
            lines.append("")
            lines.append("Where administrative load concentrates:")
            for category, tasks in ranked[:3]:
                refs = " ".join(self._ref(t) for t in tasks[:3])
                overdue = sum(1 for t in tasks if t.get("urgency") == "overdue")
                lines.append(f"- {category}: {len(tasks)} open task(s), {overdue} overdue. {refs}")
        mission_refs = " ".join(self._ref(t) for t in mission[:3])
        if mission:
            lines.append("")
            lines.append(f"Mission work in the same context: {len(mission)} open task(s). {mission_refs}")
        lines.append("")
        lines.append(
            "Recommendation, not a fact: shift recurring administrative work to the team with the lowest "
            "current task load and protect mission tasks from those hours."
        )
        return "\n".join(lines)

    def _streamline(self, envelope: dict[str, Any]) -> str:
        open_tasks = self._open_tasks(envelope)
        if not open_tasks:
            return "There are no open tasks in the authorised context to rank."
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for task in open_tasks:
            grouped[task.get("category") or "Uncategorised"].append(task)
        scored = []
        for category, tasks in grouped.items():
            overdue = sum(1 for t in tasks if t.get("urgency") == "overdue")
            recurring = sum(1 for t in tasks if t.get("recurrence"))
            effort = sum(t["effort_hours"] for t in tasks if t.get("effort_hours") is not None)
            scored.append(
                (
                    len(tasks) * 2 + overdue * 3 + recurring,
                    len(tasks),
                    overdue,
                    recurring,
                    effort,
                    category,
                    tasks,
                )
            )
        scored.sort(key=lambda row: (-row[0], -row[1], row[5]))
        lines = [
            "Basis: open task volume, overdue status, recurrence, and planning effort estimates; "
            "the records do not contain measured process time.",
            "",
            "Top three processes to streamline (recommendations, not facts):",
        ]
        for index, (_, count, overdue, recurring, effort, category, tasks) in enumerate(scored[:3], start=1):
            refs = " ".join(self._ref(t) for t in tasks[:3])
            lines.append(
                f"{index}. {category} — {count} open task(s), {overdue} overdue, {recurring} recurring; "
                f"estimated effort {effort:g}h where recorded. {refs}"
            )
        lines.append("")
        lines.append(
            "Recommendation, not a fact: start with the highest-scoring category and remove duplicate "
            "hand-offs or manual roll-ups before adding people."
        )
        return "\n".join(lines)

    def _delegation(self, envelope: dict[str, Any]) -> str:
        open_tasks = self._open_tasks(envelope)
        asker = envelope.get("meta", {}).get("asker_id")
        members = self._members(envelope)
        labels = {m["user_id"]: m.get("display_name") or m["user_id"] for m in members}
        candidates = [
            task
            for task in open_tasks
            if task.get("accountable_owner_id") == asker
            and (
                task.get("assignee") is None
                or (
                    isinstance(task.get("assignee"), dict)
                    and task["assignee"].get("kind") == "user"
                    and task["assignee"].get("id") == asker
                )
            )
        ]
        candidates.sort(
            key=lambda t: (_urgency_rank(t), t.get("due_date") or "9999", t["task_id"])
        )
        if not candidates:
            return (
                "No open task in the authorised context is both owned by you and not already assigned "
                "to another squad member, so I cannot identify a delegation candidate."
            )
        loads = self._member_loads(envelope, open_tasks)
        eligible = {
            member["user_id"]: member
            for member in members
            if member["user_id"] != asker and member.get("role") != "read_only"
        }
        available = sorted(
            ((uid, load) for uid, load in loads.items() if uid in eligible),
            key=lambda item: (item[1]["count"], item[1]["effort"], item[0]),
        )
        lines = [
            "Basis: task ownership, current assignees, and open task/effort counts. "
            "This is not a judgement about qualifications.",
            "",
            f"{len(candidates)} open task(s) are owned by you and not assigned to another squad member:",
        ]
        for task in candidates[:5]:
            lines.append(f"- {task.get('title')} ({task.get('category')}, {task.get('urgency')}). {self._ref(task)}")
        if available:
            lines.append("")
            lines.append("Lowest current load among squad members (candidate recipients, not confirmed availability):")
            for uid, load in available[:3]:
                member_item = next((m for m in members if m["user_id"] == uid), None)
                ref = f"[member:{uid}]"
                teams = ", ".join(member_item.get("team_ids") or []) if member_item else "none"
                lines.append(
                    f"- {labels.get(uid, uid)}: {load['count']} open task(s), {load['effort']:g}h estimated, "
                    f"teams: {teams or 'none'}. {ref}"
                )
        lines.append("")
        lines.append(
            "Recommendation, not a fact: confirm the member's leave, appointments, and qualifications "
            "before assigning; those are not in the authorised records."
        )
        return "\n".join(lines)

    def _capacity(self, envelope: dict[str, Any]) -> str:
        open_tasks = self._open_tasks(envelope)
        members = self._members(envelope)
        if not members:
            return (
                "The authorised context has no squad roster, so I cannot compare capacity. "
                "Task counts alone would not establish availability."
            )
        loads = self._member_loads(envelope, open_tasks)
        asker = envelope.get("meta", {}).get("asker_id")
        eligible = {
            member["user_id"]: member
            for member in members
            if member["user_id"] != asker and member.get("role") != "read_only"
        }
        ranked = sorted(
            ((uid, load) for uid, load in loads.items() if uid in eligible),
            key=lambda item: (item[1]["count"], item[1]["effort"], item[0]),
        )
        lines = [
            "Basis: open task count and planning effort estimates per member. This is not confirmed "
            "availability: the records do not contain leave, appointments, qualifications, or unrecorded work.",
            "",
            "Members with the lightest recorded load:",
        ]
        for uid, load in ranked[:3]:
            member = next((m for m in members if m["user_id"] == uid), None)
            name = member.get("display_name") if member else uid
            teams = ", ".join(member.get("team_ids") or []) if member else "none"
            refs = " ".join(self._ref(t) for t in load["tasks"][:3])
            lines.append(
                f"- {name}: {load['count']} open task(s), {load['effort']:g}h estimated, "
                f"{load['overdue']} overdue; teams: {teams or 'none'}. [member:{uid}] {refs}".rstrip()
            )
        lines.append("")
        lines.append(
            "Missing information: leave, duty schedule, appointments, qualifications, and work that is "
            "not captured as a task. Treat this as a prompt for a conversation, not a staffing decision."
        )
        return "\n".join(lines)

    def _overview(self, envelope: dict[str, Any]) -> str:
        open_tasks = self._open_tasks(envelope)
        if not open_tasks:
            return "There are no open tasks in the authorised context."
        overdue = [t for t in open_tasks if t.get("urgency") == "overdue"]
        due = [t for t in open_tasks if t.get("urgency") == "due"]
        grouped: dict[str, int] = defaultdict(int)
        for task in open_tasks:
            grouped[task.get("category") or "Uncategorised"] += 1
        top = sorted(grouped.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
        lines = [
            "I can answer from the authorised records. Current picture:",
            f"- {len(open_tasks)} open task(s), {len(overdue)} overdue, {len(due)} due today.",
        ]
        for category, count in top:
            refs = " ".join(self._ref(t) for t in open_tasks if (t.get("category") or "Uncategorised") == category)[:2]
            lines.append(f"- {category}: {count} open task(s). {refs}")
        lines.append("")
        lines.append(
            "Ask about administrative load, processes to streamline, delegation candidates, or who has "
            "capacity. I will state the basis and cite the records."
        )
        return "\n".join(lines)

    # -- helpers -------------------------------------------------------
    @staticmethod
    def _open_tasks(envelope: dict[str, Any]) -> list[dict[str, Any]]:
        return [
            item
            for item in envelope.get("items", [])
            if item.get("kind") == "task" and item.get("status") == "open"
        ]

    @staticmethod
    def _members(envelope: dict[str, Any]) -> list[dict[str, Any]]:
        return [item for item in envelope.get("items", []) if item.get("kind") == "member"]

    @staticmethod
    def _ref(task: dict[str, Any]) -> str:
        return f"[task:{task.get('task_id')}]"

    @staticmethod
    def _member_loads(envelope: dict[str, Any], open_tasks: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        loads: dict[str, dict[str, Any]] = {
            member["user_id"]: {"count": 0, "effort": 0.0, "overdue": 0, "tasks": []}
            for member in FakeJevProvider._members(envelope)
        }
        for task in open_tasks:
            assignee = task.get("assignee")
            uid = assignee.get("id") if isinstance(assignee, dict) and assignee.get("kind") == "user" else None
            if uid is None:
                continue
            load = loads.setdefault(uid, {"count": 0, "effort": 0.0, "overdue": 0, "tasks": []})
            load["count"] += 1
            load["effort"] += task.get("effort_hours") or 0.0
            if task.get("urgency") == "overdue":
                load["overdue"] += 1
            load["tasks"].append(task)
        return loads
