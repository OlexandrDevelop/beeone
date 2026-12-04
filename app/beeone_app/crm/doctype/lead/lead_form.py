# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""
Form behavior of the Lead fields (CRM-014, FND-004).

Source of truth: docs/crm/ліди.md, "Поведінка полів › Шапка".
"""

import frappe
from frappe.utils import now_datetime

from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "Lead"
NEW_STAGE = "Новий"
NEW_STATUS = "new"
COPY_SUFFIX = " (копія)"
_CLEARED_ON_COPY = ("code", "counterparty", "converted_on", "lost_reason", "last_activity")


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _set(doc, field, value):
    if isinstance(doc, dict):
        doc[field] = value
    else:
        doc.set(field, value)


def current_employee():
    """Active Employee of the current user, or None."""
    return frappe.db.get_value(
        "Employee", {"user": frappe.session.user, "state": ["!=", "dismissed"]}, "name"
    )


def _reset_state(doc):
    _set(doc, "status", NEW_STATUS)
    _set(doc, "stage", NEW_STAGE)
    _set(doc, "created_on", now_datetime())


@on_create(DOCTYPE)
def on_create_lead(doc):
    _reset_state(doc)
    _set(doc, "responsible", current_employee())


@on_copy(DOCTYPE)
def on_copy_lead(doc, source):
    """New code, «Новий» stage and state; conversion/loss traces are not copied."""
    for field in _CLEARED_ON_COPY:
        _set(doc, field, None)
    _reset_state(doc)
    name = _get(source, "lead_name", "")
    _set(doc, "lead_name", f"{name}{COPY_SUFFIX}" if name else name)
    _set(doc, "responsible", current_employee() or _get(source, "responsible"))


@on_change(DOCTYPE, "is_company")
def on_change_is_company(doc, row=None):
    """«ні» clears contact_name; «так» never restores an old value."""
    if not int(_get(doc, "is_company", 0) or 0):
        _set(doc, "contact_name", "")


def visible_fields(doc) -> set:
    """contact_name / position are shown for a company only."""
    if int(_get(doc, "is_company", 0) or 0):
        return {"contact_name", "position"}
    return set()
