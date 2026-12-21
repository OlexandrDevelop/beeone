# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Field behaviour of the Special Wear Issue form (MAI-038, FND-004).

Source of truth: docs/майно/передача-спецодягу-в-експлуатацію.md, «Поведінка полів». The checks on save and posting are
in special_wear_issue.py.
"""

import frappe

from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Special Wear Issue"
DEFAULT_ITEM_ID = "workwear"
DEFAULT_BUSINESS_LINE = "Основна діяльність"


def _get(doc, key, default=None):
    value = doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)
    return default if value is None else value


def _set(doc, key, value):
    if hasattr(doc, "set") and callable(doc.set):
        doc.set(key, value)
    else:
        setattr(doc, key, value)


def _has(doctype, fieldname):
    return frappe.get_meta(doctype).has_field(fieldname)


def _user_default(field):
    return frappe.db.get_value("User Default", {"user": frappe.session.user}, field)


def _date(doc):
    return str(_get(doc, "posting_date") or frappe.utils.today())[:10]


def _unit_organization(unit):
    if not unit or not _has("Business Unit", "organization"):
        return None
    return frappe.db.get_value("Business Unit", unit, "organization")


def _saving(doc):
    flags = doc.get("flags") if isinstance(doc, dict) else getattr(doc, "flags", None)
    return bool(flags and flags.get("in_save"))


# ---------------------------------------------------------------- creation


def _default_organization():
    from beeone_app.company.doctype.cash_box.cash_box_form import default_organization

    return default_organization()


@on_create(DOCTYPE)
def on_create_special_wear_issue(doc):
    doc.posting_date = frappe.utils.today()
    doc.organization = _default_organization()
    doc.warehouse = _user_default("warehouse")
    doc.recipient_type = "employee"
    doc.writeoff_method = "at_once"
    doc.useful_life_months = 0
    doc.income_expense_item = frappe.db.get_value("Income Expense Item", {"predefined_id": DEFAULT_ITEM_ID}, "name")
    doc.business_line = frappe.db.get_value("Business Line", {"title": DEFAULT_BUSINESS_LINE, "deletion_mark": 0}, "name")


# ---------------------------------------------------------------- header behaviour


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    organization = _get(doc, "organization")
    if _get(doc, "warehouse"):
        owner = _unit_organization(doc.warehouse)
        if owner and owner != organization:
            doc.warehouse = None
    if _get(doc, "department"):
        owner = _unit_organization(doc.department)
        if owner and owner != organization:
            doc.department = None
    if _get(doc, "employee"):
        owner = frappe.db.get_value("Employee", doc.employee, "organization")
        if owner and owner != organization:
            doc.employee = None


@on_change(DOCTYPE, "recipient_type")
def on_change_recipient_type(doc, row=None):
    if _get(doc, "recipient_type") == "department":
        doc.employee = None


@on_change(DOCTYPE, "employee")
def on_change_employee(doc, row=None):
    if not _get(doc, "employee"):
        return
    from beeone_app.payroll import employee_history

    state = employee_history.state_on(doc.employee, _date(doc))
    department = (state or {}).get("department") or frappe.db.get_value("Employee", doc.employee, "department")
    if department:
        doc.department = department


@on_change(DOCTYPE, "writeoff_method")
def on_change_writeoff_method(doc, row=None):
    if _get(doc, "writeoff_method") != "even":
        doc.useful_life_months = 0


@on_change(DOCTYPE, "items.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    item = _get(row, "item")
    if item:
        from beeone_app.products.platform import get_document_uom
        doc_uom = get_document_uom(item)
        row.uom = doc_uom["uom"]
    else:
        row.uom = None
    if not _get(row, "quantity"):
        row.quantity = 1


# ---------------------------------------------------------------- choice


@choice(DOCTYPE, "warehouse")
def warehouse_choice(doc, row=None):
    filters = {"unit_type": "warehouse", "deletion_mark": 0}
    if _has("Business Unit", "organization") and _get(doc, "organization"):
        filters["organization"] = doc.organization
    return {} if _saving(doc) else filters


@choice(DOCTYPE, "department")
def department_choice(doc, row=None):
    filters = {"unit_type": "department", "deletion_mark": 0}
    if _has("Business Unit", "organization") and _get(doc, "organization"):
        filters["organization"] = doc.organization
    return {} if _saving(doc) else filters


@choice(DOCTYPE, "employee")
def employee_choice(doc, row=None):
    if _saving(doc):
        return {}
    filters = {"organization": _get(doc, "organization") or "", "deletion_mark": 0}
    filters["hire_date"] = ["<=", _date(doc)]
    return filters


@choice(DOCTYPE, "income_expense_item")
def income_expense_item_choice(doc, row=None):
    return {} if _saving(doc) else {"item_kind": "expense", "deletion_mark": 0}


@choice(DOCTYPE, "items.item")
def item_choice(doc, row=None):
    return {} if _saving(doc) else {"item_type": "stock", "is_group": 0}
