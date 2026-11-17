# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import frappe
from frappe import _
from frappe.utils import add_days, get_datetime, getdate, now_datetime

VIEW_MODES = ("day", "week", "month", "list")
EVENT_KINDS = ("call", "meeting", "email", "sms", "other")
TASK_KIND = "task"
FINAL_EVENT_STATES = ("done", "missed", "cancelled")
FINAL_TASK_STATES = ("done", "cancelled")
DEFAULT_EVENT_STATES = ("planned",)
DEFAULT_TASK_STATES = ("new", "in_progress")
MANAGER_ROLES = {"Administrator", "System Manager", "Адміністратор", "Керівник"}
CREATOR_ROLES = MANAGER_ROLES | {"Менеджер з продажу"}


def _parse(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return default
    return default if value is None else value


def _is_manager() -> bool:
    user = frappe.session.user
    return user == "Administrator" or bool(set(frappe.get_roles(user)) & MANAGER_ROLES)


def _current_employee() -> str | None:
    return frappe.db.get_value("Employee", {"user_id": frappe.session.user}, "name")


def _allowed_employees(requested: list[str]) -> list[str]:
    """Employees whose calendar the user may see: own; managers - any."""
    own = _current_employee()
    if _is_manager():
        return requested or ([own] if own else [])
    if not requested:
        return [own] if own else []
    return [e for e in requested if e == own]


def get_period(view_mode: str, anchor_date=None) -> tuple[Any, Any]:
    """Inclusive date range shown around the anchor date (week starts on Monday)."""
    if view_mode not in VIEW_MODES:
        frappe.throw(_("Недопустиме значення параметра «Режим»"))
    anchor = getdate(anchor_date) if anchor_date else getdate()
    if view_mode == "day":
        return anchor, anchor
    if view_mode == "week":
        start = add_days(anchor, -anchor.weekday())
        return start, add_days(start, 6)
    start = anchor.replace(day=1)
    next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    end = add_days(next_month, -1)
    if view_mode == "list":
        return start, end
    return start, end


@frappe.whitelist()
def get_items(
    employees=None, view_mode="week", anchor_date=None, show_kinds=None, show_states=None
) -> dict[str, Any]:
    """Events and tasks of the period; a read-only view over the documents (RLS applies)."""
    employees = _allowed_employees(_parse(employees, []))
    start, end = get_period(view_mode, anchor_date)
    kinds = set(_parse(show_kinds, None) or (*EVENT_KINDS, TASK_KIND))
    states = set(_parse(show_states, None) or (*DEFAULT_EVENT_STATES, *DEFAULT_TASK_STATES, "done"))
    period_from = get_datetime(start)
    period_to = get_datetime(add_days(end, 1))
    now = now_datetime()
    items: list[dict[str, Any]] = []

    if employees and kinds & set(EVENT_KINDS):
        events = frappe.get_list(
            "CRM Event",
            filters={
                "responsible": ["in", employees],
                "event_kind": ["in", sorted(kinds & set(EVENT_KINDS))],
                "state": ["in", sorted(states)],
                "start_at": ["<", period_to],
            },
            or_filters=[["end_at", ">=", period_from], ["start_at", ">=", period_from]],
            fields=[
                "name", "subject", "event_kind", "state", "start_at", "end_at",
                "all_day", "counterparty", "lead", "responsible",
            ],
            order_by="start_at asc",
            limit_page_length=0,
        )
        for e in events:
            e["item_type"] = "event"
            e["multi_day"] = bool(
                e.get("end_at") and getdate(e["end_at"]) > getdate(e["start_at"])
            )
            e["done"] = e["state"] == "done"
            items.append(e)

    if employees and TASK_KIND in kinds:
        tasks = frappe.get_list(
            "Task Entry",
            filters={
                "assignee": ["in", employees],
                "state": ["in", sorted(states)],
            },
            or_filters=[
                ["due_date", "between", [period_from, period_to]],
                ["due_date", "<", now],
            ],
            fields=[
                "name", "subject", "state", "due_date", "priority",
                "counterparty", "lead", "assignee",
            ],
            order_by="due_date asc",
            limit_page_length=0,
        )
        today = getdate(now)
        for t in tasks:
            t["item_type"] = "task"
            t["responsible"] = t["assignee"]
            t["high_priority"] = t["priority"] == "high"
            t["overdue"] = bool(
                t["due_date"]
                and get_datetime(t["due_date"]) < now
                and t["state"] not in FINAL_TASK_STATES
            )
            if t["overdue"]:
                # overdue tasks are shown on "Today" in red
                if not (start <= today <= end):
                    continue
                t["display_date"] = today
            else:
                if not t["due_date"] or not (period_from <= get_datetime(t["due_date"]) < period_to):
                    continue
                t["display_date"] = getdate(t["due_date"])
            items.append(t)

    return {"period_from": start, "period_to": end, "items": items}


@frappe.whitelist()
def move_item(item_type, name, start_at=None, end_at=None, due_date=None) -> dict[str, Any]:
    """Drag / resize: changes the dates through the document, so its checks apply."""
    if item_type == "event":
        doctype, final = "CRM Event", FINAL_EVENT_STATES
    elif item_type == "task":
        doctype, final = "Task Entry", FINAL_TASK_STATES
    else:
        frappe.throw(_("Недопустимий вид елемента"))
    doc = frappe.get_doc(doctype, name)
    if doc.state in final:
        frappe.throw(_("Подію не можна перенести: {0}").format(_("стан фінальний")))
    doc.check_permission("write")
    if item_type == "event":
        doc.start_at = start_at or doc.start_at
        doc.end_at = end_at or doc.end_at
    else:
        doc.due_date = due_date or doc.due_date
    try:
        doc.save()
    except frappe.ValidationError as exc:
        frappe.throw(_("Подію не можна перенести: {0}").format(str(exc)))
    return {"name": doc.name}


@frappe.whitelist()
def set_state(item_type, name, state) -> dict[str, Any]:
    """Context menu «Виконано» / «Скасувати»."""
    if state not in ("done", "cancelled"):
        frappe.throw(_("Недопустиме значення стану"))
    doctype = {"event": "CRM Event", "task": "Task Entry"}.get(item_type)
    if not doctype:
        frappe.throw(_("Недопустимий вид елемента"))
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("write")
    doc.state = state
    doc.save()
    return {"name": doc.name, "state": doc.state}
