# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-152: Responsible Person form — filling of a new record and a copy: organization, kind, date, title, visibility.

Source of truth: docs/компанія/відповідальні-особи.md, "Поведінка полів › Шапка"
(Код, Організація, Вид відповідальної особи, Діє з, Найменування, Коментар, Позначка на видалення).
Employee, person name and position are KOM-153; the key uniqueness and the date limit are KOM-154.
"""

import frappe
from frappe.utils import formatdate, getdate, nowdate

from hivefirm.core.forms import on_change, on_copy, on_create

DOCTYPE = "Responsible Person"
HEAD = "head"
CHIEF_ACCOUNTANT = "chief_accountant"
CASHIER = "cashier"
COPIED = ("organization", "responsible_kind", "employee", "person_name", "position_name")
MIN_VALID_FROM = "2000-01-01"


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _context(doc):
    flags = _get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def _is_saved(doc):
    name = _get(doc, "name")
    return bool(name) and bool(frappe.db.exists(DOCTYPE, name))


def _single_organization():
    organizations = frappe.get_all("Organization", filters={"deletion_mark": 0}, pluck="name", limit=2)
    return organizations[0] if len(organizations) == 1 else None


def _default_organization(context):
    """List filter / organization card, else the user's main organization (KOM-016), else the only one."""
    organization = (context.get("filters") or {}).get("organization") or context.get("organization")
    if organization:
        return organization
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    return organization or _single_organization()


def _records(organization, kind=None):
    filters = {"organization": organization, "deletion_mark": 0}
    if kind:
        filters["responsible_kind"] = kind
    return frappe.db.count(DOCTYPE, filters)


def _default_kind(organization):
    """head for the first record of the organization, then chief_accountant, then cashier."""
    if not organization or not _records(organization):
        return HEAD
    if not _records(organization, CHIEF_ACCOUNTANT):
        return CHIEF_ACCOUNTANT
    return CASHIER


def _default_valid_from(organization):
    """First record: the earlier of the organization creation date and the accounting start date; else today."""
    today = getdate(nowdate())
    if not organization or _records(organization):
        return today
    created = frappe.db.get_value("Organization", organization, "creation")
    start = frappe.db.get_single_value("HiveFirm Settings", "accounting_start_date")
    dates = [getdate(value) for value in (created, start) if value]
    return min(dates) if dates else today


@on_create(DOCTYPE)
def on_create_responsible_person(doc):
    organization = _default_organization(_context(doc))
    doc.organization = organization or None
    doc.responsible_kind = _default_kind(organization)
    doc.valid_from = _default_valid_from(organization)
    doc.code = None
    doc.comment = None
    doc.deletion_mark = 0


@on_copy(DOCTYPE)
def on_copy_responsible_person(doc, source):
    for field in COPIED:
        doc.set(field, _get(source, field))
    doc.code = None
    doc.comment = None
    doc.valid_from = getdate(nowdate())
    doc.deletion_mark = 0


def _title(doc):
    from hivefirm.company import enums

    kind = _get(doc, "responsible_kind")
    kind_label = enums.label("responsible_kind", kind) if kind else ""
    valid_from = _get(doc, "valid_from")
    date = formatdate(valid_from, "dd.mm.yyyy") if valid_from else ""
    return f"{kind_label}: {_get(doc, 'person_name', '')} з {date}"[:200]


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The title is recomputed; the key uniqueness (organization, kind, date) is checked on save (KOM-154)."""
    doc.title = _title(doc)


@on_change(DOCTYPE, "valid_from")
def on_change_valid_from(doc, row=None):
    """A changed date of a saved record affects the print forms between the old and the new date (warning only)."""
    if not _is_saved(doc):
        return
    stored = frappe.db.get_value(DOCTYPE, _get(doc, "name"), "valid_from")
    current = _get(doc, "valid_from")
    if not stored or not current or getdate(stored) == getdate(current):
        return
    first, last = sorted((getdate(stored), getdate(current)))
    frappe.msgprint(
        "Зміна дати вплине на друковані форми документів "
        f"з {formatdate(first, 'dd.mm.yyyy')} по {formatdate(last, 'dd.mm.yyyy')}"
    )


def read_only_fields(doc):
    return ["code", "title"]


def visible_fields(doc):
    """organization is shown with several organizations; employee with the payroll subsystem (П4)."""
    from hivefirm.company.settings import is_enabled

    shown = {"code", "organization", "responsible_kind", "valid_from", "employee", "person_name",
             "position_name", "comment", "deletion_mark"}
    if not is_enabled("use_multiple_organizations"):
        shown.discard("organization")
    if not is_enabled("use_payroll"):
        shown.discard("employee")
    return shown


def field_limits(doc=None, fieldname=None):
    """valid_from is not earlier than 01.01.2000."""
    limits = {"valid_from": {"min_date": MIN_VALID_FROM}}
    return limits.get(fieldname, {}) if fieldname else limits
