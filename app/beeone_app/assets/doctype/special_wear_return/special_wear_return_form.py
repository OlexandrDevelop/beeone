# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Special Wear Return: «При створенні», «При зміні», choices and the command «Заповнити залишками» (MAI-042).

Source of truth: docs/майно/повернення-спецодягу.md (section «Поведінка полів»).
The checks on save and posting are in special_wear_return.py.
"""

import frappe
from frappe import _
from frappe.utils import flt

from beeone_app.assets import special_wear
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Special Wear Return"
TABLE = "items"
WAREHOUSE_TYPES = ["warehouse", "retail_store"]


def _get(doc, key, default=None):
    value = doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)
    return default if value is None else value


def _set(doc, key, value):
    if hasattr(doc, "set"):
        doc.set(key, value)
    else:
        setattr(doc, key, value)


def _user_organization():
    organization = frappe.db.get_value("User Default", {"user": frappe.session.user}, "organization")
    if organization:
        return organization
    from beeone_app.company.settings import single_value

    return single_value("organization")


def _main_warehouse():
    from beeone_app.company.settings import single_value

    return single_value("warehouse")


def _has_field(doctype, fieldname):
    return frappe.get_meta(doctype).has_field(fieldname)


def _warehouse_fits(warehouse, organization):
    if not (warehouse and organization and _has_field("Business Unit", "organization")):
        return True
    owner = frappe.db.get_value("Business Unit", warehouse, "organization")
    return not owner or owner == organization


def _positive_balances(doc, group_by, **extra):
    """Register balances of the organization on the date of the document, only rows with a positive quantity."""
    filters = {k: v for k, v in extra.items() if v}
    if _get(doc, "organization"):
        filters["organization"] = doc.organization
    rows = special_wear.balances(at=_get(doc, "posting_date"), filters=filters, group_by=group_by)
    return [row for row in rows if flt(row.get("quantity"), 3) > 0]


def _holders(doc, field):
    """Employees (or departments, without an employee) that have special wear left in the register."""
    rows = _positive_balances(doc, ["employee", "department"])
    if field == "employee":
        return sorted({r.get("employee") for r in rows if r.get("employee")})
    return sorted({r.get("department") for r in rows if not r.get("employee") and r.get("department")})


def _holder_rows(doc):
    """Balances of the chosen holder by item (an employee wins over a department)."""
    employee, department = _get(doc, "employee"), _get(doc, "department")
    if not (employee or department):
        return []
    rows = _positive_balances(doc, ["employee", "department", "item"], employee=employee)
    if employee:
        return rows
    return [r for r in rows if not r.get("employee") and r.get("department") == department]


# ---------------------------------------------------------------- on create


@on_create(DOCTYPE)
def on_create_special_wear_return(doc):
    _set(doc, "posting_date", frappe.utils.nowdate())
    _set(doc, "posting_time", frappe.utils.nowtime())
    if not _get(doc, "organization"):
        _set(doc, "organization", _user_organization())
    if not _get(doc, "warehouse"):
        _set(doc, "warehouse", _main_warehouse())


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    if not _warehouse_fits(_get(doc, "warehouse"), _get(doc, "organization")):
        _set(doc, "warehouse", None)
    employee, department = _get(doc, "employee"), _get(doc, "department")
    if employee and employee not in _holders(doc, "employee"):
        _set(doc, "employee", None)
    if department and department not in _holders(doc, "department"):
        _set(doc, "department", None)


@on_change(DOCTYPE, "employee")
def on_change_employee(doc, row=None):
    if _get(doc, "employee"):
        _set(doc, "department", None)


@on_change(DOCTYPE, "department")
def on_change_department(doc, row=None):
    if _get(doc, "department"):
        _set(doc, "employee", None)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "warehouse")
def warehouse_choice(doc, row=None):
    filters = {"unit_type": ["in", WAREHOUSE_TYPES], "is_group": 0, "deletion_mark": 0}
    if _get(doc, "organization") and _has_field("Business Unit", "organization"):
        filters["organization"] = doc.organization
    return filters


@choice(DOCTYPE, "employee")
def employee_choice(doc, row=None):
    return {"name": ["in", _holders(doc, "employee") or [""]]}


@choice(DOCTYPE, "department")
def department_choice(doc, row=None):
    return {"name": ["in", _holders(doc, "department") or [""]]}


@choice(DOCTYPE, "items.item")
def item_choice(doc, row=None):
    items = {r.get("item") for r in _holder_rows(doc)}
    return {"is_group": 0, "name": ["in", list(items) or [""]]}


# ---------------------------------------------------------------- command


def _document(doc):
    if isinstance(doc, str):
        doc = frappe.parse_json(doc)
    if isinstance(doc, dict):
        doc = frappe.get_doc(doc)
    return doc


@frappe.whitelist()
def fill_balances(doc):
    """«Заповнити залишками»: a row for each item of the holder with its quantity in use."""
    doc = _document(doc)
    if not (_get(doc, "employee") or _get(doc, "department")):
        frappe.throw(_("Вкажіть працівника або підрозділ"), frappe.ValidationError)
    quantities = {}
    for row in _holder_rows(doc):
        quantities[row.get("item")] = quantities.get(row.get("item"), 0.0) + flt(row.get("quantity"), 3)
    doc.set(TABLE, [])
    for item, quantity in quantities.items():
        doc.append(TABLE, {"item": item, "quantity": quantity})
    return doc.as_dict()
