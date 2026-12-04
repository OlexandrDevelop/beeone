# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-238: parameter behaviour of the «Ledger Account Turnover» (docs/бухоблік/звіт-обороти-рахунку.md)."""

import frappe
from frappe.utils import get_last_day, getdate

from beeone_app.ledger.report.ledger_account_turnover.ledger_account_turnover import check_access


@frappe.whitelist()
def on_filter_change(filters=None, name=None):
    """Filters after the user changed ``name``: a start date later than the end moves the end to the last day of its month."""
    check_access()
    filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
    filters = dict(filters)
    if name == "date_from" and filters.get("date_from") and filters.get("date_to"):
        if getdate(filters["date_from"]) > getdate(filters["date_to"]):
            filters["date_to"] = str(get_last_day(filters["date_from"]))
    return filters
