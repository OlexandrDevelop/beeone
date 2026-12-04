# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-047: Ledger Account Mapping list tabs by purpose (docs/бухоблік/рахунки-обліку.md)."""

import frappe

from beeone_app.ledger.enums import ACCOUNT_PURPOSE

DOCTYPE = "Ledger Account Mapping"

# Order of the list columns (BUH-047).
LIST_COLUMNS = (
    "account_purpose",
    "organization",
    "object",
    "warehouse",
    "account",
    "currency_account",
    "expense_element",
)


@frappe.whitelist()
def mapping_tabs():
    """Eight tabs in the ACCOUNT_PURPOSE order: value, Ukrainian name, number of records."""
    counts = dict(
        frappe.db.sql(
            "select account_purpose, count(*) from `tabLedger Account Mapping` group by account_purpose"
        )
    )
    return [
        {"purpose": value, "label": title, "count": int(counts.get(value) or 0)}
        for value, title in ACCOUNT_PURPOSE
    ]
