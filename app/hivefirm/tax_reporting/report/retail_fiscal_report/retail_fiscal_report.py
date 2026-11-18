"""ZVT-019 Retail Fiscal Report structure.

Row selection, grouping (POS Register -> Day -> Shift), totals and the
reconciliation formulas belong to the behavior tasks; this module defines the
shared filter and column contract of docs/звітність/звіт-рро.md only.
"""

from copy import deepcopy

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "date_from", "label": "Date From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "date_to", "label": "Date To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "pos_register", "label": "POS Register", "fieldtype": "Link",
     "options": "POS Register"},
    {"fieldname": "only_differences", "label": "Show Differences Only", "fieldtype": "Check",
     "default": 0},
]

COLUMNS = [
    {"fieldname": "z_report_no", "label": "Z Report No", "fieldtype": "Data", "width": 120},
    {"fieldname": "z_sell_cash", "label": "Sold In Cash (Z)", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "z_sell_card", "label": "Sold By Card (Z)", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "z_returns", "label": "Returned (Z)", "fieldtype": "Currency",
     "precision": "2", "width": 120},
    {"fieldname": "sell_receipts", "label": "Sold By Receipts", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "return_receipts", "label": "Returned By Receipts", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "z_difference", "label": "Z / Receipts Difference", "fieldtype": "Currency",
     "precision": "2", "width": 140},
    {"fieldname": "offline_pending", "label": "Offline Receipts Not Sent", "fieldtype": "Int",
     "width": 130},
    {"fieldname": "service_in", "label": "Cash Deposit", "fieldtype": "Currency",
     "precision": "2", "width": 120},
    {"fieldname": "service_out", "label": "Cash Collection", "fieldtype": "Currency",
     "precision": "2", "width": 120},
    {"fieldname": "book_income", "label": "In Income Book", "fieldtype": "Currency",
     "precision": "2", "width": 130},
    {"fieldname": "summary_invoice_base", "label": "In Summary Tax Invoice",
     "fieldtype": "Currency", "precision": "2", "width": 140},
    {"fieldname": "book_difference", "label": "Book / Z Difference", "fieldtype": "Currency",
     "precision": "2", "width": 140},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)
