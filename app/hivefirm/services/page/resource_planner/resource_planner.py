# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import frappe
from frappe import _
from frappe.utils import add_days, getdate

VIEW_MODES = ("day", "week", "month")
DEFAULT_VIEW_MODE = "week"
DEFAULT_SLOT_MINUTES = 60
FROZEN_STATES = ("Завершене", "Скасоване")
READ_ROLES = {"Administrator", "System Manager", "Адміністратор", "Диспетчер", "Менеджер сервісу", "Керівник"}
EDIT_ROLE = "Редагування замовлень-нарядів"
LOAD_DOCTYPE = "Resource Load Register"


def _parse(value: Any, default: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except Exception:
            return default
    return default if value is None else value


def _check_read() -> None:
    user = frappe.session.user
    if user == "Administrator":
        return
    if not set(frappe.get_roles(user)) & READ_ROLES:
        frappe.throw(_("Немає прав на перегляд планувальника ресурсів"), exc=frappe.PermissionError)


def _check_enabled() -> None:
    from hivefirm.company.settings import is_enabled

    if not is_enabled("use_work_orders"):
        frappe.throw(_("Планувальник ресурсів доступний при використанні замовлень-нарядів"))


def get_period(view_mode: str, anchor_date=None) -> tuple[Any, Any]:
    """Inclusive date range of the grid around the anchor date (week starts on Monday)."""
    if view_mode not in VIEW_MODES:
        frappe.throw(_("Недопустиме значення параметра «Режим»"))
    anchor = getdate(anchor_date) if anchor_date else getdate()
    if view_mode == "day":
        return anchor, anchor
    if view_mode == "week":
        start = add_days(anchor, -anchor.weekday())
        return start, add_days(start, 6)
    start = anchor.replace(day=1)
    nxt = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    return start, add_days(nxt, -1)


def _slot_minutes() -> int:
    from hivefirm.company.settings import get_setting

    try:
        return int(get_setting("default_slot_minutes") or DEFAULT_SLOT_MINUTES)
    except Exception:
        return DEFAULT_SLOT_MINUTES


@frappe.whitelist()
def get_defaults() -> dict:
    _check_read()
    _check_enabled()
    return {"view_mode": DEFAULT_VIEW_MODE, "date": str(getdate()), "slot_minutes": _slot_minutes()}


@frappe.whitelist()
def get_resources(resource_kind=None, resources=None, department=None) -> list[dict]:
    """Active enterprise resources; frappe.get_list applies RLS (permission query)."""
    _check_read()
    _check_enabled()
    filters: dict = {"is_active": 1}
    if resource_kind:
        filters["resource_kind"] = resource_kind
    if department:
        filters["department"] = department
    names = _parse(resources, [])
    if names:
        filters["name"] = ["in", names]
    return frappe.get_list(
        "Enterprise Resource",
        filters=filters,
        fields=["name", "title", "resource_kind", "department", "work_schedule", "capacity"],
        order_by="title asc",
    )


@frappe.whitelist()
def get_grid(view_mode=DEFAULT_VIEW_MODE, date=None, resource_kind=None, resources=None,
             department=None, organization=None) -> dict:
    """Rows = resources, blocks = Resource Load register records within the period."""
    _check_read()
    _check_enabled()
    start, end = get_period(view_mode, date)
    rows = get_resources(resource_kind, resources, department)
    blocks: list[dict] = []
    if rows and frappe.db.exists("DocType", LOAD_DOCTYPE):
        filters: dict = {
            "enterprise_resource": ["in", [r["name"] for r in rows]],
            "period_start": ["<=", f"{end} 23:59:59"],
            "period_end": [">=", f"{start} 00:00:00"],
        }
        if organization:
            filters["organization"] = organization
        blocks = frappe.get_list(LOAD_DOCTYPE, filters=filters, fields=["*"], limit_page_length=0)
    return {
        "start": str(start),
        "end": str(end),
        "view_mode": view_mode,
        "slot_minutes": _slot_minutes(),
        "resources": rows,
        "blocks": blocks,
    }
