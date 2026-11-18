"""VZR-010 report structure: Receivables Aging (1C: «Аналіз заборгованості за термінами боргу»).

Defines the filter and column contract and validates the filters; the
aggregation over the Customer Settlements register (FIFO distribution of the
debt into overdue intervals, advance, grouping counterparty -> contract ->
document) belongs to the behavior tasks.
"""

from copy import deepcopy

import frappe
from frappe import _
from frappe.utils import getdate, today

DEFAULT_INTERVALS = "0,30,60,90"

FILTERS = [
    {"fieldname": "as_of_date", "label": "As of Date", "fieldtype": "Date", "reqd": 1, "default": "Today"},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "contract", "label": "Contract", "fieldtype": "Link", "options": "Counterparty Contract"},
    {"fieldname": "counterparty_group", "label": "Counterparty Group", "fieldtype": "Link", "options": "Counterparty"},
    {"fieldname": "responsible", "label": "Responsible", "fieldtype": "Link", "options": "Employee"},
    {
        "fieldname": "aging_basis",
        "label": "Aging Basis",
        "fieldtype": "Select",
        "options": "Due Date\nDocument Date",
        "default": "Due Date",
        "reqd": 1,
    },
    {
        "fieldname": "intervals",
        "label": "Intervals (days)",
        "fieldtype": "Data",
        "default": DEFAULT_INTERVALS,
        "reqd": 1,
    },
    {
        "fieldname": "amount_in",
        "label": "Show In",
        "fieldtype": "Select",
        "options": "Settlement Currency\nAccounting Currency",
        "default": "Accounting Currency",
        "reqd": 1,
    },
    {"fieldname": "only_overdue", "label": "Only Overdue", "fieldtype": "Check", "default": "0"},
]

COLUMNS = [
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "width": 220, "options": "Counterparty"},
    {"fieldname": "contract", "label": "Contract", "fieldtype": "Link", "width": 180, "options": "Counterparty Contract"},
    {"fieldname": "total", "label": "Total Debt", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "not_due", "label": "Not Due", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "advance", "label": "Advance", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "max_overdue_days", "label": "Max Overdue Days", "fieldtype": "Int", "width": 110},
    {"fieldname": "is_overdue", "label": "Overdue", "fieldtype": "Check", "width": 90},
]


def parse_intervals(value):
    """Parse «0,30,60,90» into a strictly increasing list of non-negative ints."""
    try:
        points = [int(p.strip()) for p in str(value or DEFAULT_INTERVALS).split(",")]
    except ValueError:
        frappe.throw(_("Intervals must be increasing"))
    if any(p < 0 for p in points) or any(b <= a for a, b in zip(points, points[1:])):
        frappe.throw(_("Intervals must be increasing"))
    return points


def bucket_label(points, index):
    """Label of the overdue interval ``index`` (the last one is open-ended)."""
    if index == len(points) - 1:
        return ">%d" % points[index]
    return "%d-%d" % (points[index] + 1, points[index + 1])


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def validate_filters(filters):
    """Server-side check of the filters: date required and not in the future, valid intervals."""
    filters = filters or {}
    as_of = filters.get("as_of_date")
    if not as_of:
        frappe.throw(_("As of Date is required"))
    if getdate(as_of) > getdate(today()):
        frappe.throw(_("As of Date cannot be in the future"))
    parse_intervals(filters.get("intervals"))


def get_columns(filters=None):
    """Return the column contract; the interval columns follow ``intervals``."""
    columns = deepcopy(COLUMNS)
    points = parse_intervals((filters or {}).get("intervals"))
    buckets = [
        {
            "fieldname": "bucket_%d" % (i + 1),
            "label": bucket_label(points, i),
            "fieldtype": "Currency",
            "width": 120,
            "precision": 2,
        }
        for i in range(len(points))
    ]
    index = next(i for i, c in enumerate(columns) if c["fieldname"] == "advance")
    return columns[:index] + buckets + columns[index:]


def execute(filters=None):
    """Validate the filters and return the column contract; rows come from the behavior tasks."""
    validate_filters(filters)
    return get_columns(filters), []
