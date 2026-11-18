"""ZVT-014 Property Income Return report structure.

Filling, checks MS-1..MS-6, PIT/military levy accrual and the DPS export belong
to the behavior tasks; this module defines the shared filter and column
contract of docs/звітність/декларація-майновий-стан.md only. The manual
`other_income` table parameter is an appendix, not a report filter.
"""

from copy import deepcopy

REPORT_TYPES = "original\nnew_original\ncorrecting"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "report_type", "label": "Report Type", "fieldtype": "Select",
     "options": REPORT_TYPES, "default": "original", "reqd": 1},
]

COLUMNS = [
    {"fieldname": "line", "label": "Line", "fieldtype": "Data", "width": 70},
    {"fieldname": "indicator", "label": "Indicator", "fieldtype": "Data", "width": 360},
    {"fieldname": "value", "label": "Value", "fieldtype": "Float", "width": 140},
    {"fieldname": "source", "label": "Source", "fieldtype": "Data", "width": 200},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)
