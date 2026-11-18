"""VYR-010 report structure: Production Report (1C: Отчет «Производство»).

Defines the filter and column contract of docs/виробництво/звіт-виробництво.md
only; the aggregation over the Production Orders Register, the Stock register
and the Work In Progress register (show_kind column sets, grouping, drill-down,
conditional formatting, report variants) belongs to the behavior tasks.
"""

from copy import deepcopy

ORDER_STATES = "planned\nin_progress\ncompleted\nclosed\ncanceled"
SHOW_KINDS = "Output\nMaterials Consumption\nCost"

FILTERS = [
    {"fieldname": "date_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "date_to", "label": "Period To", "fieldtype": "Date", "reqd": 1,
     "default": "Today"},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization"},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link",
     "options": "Business Unit"},
    {"fieldname": "production_order", "label": "Production Order", "fieldtype": "Link",
     "options": "Production Order"},
    {"fieldname": "item", "label": "Product", "fieldtype": "Link", "options": "Item"},
    {"fieldname": "order_state", "label": "Order State", "fieldtype": "MultiSelectList",
     "options": ORDER_STATES},
    {"fieldname": "warehouse", "label": "Warehouse", "fieldtype": "Link",
     "options": "Business Unit"},
    {"fieldname": "show_kind", "label": "Show", "fieldtype": "Select", "options": SHOW_KINDS,
     "default": "Output", "reqd": 1},
]

COLUMNS = [
    {"fieldname": "production_order", "label": "Production Order", "fieldtype": "Link",
     "options": "Production Order", "width": 180},
    {"fieldname": "item", "label": "Product", "fieldtype": "Link", "options": "Item",
     "width": 200},
    {"fieldname": "ordered", "label": "Ordered", "fieldtype": "Float", "width": 110,
     "precision": 3},
    {"fieldname": "produced", "label": "Produced", "fieldtype": "Float", "width": 110,
     "precision": 3},
    {"fieldname": "remaining", "label": "Remaining To Produce", "fieldtype": "Float",
     "width": 130, "precision": 3},
    {"fieldname": "done_percent", "label": "Completion, %", "fieldtype": "Percent",
     "width": 110, "precision": 1},
    {"fieldname": "materials_cost", "label": "Materials Consumed", "fieldtype": "Currency",
     "width": 130, "precision": 2},
    {"fieldname": "labour_cost", "label": "Labour Cost", "fieldtype": "Currency",
     "width": 130, "precision": 2},
    {"fieldname": "total_cost", "label": "Output Cost", "fieldtype": "Currency",
     "width": 130, "precision": 2},
    {"fieldname": "unit_cost", "label": "Unit Cost", "fieldtype": "Currency", "width": 120,
     "precision": 2},
    {"fieldname": "finish_date", "label": "Finish Date", "fieldtype": "Date", "width": 110},
    {"fieldname": "overdue_days", "label": "Overdue, Days", "fieldtype": "Int", "width": 100},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Return the column contract; rows are produced by the behavior tasks."""
    return get_columns(), []
