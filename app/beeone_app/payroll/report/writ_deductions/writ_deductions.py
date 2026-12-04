"""Deductions by writ and remaining total debt at the period end."""

import frappe
from frappe import _
from frappe.utils import getdate

from beeone_app.payroll.writs import WRIT, d, posted_rows, remaining


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not all(filters.get(f) for f in ("organization", "from_date", "to_date")):
        frappe.throw(_("Вкажіть організацію і період"))
    if getdate(filters.from_date) > getdate(filters.to_date):
        frappe.throw(_("Кінець строку раніше початку"))
    frappe.has_permission(WRIT, "read", throw=True)
    columns = [
        {
            "fieldname": "writ",
            "label": _("Writ of Execution"),
            "fieldtype": "Link",
            "options": WRIT,
            "width": 180,
        },
        {
            "fieldname": "employee",
            "label": _("Employee"),
            "fieldtype": "Link",
            "options": "Employee",
            "width": 180,
        },
        {
            "fieldname": "payee",
            "label": _("Payee"),
            "fieldtype": "Link",
            "options": "Counterparty",
            "width": 180,
        },
        {
            "fieldname": "withheld",
            "label": _("Withheld"),
            "fieldtype": "Currency",
            "width": 140,
        },
        {
            "fieldname": "remaining",
            "label": _("Remaining Debt"),
            "fieldtype": "Currency",
            "width": 140,
        },
    ]
    rows = posted_rows(filters.organization)
    data = []
    for writ in frappe.get_list(
        WRIT,
        filters={"organization": filters.organization},
        fields=["*"],
        limit_page_length=0,
    ):
        amount = sum(
            (
                d(r.amount)
                for r in rows
                if r.writ_of_execution == writ.name
                and getdate(filters.from_date)
                <= getdate(r.pay_period)
                <= getdate(filters.to_date)
            ),
            d(0),
        )
        data.append(
            {
                "writ": writ.name,
                "employee": writ.employee,
                "payee": writ.payee,
                "withheld": amount,
                "remaining": remaining(writ, filters.to_date),
            }
        )
    return columns, data
