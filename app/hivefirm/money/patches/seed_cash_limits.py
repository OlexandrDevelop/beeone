# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Patch to seed the cash settlement limits (НБУ resolution № 210 of 06.06.2013): idempotent."""

import frappe

LIMITS = (
    ("2026-01-01", "business", 10000.00),
    ("2026-01-01", "individual", 50000.00),
)


def ensure_cash_limits():
    for period_start, counterparty_type, limit_amount in LIMITS:
        if frappe.db.exists("Cash Limit", f"{counterparty_type}-{period_start}"):
            continue
        frappe.get_doc(
            {
                "doctype": "Cash Limit",
                "period_start": period_start,
                "counterparty_type": counterparty_type,
                "limit_amount": limit_amount,
            }
        ).insert(ignore_permissions=True)


def execute():
    ensure_cash_limits()
