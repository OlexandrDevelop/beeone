"""ZVT-017 Income Book report structure.

Row selection, running totals and the quarter/year subtotals belong to the
behavior tasks; this module defines the shared filter and column contract of
docs/звітність/книга-обліку-доходів.md only.
"""

from copy import deepcopy

QUARTERS = "\n1\n2\n3\n4"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "quarter", "label": "Quarter", "fieldtype": "Select", "options": QUARTERS},
    {"fieldname": "show_non_income", "label": "Show Non-Income Entries", "fieldtype": "Check",
     "default": 0},
]

COLUMNS = [
    {"fieldname": "line_no", "label": "Entry No", "fieldtype": "Int", "width": 90},
    {"fieldname": "entry_date", "label": "Entry Date", "fieldtype": "Date", "width": 110},
    {"fieldname": "amount", "label": "Income", "fieldtype": "Currency", "precision": "2",
     "width": 130},
    {"fieldname": "vat_amount", "label": "Including VAT", "fieldtype": "Currency",
     "precision": "2", "width": 120},
    {"fieldname": "source_document", "label": "Document", "fieldtype": "Data", "width": 180},
    {"fieldname": "description", "label": "Description / Counterparty", "fieldtype": "Data",
     "width": 260},
    {"fieldname": "cumulative", "label": "Cumulative Income From Year Start",
     "fieldtype": "Currency", "precision": "2", "width": 160},
    {"fieldname": "period_total", "label": "Quarter / Year Total", "fieldtype": "Currency",
     "precision": "2", "width": 150},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)
