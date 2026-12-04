# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Accrual list: columns, month filter and the submit right (ZAR-075).

Source of truth: docs/зарплата/нарахування-зарплати.md, «Форми» and «Права».
Amount columns are in permission level 1/2 fields, so Frappe hides them without «Бачити зарплату».
Row-level security by organization and department is the standard user permission of the Link fields.
"""

import frappe

DOCTYPE = "Payroll Accrual"
POST_RIGHT = "Проведення нарахування зарплати"
LIST_FIELDS = [
    "name",
    "posting_date",
    "pay_period",
    "department",
    "total_accrued",
    "total_withheld",
    "total_net",
    "total_ssc",
    "docstatus",
]
SORT = "posting_date desc, posting_time desc, creation desc"
POST_PERMISSIONS = ("submit", "cancel")


def month_label(value) -> str:
    """Pay period as «мм.рррр»."""
    return frappe.utils.getdate(value).strftime("%m.%Y") if value else ""


@frappe.whitelist()
def get_list_settings():
    return {"fields": LIST_FIELDS, "order_by": SORT}


def has_post_right(user=None) -> bool:
    from beeone_app.payroll.doctype.employee.employee_form import has_right

    return has_right(POST_RIGHT, user)


def has_permission(doc, ptype=None, user=None, **kwargs):
    """Posting and cancelling need the right «Проведення нарахування зарплати»; other rights follow the roles."""
    if ptype in POST_PERMISSIONS and not has_post_right(user):
        return False
    return True
