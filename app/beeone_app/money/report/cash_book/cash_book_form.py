# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""GRO-350: parameter behaviour of the «Cash Book» (Касова книга).

Source of truth: docs/гроші/звіт-касова-книга.md, "Параметри і відбори".
"""

import json

import frappe

from beeone_app.money.report.cash_book.cash_book import (
    cash_box_choices,
    currency_choices,
    default_first_sheet,
    main_cash_box,
)


@frappe.whitelist()
def on_filter_change(filters=None, name=None):
    """Filters after the user changed ``name``.

    A new organization clears the cash box of another organization (the main cash box of the new one is proposed);
    a new cash box sets the currency to the currency of the box; the first sheet follows the period start,
    the cash box and the currency.
    """
    if isinstance(filters, str):
        filters = json.loads(filters or "{}")
    filters = dict(filters or {})
    if name == "organization":
        if filters.get("cash_box") not in cash_box_choices(filters.get("organization")):
            filters["cash_box"] = main_cash_box(filters.get("organization"))
            name = "cash_box"
    if name == "cash_box":
        currencies = currency_choices(filters.get("cash_box"))
        filters["currency"] = currencies[0] if currencies else None
    if name in ("organization", "cash_box", "currency", "date_from") and filters.get("date_from"):
        filters["first_sheet"] = default_first_sheet(
            filters["date_from"], filters.get("organization"), filters.get("cash_box"), filters.get("currency")
        )
    return filters
