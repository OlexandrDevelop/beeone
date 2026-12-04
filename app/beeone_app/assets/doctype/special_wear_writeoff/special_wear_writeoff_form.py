# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Special Wear Writeoff: «При створенні», «При зміні», choices and the command «Заповнити залишками» (MAI-071).

Source of truth: docs/майно/списання-спецодягу.md (section «Поведінка полів»).
The holder and rows behave as in the return (special_wear_return_form.py, shared handlers).
The checks on save and posting are in special_wear_writeoff.py.
"""

import frappe

from beeone_app.assets.doctype.special_wear_return import special_wear_return_form as ret
from beeone_app.core.choice import choice
from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Special Wear Writeoff"
DEFAULT_BUSINESS_LINE = "Основна діяльність"


# ---------------------------------------------------------------- on create


@on_create(DOCTYPE)
def on_create_special_wear_writeoff(doc):
    ret._set(doc, "posting_date", frappe.utils.nowdate())
    ret._set(doc, "posting_time", frappe.utils.nowtime())
    if not ret._get(doc, "organization"):
        ret._set(doc, "organization", ret._user_organization())
    ret._set(doc, "reason", None)
    ret._set(
        doc,
        "business_line",
        frappe.db.get_value("Business Line", {"title": DEFAULT_BUSINESS_LINE, "deletion_mark": 0}, "name"),
    )


# ---------------------------------------------------------------- on change


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    employee, department = ret._get(doc, "employee"), ret._get(doc, "department")
    if employee and employee not in ret._holders(doc, "employee"):
        ret._set(doc, "employee", None)
    if department and department not in ret._holders(doc, "department"):
        ret._set(doc, "department", None)


@on_change(DOCTYPE, "employee")
def on_change_employee(doc, row=None):
    if ret._get(doc, "employee"):
        ret._set(doc, "department", None)


@on_change(DOCTYPE, "department")
def on_change_department(doc, row=None):
    if ret._get(doc, "department"):
        ret._set(doc, "employee", None)


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "employee")
def employee_choice(doc, row=None):
    return ret.employee_choice(doc, row)


@choice(DOCTYPE, "department")
def department_choice(doc, row=None):
    return ret.department_choice(doc, row)


@choice(DOCTYPE, "business_line")
def business_line_choice(doc, row=None):
    return {"deletion_mark": 0}


@choice(DOCTYPE, "items.item")
def item_choice(doc, row=None):
    return ret.item_choice(doc, row)


# ---------------------------------------------------------------- command


@frappe.whitelist()
def fill_balances(doc):
    """«Заповнити залишками»: a row for each item of the holder with its quantity in use."""
    return ret.fill_balances(doc)
