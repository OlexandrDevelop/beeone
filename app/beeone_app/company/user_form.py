# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the User form (KOM-157, FND-004).

Source of truth: docs/компанія/користувачі.md, "Поведінка полів".
Checks on save are in user_ext.User (KOM-158), roles are KOM-159.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_copy, on_create

DOCTYPE = "User"
DEFAULT_LANGUAGE = "uk"
NAME_FIELDS = ("last_name", "first_name", "middle_name")


def _get(doc, field):
    return doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)


def _set(doc, field, value):
    if hasattr(doc, "set"):
        doc.set(field, value)
    else:
        setattr(doc, field, value)


def full_name(doc):
    """«{last_name} {first_name} {middle_name}» without extra spaces."""
    return " ".join(str(_get(doc, field)).strip() for field in NAME_FIELDS if _get(doc, field) and str(_get(doc, field)).strip())


@on_create(DOCTYPE)
def on_create_user(doc):
    doc.enabled = 1
    doc.language = DEFAULT_LANGUAGE
    for field in ("email", "mobile_no", "comment"):
        _set(doc, field, None)


@on_copy(DOCTYPE)
def on_copy_user(doc, source):
    for field in ("email", "mobile_no", "employee", "comment", *NAME_FIELDS, "full_name"):
        _set(doc, field, None)
    doc.language = _get(source, "language")
    doc.enabled = 1
    doc.roles = []


@on_change(DOCTYPE, "last_name")
@on_change(DOCTYPE, "first_name")
@on_change(DOCTYPE, "middle_name")
def on_change_name(doc, row=None):
    _set(doc, "full_name", full_name(doc))


@on_change(DOCTYPE, "employee")
def on_change_employee(doc, row=None):
    """Empty name parts are taken from the individual of the employee; filled ones are kept."""
    employee = _get(doc, "employee")
    individual = employee and frappe.db.get_value("Employee", employee, "individual")
    if individual:
        values = frappe.db.get_value("Individual", individual, [*NAME_FIELDS, "full_name"], as_dict=True) or {}
        parts = [values.get(field) for field in NAME_FIELDS]
        if not any(parts) and values.get("full_name"):
            parts = (values["full_name"].split() + [None] * 3)[:3]
            parts[2] = " ".join(values["full_name"].split()[2:]) or None
        for field, value in zip(NAME_FIELDS, parts):
            if value and not (_get(doc, field) or "").strip():
                _set(doc, field, value)
    _set(doc, "full_name", full_name(doc))


@on_change(DOCTYPE, "email")
def on_change_email(doc, row=None):
    """A saved user is renamed to the new address with references updated (platform mechanism)."""


@on_change(DOCTYPE, "enabled")
def on_change_enabled(doc, row=None):
    """Sessions of a disabled user are ended on save (user_ext.User.on_update)."""


@choice(DOCTYPE, "employee", message="Співробітник „{значення}“ недоступний для вибору")
def employee_choice(doc, row=None):
    """Not dismissed employees not linked to another active user (the own link stays available)."""
    own = _get(doc, "name") or ""
    linked = frappe.db.sql_list(
        "select employee from `tabUser` where enabled = 1 and coalesce(employee, '') != '' and name != %s", (own,))
    return {"state": ["!=", "dismissed"], "name": ["not in", linked or [""]]}


def _is_admin():
    from beeone_app.company.user_ext import is_admin

    return is_admin()


def visible_fields(doc) -> set:
    """Fields shown on the form; the others are hidden."""
    from beeone_app.company.settings import is_enabled

    shown = {"email", "first_name", "last_name", "middle_name", "full_name", "enabled", "mobile_no",
             "access_groups_display", "roles"}
    if frappe.db.count("Language", {"enabled": 1}) > 1:
        shown.add("language")
    if is_enabled("use_payroll"):
        shown.add("employee")
    if _is_admin():
        shown.add("comment")
    return shown


def read_only_fields(doc) -> list:
    fields = ["full_name", "access_groups_display", "roles"]
    name = _get(doc, "name")
    if name and not _get(doc, "__islocal") and name == frappe.session.user and not _is_admin():
        fields.append("email")
    return fields
