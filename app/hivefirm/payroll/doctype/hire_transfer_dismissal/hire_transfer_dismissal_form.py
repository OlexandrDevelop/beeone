# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Hire Transfer Dismissal: behaviour of the header — creation, copy, operation kind, organization, availability (ZAR-021).

Source: docs/зарплата/кадрове-переміщення.md (Поведінка полів › Шапка).
The closed-period check on posting is ZAR-024; rows are ZAR-022/023.
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Hire Transfer Dismissal"
TABLE = "employees"

OPERATION_KINDS = ("hire", "transfer", "dismissal")
# columns of the table «Співробітники» shown for each kind of operation
HIRE_COLUMNS = ("department", "position", "work_schedule", "employment_type", "salary_amount")
DISMISSAL_COLUMNS = ("dismissal_reason",)
COLUMNS_BY_KIND = {"hire": HIRE_COLUMNS, "transfer": HIRE_COLUMNS, "dismissal": DISMISSAL_COLUMNS}
ALL_COLUMNS = HIRE_COLUMNS + DISMISSAL_COLUMNS

CONFIRM_COLUMNS = "Очистити дані колонок, які не використовуються для цього виду операції?"
CONFIRM_ROWS = "Очистити список співробітників?"


def _rows(doc):
    return list(doc.get(TABLE) or [])


def _user_organization():
    from hivefirm.company.settings import get_setting

    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or get_setting("default_organization")


def _context(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _filled(value):
    return value not in (None, "", 0, 0.0)


def visible_row_fields(doc, row=None):
    """Columns of the table «Співробітники» shown for the operation kind of the document."""
    return set(COLUMNS_BY_KIND.get(doc.get("operation_kind") or "hire", HIRE_COLUMNS))


# ---------------------------------------------------------------- creation and copy


@on_create(DOCTYPE)
def on_create_hire_transfer_dismissal(doc):
    kind = _context(doc).get("operation_kind")
    doc.posting_date = frappe.utils.nowdate()
    doc.posting_time = frappe.utils.nowtime()
    doc.operation_kind = kind if kind in OPERATION_KINDS else "hire"
    doc.organization = _user_organization()
    doc.responsible = None
    doc.owner = frappe.session.user
    doc.comment = None


@on_copy(DOCTYPE)
def on_copy_hire_transfer_dismissal(doc, source):
    # the number is assigned at the first save; the author is the current user
    doc.name = None
    doc.owner = frappe.session.user
    doc.posting_time = frappe.utils.nowtime()


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "operation_kind")
def on_change_operation_kind(doc, row=None):
    if row is not None:
        return
    hidden = [c for c in ALL_COLUMNS if c not in visible_row_fields(doc)]
    rows = _rows(doc)
    if any(_filled(r.get(c)) for r in rows for c in hidden):
        confirm(CONFIRM_COLUMNS, key="clear_kind_columns")
    for r in rows:
        for c in hidden:
            r.set(c, 0 if c == "salary_amount" else None)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    if row is not None:
        return
    if _rows(doc):
        confirm(CONFIRM_ROWS, key="clear_employees")
        doc.set(TABLE, [])


# ---------------------------------------------------------------- choice and availability


def _allowed_organizations():
    """The organizations the session user may use (RLS, User Permission); None when not restricted."""
    user = frappe.session.user
    if user == "Administrator":
        return None
    from frappe.permissions import get_user_permissions

    entries = (get_user_permissions(user) or {}).get("Organization")
    return [entry.get("doc") for entry in entries] if entries else None


@choice(DOCTYPE, "organization")
def organization_choice(doc, row=None):
    filters = {"deletion_mark": 0}
    allowed = _allowed_organizations()
    if allowed is not None:
        filters["name"] = ["in", allowed or [""]]
    return filters


def _period_closed(doc):
    organization, day = doc.get("organization"), doc.get("posting_date")
    if not organization or not day:
        return False
    from hivefirm.company.policy import lock_date

    return lock_date(organization, day) is not None


def field_state(doc, field):
    """Availability of a form field: {"read_only": bool, "hidden": bool}; hiding never clears the value."""
    read_only = hidden = False
    if field in ("name", "owner"):
        read_only = True
    elif field in ("posting_date", "posting_time"):
        read_only = _period_closed(doc)
    elif field == "operation_kind":
        read_only = doc.get("docstatus") == 1
    elif field == "organization":
        from hivefirm.company.settings import is_enabled

        hidden = not is_enabled("use_multiple_organizations")
    return {"read_only": read_only, "hidden": hidden}


def read_only_fields(doc):
    return [f for f in ("name", "owner", "posting_date", "posting_time", "operation_kind") if field_state(doc, f)["read_only"]]
