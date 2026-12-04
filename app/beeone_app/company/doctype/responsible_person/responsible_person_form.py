# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""KOM-152: Responsible Person form — filling of a new record and a copy: organization, kind, date, title, visibility.

Source of truth: docs/компанія/відповідальні-особи.md, "Поведінка полів › Шапка"
(Код, Організація, Вид відповідальної особи, Діє з, Найменування, Коментар, Позначка на видалення).
KOM-153 adds employee, person name, position and the calculated title.
Checks on save (required, uniqueness, employee, name, VAT kind, past periods) are in responsible_person.py (KOM-154).
"""

import frappe
from frappe.utils import formatdate, getdate, nowdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create

DOCTYPE = "Responsible Person"
HEAD = "head"
CHIEF_ACCOUNTANT = "chief_accountant"
CASHIER = "cashier"
DEFAULT_POSITIONS = {
    HEAD: "Керівник",
    CHIEF_ACCOUNTANT: "Головний бухгалтер",
    CASHIER: "Касир",
    "storekeeper": "Комірник",
    "vat_authorized": "Уповноважена особа ПДВ",
}
CONFIRM_REPLACE = "Замінити ПІБ і посаду даними співробітника?"
COPIED = ("organization", "responsible_kind", "employee", "person_name", "position_name")
MIN_VALID_FROM = "2000-01-01"


def _get(doc, field, default=None):
    value = doc.get(field) if hasattr(doc, "get") else getattr(doc, field, None)
    return default if value is None else value


def _context(doc):
    flags = _get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return (flags or {}).get("create_context") or {}


def default_position(kind):
    """Typical position of a responsible person kind; empty for an unknown kind."""
    return DEFAULT_POSITIONS.get(kind, "")


def short_signature(person_name):
    from beeone_app.company.doctype.responsible_person.responsible_person import short_signature as signature

    return signature(person_name)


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
    start = frappe.db.get_single_value("BeeOne Settings", "accounting_start_date")
    dates = [getdate(value) for value in (created, start) if value]
    return min(dates) if dates else today


@on_create(DOCTYPE)
def on_create_responsible_person(doc):
    organization = _default_organization(_context(doc))
    doc.organization = organization or None
    doc.responsible_kind = _default_kind(organization)
    doc.valid_from = _default_valid_from(organization)
    doc.position_name = default_position(doc.responsible_kind)
    doc.title = _title(doc)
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
    from beeone_app.company import enums

    kind = _get(doc, "responsible_kind")
    kind_label = enums.label("responsible_kind", kind) if kind else ""
    valid_from = _get(doc, "valid_from")
    date = formatdate(valid_from, "dd.mm.yyyy") if valid_from else ""
    return f"{kind_label}: {_get(doc, 'person_name', '')} з {date}"[:200]


def _autofill_flags(doc):
    flags = _get(doc, "flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return flags if flags is not None else {}


def _autofilled(doc, field, value):
    """The value was filled by the form, not typed: empty or equal to the last autofill."""
    return not value or value == _autofill_flags(doc).get(f"autofill_{field}")


def _remember(doc, field, value):
    doc.set(field, value)
    flags = _autofill_flags(doc)
    try:
        flags[f"autofill_{field}"] = value
    except TypeError:
        pass


def _employee_data(doc):
    """(full name of the employee's individual, position title on valid_from)."""
    from beeone_app.payroll.employee_history import state_on

    employee = _get(doc, "employee")
    individual = frappe.db.get_value("Employee", employee, "individual")
    name = frappe.db.get_value("Individual", individual, "full_name") if individual else None
    valid_from = _get(doc, "valid_from") or nowdate()
    state = state_on(employee, valid_from)
    position = frappe.db.get_value("Position", state["position"], "title") if state and state["position"] else None
    return name, position


@on_change(DOCTYPE, "responsible_kind")
def on_change_responsible_kind(doc, row=None):
    """Position follows the kind while it is empty or still a typical one (not edited by hand)."""
    position = _get(doc, "position_name")
    if _autofilled(doc, "position_name", position) or position in DEFAULT_POSITIONS.values():
        _remember(doc, "position_name", default_position(_get(doc, "responsible_kind")))
    doc.title = _title(doc)


@on_change(DOCTYPE, "employee")
def on_change_employee(doc, row=None):
    """Name and position come from the employee; hand-typed values are replaced only after confirmation."""
    if not _get(doc, "employee"):
        return
    name, position = _employee_data(doc)
    current_name = _get(doc, "person_name")
    current_position = _get(doc, "position_name")
    manual = not (
        _autofilled(doc, "person_name", current_name)
        and (_autofilled(doc, "position_name", current_position) or current_position in DEFAULT_POSITIONS.values())
    )
    if manual:
        confirm(CONFIRM_REPLACE)
    if name:
        _remember(doc, "person_name", name)
    if position:
        _remember(doc, "position_name", position)
    doc.title = _title(doc)


@on_change(DOCTYPE, "person_name")
def on_change_person_name(doc, row=None):
    """The title is recomputed; the print signature is short_signature(person_name)."""
    doc.title = _title(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The title is recomputed; the key uniqueness (organization, kind, date) is checked on save (KOM-154)."""
    doc.title = _title(doc)


@on_change(DOCTYPE, "valid_from")
def on_change_valid_from(doc, row=None):
    """The title is recomputed; a changed date of a saved record affects the print forms (warning only)."""
    doc.title = _title(doc)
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
    """person_name follows the employee card when an employee is chosen and payroll is on ("take from employee")."""
    from beeone_app.company.settings import is_enabled

    fields = ["code", "title"]
    if _get(doc, "employee") and is_enabled("use_payroll"):
        fields.append("person_name")
    return fields


@choice(DOCTYPE, "organization")
def choose_organization(doc, row=None):
    """Organizations not marked for deletion; User Permission is applied by the platform."""
    return {"deletion_mark": 0}


@choice(DOCTYPE, "employee", message="Співробітник „{значення}“ не належить організації або звільнений")
def choose_employee(doc, row=None):
    """Employees of the organization, not dismissed on valid_from, not marked for deletion."""
    from beeone_app.payroll.employee_history import state_on

    organization = _get(doc, "organization")
    if not organization:
        return {"name": ("in", [])}
    date = _get(doc, "valid_from") or nowdate()
    names = frappe.get_all(
        "Employee", filters={"organization": organization, "deletion_mark": 0}, pluck="name", ignore_permissions=True
    )
    allowed = []
    for name in names:
        state = state_on(name, date)
        if state is None or state["is_working"]:
            allowed.append(name)
    return {"name": ("in", allowed)}


def visible_fields(doc):
    """organization is shown with several organizations; employee with the payroll subsystem (П4)."""
    from beeone_app.company.settings import is_enabled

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
