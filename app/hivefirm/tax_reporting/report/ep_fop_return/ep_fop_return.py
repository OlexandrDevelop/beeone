"""ZVT-012 EP FOP Return report structure.

Filling, checks EP-1..EP-7 and the DPS export belong to the behavior tasks;
this module defines the shared filter and column contract of
docs/звітність/декларація-єп-фоп.md only.
"""

from copy import deepcopy

GROUPS = "\nep_group_1\nep_group_2\nep_group_3_3pct\nep_group_3_5pct"
REPORT_TYPES = "original\nnew_original\ncorrecting"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "group", "label": "Group", "fieldtype": "Select", "options": GROUPS,
     "read_only": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "period_number", "label": "Period Number", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "report_type", "label": "Report Type", "fieldtype": "Select",
     "options": REPORT_TYPES, "default": "original", "reqd": 1},
]

COLUMNS = [
    {"fieldname": "line", "label": "Line", "fieldtype": "Data", "width": 70},
    {"fieldname": "indicator", "label": "Indicator", "fieldtype": "Data", "width": 360},
    {"fieldname": "group", "label": "Group", "fieldtype": "Data", "width": 110},
    {"fieldname": "value", "label": "Value", "fieldtype": "Float", "width": 140},
    {"fieldname": "source", "label": "Source", "fieldtype": "Data", "width": 200},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)
