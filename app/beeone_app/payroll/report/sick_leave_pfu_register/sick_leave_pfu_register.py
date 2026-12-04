# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""«Реєстр заяв-розрахунків ПФУ» (T-2576): the posted sick leaves of the organization by the date of the start, the
days and the amount of the Pension Fund, the state of the claim, the dates of filing and payment; the total amount.

Source of truth: docs/зарплата/лікарняний.md, «Заява-розрахунок ПФУ».
"""

import frappe
from frappe import _
from frappe.utils import flt


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.organization:
        frappe.throw(_("Не заповнено параметр звіту: Організація"))
    rows = data(filters)
    return columns(), rows, None, None, summary(rows)


def columns():
    return [
        {"fieldname": "name", "label": _("Sick Leave"), "fieldtype": "Link", "options": "Sick Leave", "width": 130},
        {"fieldname": "employee", "label": _("Employee"), "fieldtype": "Link", "options": "Employee", "width": 220},
        {"fieldname": "certificate_number", "label": _("Certificate Number"), "fieldtype": "Data", "width": 160},
        {"fieldname": "date_from", "label": _("Date From"), "fieldtype": "Date", "width": 100},
        {"fieldname": "date_to", "label": _("Date To"), "fieldtype": "Date", "width": 100},
        {"fieldname": "fund_days", "label": _("Fund Days"), "fieldtype": "Int", "width": 90},
        {"fieldname": "fund_amount", "label": _("Fund Amount"), "fieldtype": "Currency", "width": 120},
        {"fieldname": "pfu_status", "label": _("PFU Claim Status"), "fieldtype": "Data", "width": 120},
        {"fieldname": "pfu_filed_on", "label": _("PFU Filed On"), "fieldtype": "Date", "width": 100},
        {"fieldname": "pfu_paid_on", "label": _("PFU Paid On"), "fieldtype": "Date", "width": 100},
    ]


def data(filters):
    conditions = {"organization": filters.organization, "docstatus": 1}
    if filters.date_from and filters.date_to:
        conditions["date_from"] = ["between", [filters.date_from, filters.date_to]]
    elif filters.date_from:
        conditions["date_from"] = [">=", filters.date_from]
    elif filters.date_to:
        conditions["date_from"] = ["<=", filters.date_to]
    if filters.pfu_status:
        conditions["pfu_status"] = filters.pfu_status
    rows = frappe.get_list(
        "Sick Leave",
        filters=conditions,
        fields=["name", "employee", "certificate_number", "date_from", "date_to", "fund_days", "fund_amount", "pfu_status",
                "pfu_filed_on", "pfu_paid_on"],
        order_by="date_from, name",
    )
    for row in rows:
        row.pfu_status = _(row.pfu_status, context="Sick Leave") if row.pfu_status else ""
    return rows


def summary(rows):
    return [
        {"label": _("Fund Days"), "value": sum(r.fund_days or 0 for r in rows), "datatype": "Int"},
        {"label": _("Fund Amount"), "value": round(sum(flt(r.fund_amount) for r in rows), 2), "datatype": "Currency"},
    ]
