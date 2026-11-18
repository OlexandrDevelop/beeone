# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Form handlers of the Employee identity fields (ZAR-009).

Source of truth: docs/зарплата/співробітники.md, «Поведінка полів › Шапка»
(Табельний номер, Фізична особа, Організація, Тип зайнятості).
"""

import frappe

from hivefirm.core.choice import choice
from hivefirm.core.forms import on_change, on_create

DOCTYPE = "Employee"
HR_RIGHT = "Керування кадровими даними"
DEFAULT_EMPLOYMENT_TYPE = "main"


def _is_new(doc):
    if hasattr(doc, "is_new"):
        return bool(doc.is_new())
    return not doc.get("creation")


def can_edit_number(user=None):
    return HR_RIGHT in set(frappe.get_roles(user))


def _default_organization():
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    found = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2, ignore_permissions=True)
    return found[0] if len(found) == 1 else None


@on_create(DOCTYPE)
def on_create_employee(doc):
    """Number is empty until the first save; the organization is the user's main one."""
    doc.employee_number = None
    doc.individual = None
    doc.organization = _default_organization()
    doc.employment_type = DEFAULT_EMPLOYMENT_TYPE


@choice(DOCTYPE, "individual", message="Фізична особа „{значення}“ позначена на видалення")
def choose_individual(doc, row=None):
    return {}


@choice(DOCTYPE, "organization", message="Організація „{значення}“ позначена на видалення")
def choose_organization(doc, row=None):
    return {}


def fill_from_individual(doc):
    """Hook for payout_method / iban from the individual's data; the individual has no such
    fields yet (added by ZAR-010), so the default `cash` stays."""


@on_change(DOCTYPE, "individual")
def on_change_individual(doc, row=None):
    fill_from_individual(doc)


def read_only_fields(doc):
    """individual and organization after the first save, employment_type after the first hire,
    employee_number without the right «Керування кадровими даними»."""
    fields = []
    if not _is_new(doc):
        fields += ["individual", "organization"]
    if (doc.get("state") or "not_hired") != "not_hired":
        fields.append("employment_type")
    if not can_edit_number():
        fields.append("employee_number")
    return fields


def visible_fields(doc) -> set:
    from hivefirm.company.settings import is_enabled

    return {"organization"} if is_enabled("use_multiple_organizations") else set()
