"""ZVT-008 Reporting Calendar report structure.

Deadline calculation, the matrix lookup and the budget-settlement amounts
belong to the behavior tasks; this module defines the shared filter and
column contract of docs/звітність/звіт-календар-звітності.md only.
"""

from copy import deepcopy

KINDS = "Reports\nPayments\nCertificates"
STATUSES = "\nnot_created\ndraft\nfilled\nchecked\nsigned\nsent\naccepted\nrejected\noutdated"

FILTERS = [
    {"fieldname": "organizations", "label": "Organizations", "fieldtype": "MultiSelectList",
     "options": "Organization", "reqd": 1},
    {"fieldname": "date_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "date_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "kind", "label": "Kind", "fieldtype": "Select", "options": KINDS, "reqd": 1},
    {"fieldname": "pending_only", "label": "Pending Only", "fieldtype": "Check", "default": 1},
    {"fieldname": "status", "label": "Status", "fieldtype": "Select", "options": STATUSES},
]

COLUMNS = [
    {"fieldname": "deadline", "label": "Deadline", "fieldtype": "Date", "width": 110},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "width": 180},
    {"fieldname": "item", "label": "Report / Payment", "fieldtype": "Data", "width": 220},
    {"fieldname": "period_label", "label": "Period", "fieldtype": "Data", "width": 120},
    {"fieldname": "days_left", "label": "Days Left", "fieldtype": "Int", "width": 90},
    {"fieldname": "status", "label": "Status", "fieldtype": "Data", "width": 110},
    {"fieldname": "amount_due", "label": "Amount Due", "fieldtype": "Currency", "width": 130},
    {"fieldname": "payment_deadline", "label": "Payment Deadline", "fieldtype": "Date", "width": 130},
    {"fieldname": "certificate_valid_to", "label": "Certificate Valid To", "fieldtype": "Date",
     "width": 140},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)
