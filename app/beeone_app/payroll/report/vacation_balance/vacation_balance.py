# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Залишки відпусток» (T-2560): the annual vacation days of the employees on a date.

Source of truth: docs/зарплата/залишки-відпусток.md.
"""

import frappe
from frappe import _
from frappe.utils import getdate, today

from beeone_app.payroll.vacation_balance import balance


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.organization:
        frappe.throw(_("Не заповнено параметр звіту: Організація"))
    return columns(), data(filters)


def columns():
    return [
        {"fieldname": "employee", "label": _("Employee"), "fieldtype": "Link", "options": "Employee", "width": 220},
        {"fieldname": "employee_number", "label": _("Employee Number"), "fieldtype": "Data", "width": 100},
        {"fieldname": "department", "label": _("Department"), "fieldtype": "Link", "options": "Business Unit", "width": 160},
        {"fieldname": "position", "label": _("Position"), "fieldtype": "Link", "options": "Position", "width": 160},
        {"fieldname": "days_per_year", "label": _("Annual Vacation Days"), "fieldtype": "Int", "width": 110},
        {"fieldname": "earned", "label": _("Earned"), "fieldtype": "Float", "precision": 2, "width": 100},
        {"fieldname": "used", "label": _("Used"), "fieldtype": "Float", "precision": 2, "width": 100},
        {"fieldname": "compensated", "label": _("Compensated"), "fieldtype": "Float", "precision": 2, "width": 110},
        {"fieldname": "balance", "label": _("Balance"), "fieldtype": "Float", "precision": 2, "width": 100},
    ]


def data(filters):
    from beeone_app.payroll.employee_history import state_on

    on_date = getdate(filters.date or today())
    conditions = {"organization": filters.organization, "deletion_mark": 0}
    if filters.employee:
        conditions["name"] = filters.employee
    rows = []
    for emp in frappe.get_list("Employee", filters=conditions, fields=["name", "employee_number", "title"], order_by="title"):
        state = state_on(emp.name, on_date)
        if not state:
            continue
        if int(filters.get("working_only") or 0) and not state["is_working"]:
            continue
        if filters.department and state.get("department") != filters.department:
            continue
        values = balance(emp.name, on_date)
        rows.append({"employee": emp.name, "employee_number": emp.employee_number, "department": state.get("department"),
                     "position": state.get("position"), **values})
    return rows
