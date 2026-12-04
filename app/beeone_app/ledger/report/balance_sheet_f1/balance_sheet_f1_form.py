# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-150: parameter behaviour of the «Balance Sheet F1» (Ф1 «Баланс»).

Source of truth: docs/бухоблік/звіт-ф1-баланс.md, "Поведінка параметрів".
"""

import json

import frappe
from frappe.utils import getdate

from beeone_app.ledger.policy import policy_on, policy_visible

CLOSING = "Ledger Period Closing"
MONTHS_UK = [
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
]
WARNING = "Закриття періоду не виконано за: {0}. Рядок 1420 містить незакритий фінансовий результат"


def _filters(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    return dict(filters or {})


@frappe.whitelist()
def on_filter_change(filters=None, name=None):
    """Filters after the user changed ``name``.

    A change of the organization or of the report date takes ``statement_form``
    from the ledger policy of the organization on the report date.
    """
    filters = _filters(filters)
    if (
        name in ("organization", "report_date")
        and filters.get("organization")
        and filters.get("report_date")
        and policy_visible(filters["organization"])
    ):
        policy = policy_on(filters["organization"], filters["report_date"]) or {}
        if policy.get("statement_form"):
            filters["statement_form"] = policy["statement_form"]
    return filters


@frappe.whitelist()
def period_warning(filters=None):
    """Warning about the months of the report year up to the report date without a posted period closing.

    Empty when every month is closed. A cancelled closing does not count.
    """
    filters = _filters(filters)
    if not filters.get("organization") or not filters.get("report_date"):
        return ""
    report_date = getdate(filters["report_date"])
    closed = {
        getdate(period).month
        for period in frappe.get_all(
            CLOSING,
            filters={
                "organization": filters["organization"],
                "docstatus": 1,
                "period": ["between", [f"{report_date.year}-01-01", str(report_date)]],
            },
            pluck="period",
        )
    }
    unclosed = [f"{MONTHS_UK[m - 1]} {report_date.year}" for m in range(1, report_date.month + 1) if m not in closed]
    return WARNING.format(", ".join(unclosed)) if unclosed else ""
