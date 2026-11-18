# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-138: parameter behaviour of the «Ledger Trial Balance» (ОСВ).

Source of truth: docs/бухоблік/звіт-осв.md, "Параметри і відбори › Поведінка параметрів".
"""

import json

import frappe
from frappe.utils import add_days, add_months, get_first_day, get_last_day, getdate, today


def _filters(filters):
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    return dict(filters or {})


@frappe.whitelist()
def on_filter_change(filters=None, name=None):
    """Filters after the user changed ``name``.

    A start date later than the end date moves the end to the last day of the
    start month. Other parameters (including the detail level) are untouched.
    """
    filters = _filters(filters)
    if name == "date_from" and filters.get("date_from") and filters.get("date_to"):
        if getdate(filters["date_from"]) > getdate(filters["date_to"]):
            filters["date_to"] = str(get_last_day(filters["date_from"]))
    return filters


@frappe.whitelist()
def period_preset(preset, on_date=None):
    """Both dates of a quick period choice: month, quarter, year, year_to_date."""
    day = getdate(on_date or today())
    if preset == "month":
        return {"date_from": str(get_first_day(day)), "date_to": str(get_last_day(day))}
    if preset == "quarter":
        start = day.replace(month=(day.month - 1) // 3 * 3 + 1, day=1)
        return {"date_from": str(start), "date_to": str(add_days(add_months(start, 3), -1))}
    if preset == "year":
        return {"date_from": f"{day.year}-01-01", "date_to": f"{day.year}-12-31"}
    if preset == "year_to_date":
        return {"date_from": f"{day.year}-01-01", "date_to": str(day)}
    frappe.throw(frappe._("Unknown period preset: {0}").format(preset))
