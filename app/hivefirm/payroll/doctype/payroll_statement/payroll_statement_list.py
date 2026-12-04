# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Payroll Statement list: columns, state indicators, month label (ZAR-086).

Source of truth: docs/зарплата/платіжна-відомість.md, «Форми» and «Права».
Permissions (roles, «Бачити зарплату» on the amounts, RLS by organization) are set in the DocType and the platform.
"""

import frappe
from frappe import _
from frappe.utils import getdate

DOCTYPE = "Payroll Statement"
LIST_FIELDS = ["name", "posting_date", "pay_period", "payout_method", "total_amount", "paid_amount", "state"]
SORT = "posting_date desc, creation desc"
STATE_INDICATORS = {
    "draft": ("Чернетка", "gray"),
    "approved": ("Затверджена", "blue"),
    "partially_paid": ("Виплачена частково", "yellow"),
    "paid": ("Виплачена", "green"),
}


def month_label(value) -> str:
    """Pay period as «мм.рррр»."""
    return getdate(value).strftime("%m.%Y") if value else ""


@frappe.whitelist()
def get_list_settings():
    return {
        "fields": LIST_FIELDS,
        "order_by": SORT,
        "indicators": {state: [_(label), color] for state, (label, color) in STATE_INDICATORS.items()},
    }


@frappe.whitelist()
def month_range(month):
    """First and last day of a month given as «мм.рррр» (filter «Місяць»)."""
    from frappe.utils import get_first_day, get_last_day

    mm, yyyy = month.strip().split(".")
    first = get_first_day(f"{int(yyyy):04d}-{int(mm):02d}-01")
    return [str(first), str(get_last_day(first))]
