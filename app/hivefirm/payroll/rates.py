# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Choice of the rate of an Earning Deduction Kind for a calculation month (ZAR-032)."""

import calendar
from datetime import date
from decimal import Decimal

import frappe
from frappe import _


def _decimal(value):
    return None if value is None else Decimal(str(value))


def rate_for_month(kind, year, month):
    """Rate row with the latest valid_from not after the last day of the month."""
    last_day = date(year, month, calendar.monthrange(year, month)[1])
    rows = frappe.get_all(
        "Earning Deduction Rate",
        filters={"parent": kind, "parenttype": "Earning Deduction Kind", "valid_from": ("<=", last_day)},
        fields=["valid_from", "rate_percent", "min_base", "max_base"],
        order_by="valid_from desc",
        limit=1,
    )
    if not rows:
        title = frappe.db.get_value("Earning Deduction Kind", kind, "title") or kind
        frappe.throw(_("Для виду „{0}“ немає ставки на {1}").format(title, f"{month:02d}.{year}"))
    row = rows[0]
    return {
        "rate": _decimal(row.rate_percent) or Decimal(0),
        "min_base": _decimal(row.min_base) or None,
        "max_base": _decimal(row.max_base) or None,
        "valid_from": row.valid_from,
    }
