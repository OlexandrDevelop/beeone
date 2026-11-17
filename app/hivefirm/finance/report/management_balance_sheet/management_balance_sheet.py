"""FIN-003 report structure of the management balance sheet.

Calculation (FIN-301...FIN-305) and parameter checks (FIN-300) belong to the
behavior tasks; this module defines the filter, column and variant contract
and returns an empty data set.
"""

from copy import deepcopy

import frappe
from frappe.utils import getdate, today

AMOUNT_IN = ["Валюта обліку", "Валюта розрахунків"]
EXPAND_BY = ["Рахунки", "Субконто"]

FILTERS = [
    {"fieldname": "as_of_date", "label": "As of Date", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "compare_date", "label": "Compare with Date", "fieldtype": "Date"},
    {
        "fieldname": "amount_in",
        "label": "Show in",
        "fieldtype": "Select",
        "options": "\n".join(AMOUNT_IN),
        "default": AMOUNT_IN[0],
        "reqd": 1,
    },
    {
        "fieldname": "expand_by",
        "label": "Expand by",
        "fieldtype": "Select",
        "options": "\n".join(EXPAND_BY),
        "default": EXPAND_BY[0],
        "reqd": 1,
    },
    {"fieldname": "include_current_result", "label": "Include Current Result", "fieldtype": "Check", "default": 1},
]

VARIANTS = [
    {"name": "Скорочений", "grouping": ["section", "account_group"], "filters": {}},
    {
        "name": "Детальний",
        "grouping": ["section", "account", "subconto"],
        "filters": {"expand_by": "Субконто"},
    },
    {"name": "У динаміці", "grouping": ["section", "account_group", "month"], "filters": {}},
]


def get_filters():
    """Return an independent copy of the filter definitions with today's default date."""
    filters = deepcopy(FILTERS)
    filters[0]["default"] = today()
    return filters


def get_variants():
    """Return an independent copy of the report variants."""
    return deepcopy(VARIANTS)


def get_columns(filters=None):
    filters = filters or {}
    columns = [
        {"fieldname": "label", "label": "Item", "fieldtype": "Data", "width": 300},
        {"fieldname": "balance", "label": "Amount at Date", "fieldtype": "Float", "precision": 2, "width": 140},
    ]
    if filters.get("compare_date"):
        columns.append(
            {
                "fieldname": "balance_compare",
                "label": "Amount at Compare Date",
                "fieldtype": "Float",
                "precision": 2,
                "width": 140,
            }
        )
        columns.append({"fieldname": "change", "label": "Change", "fieldtype": "Float", "precision": 2, "width": 140})
    columns.append({"fieldname": "share", "label": "Share", "fieldtype": "Percent", "precision": 1, "width": 90})
    columns.append({"fieldname": "quantity", "label": "Quantity", "fieldtype": "Float", "precision": 3, "width": 110})
    return columns


def execute(filters=None):
    filters = frappe._dict(filters or {})
    filters.setdefault("as_of_date", today())
    filters.setdefault("amount_in", AMOUNT_IN[0])
    filters.setdefault("expand_by", EXPAND_BY[0])
    filters.setdefault("include_current_result", 1)
    if filters.get("compare_date") and getdate(filters.compare_date) >= getdate(filters.as_of_date):
        filters.compare_date = None
    return get_columns(filters), []
