# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-241: parameter behaviour of the «General Ledger» (Головна книга).

Source of truth: docs/бухоблік/звіт-головна-книга.md, "Параметри і відбори".
"""

import json

import frappe
from frappe.utils import get_last_day, getdate


@frappe.whitelist()
def on_filter_change(filters=None, name=None):
    """Filters after the user changed ``name``: a start date later than the end moves the end to the last day of the start month."""
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = dict(filters or {})
    if name == "date_from" and filters.get("date_from") and filters.get("date_to"):
        if getdate(filters["date_from"]) > getdate(filters["date_to"]):
            filters["date_to"] = str(get_last_day(filters["date_from"]))
    return filters
