"""ZVT-018 Income Expense Book report structure.

Data selection from Tax Book Entry, totals by month/quarter/year and the
net income / loss summary belong to the behavior tasks; this module defines
the shared filter and column contract of
docs/звітність/книга-обліку-доходів-і-витрат.md only.
"""

from copy import deepcopy

SECTIONS = "All\nIncome\nExpenses"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "quarter", "label": "Quarter", "fieldtype": "Int"},
    {"fieldname": "section", "label": "Section", "fieldtype": "Select",
     "options": SECTIONS, "default": "All", "reqd": 1},
    {"fieldname": "confirmed_only", "label": "Confirmed Expenses Only", "fieldtype": "Check",
     "default": 0},
]

COLUMNS = [
    {"fieldname": "section", "label": "Section", "fieldtype": "Data", "width": 110},
    {"fieldname": "line_no", "label": "Line No", "fieldtype": "Int", "width": 80},
    {"fieldname": "entry_date", "label": "Date", "fieldtype": "Date", "width": 110},
    {"fieldname": "source_document", "label": "Document", "fieldtype": "Data", "width": 200},
    {"fieldname": "description", "label": "Description", "fieldtype": "Data", "width": 240},
    {"fieldname": "proof_document", "label": "Proof Document", "fieldtype": "Data", "width": 200},
    {"fieldname": "item", "label": "Expense Item", "fieldtype": "Link",
     "options": "Income Expense Item", "width": 180},
    {"fieldname": "amount", "label": "Amount", "fieldtype": "Currency", "precision": 2,
     "width": 130},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)
