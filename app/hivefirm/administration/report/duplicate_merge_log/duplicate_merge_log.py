# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Report «Журнал заміни дублів»: the records of the duplicate replacement in the Activity Log
(hivefirm.administration.audit; docs/адміністрування/заміна-дублів-контрагентів.md)."""

import frappe
from frappe import _
from frappe.utils import add_days, getdate

SUBJECT = "Заміна дублів контрагентів%"


def execute(filters=None):
    filters = frappe._dict(filters or {})
    conditions = {"subject": ["like", SUBJECT]}
    if filters.period_from:
        conditions["communication_date"] = [">=", getdate(filters.period_from)]
    if filters.period_to:
        conditions["communication_date"] = ["<", add_days(getdate(filters.period_to), 1)]
    if filters.period_from and filters.period_to:
        conditions["communication_date"] = ["between", [getdate(filters.period_from), add_days(getdate(filters.period_to), 1)]]
    columns = [
        {"fieldname": "communication_date", "label": _("Date and Time"), "fieldtype": "Datetime", "width": 170},
        {"fieldname": "user", "label": _("User"), "fieldtype": "Link", "options": "User", "width": 180},
        {"fieldname": "subject", "label": _("Subject"), "fieldtype": "Data", "width": 280},
        {"fieldname": "status", "label": _("Status"), "fieldtype": "Data", "width": 100},
        {"fieldname": "content", "label": _("Content"), "fieldtype": "Text", "width": 400},
    ]
    rows = frappe.get_all(
        "Activity Log",
        filters=conditions,
        fields=["communication_date", "user", "subject", "status", "content"],
        order_by="communication_date desc, creation desc",
        limit_page_length=500,
    )
    return columns, rows
