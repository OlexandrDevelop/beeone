"""VYR-011 report structure: Production Cost Report (1C: «Собівартість продукції»).

Defines the filter and column contract per docs/виробництво/звіт-собівартість.md
only; the aggregation over the Work In Progress and stock registers (grouping,
planned cost comparison, closed-month restriction) belongs to behavior tasks.
Indirect production costs are not part of the report (docs, open questions).
"""

from copy import deepcopy

COST_ELEMENT_OPTIONS = "\nmaterials\nlabour\nssc\nother"

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization"},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {
        "fieldname": "production_order",
        "label": "Production Order",
        "fieldtype": "Link",
        "options": "Production Order",
    },
    {"fieldname": "item", "label": "Product", "fieldtype": "Link", "options": "Item"},
    {
        "fieldname": "cost_elements",
        "label": "Cost Elements",
        "fieldtype": "Select",
        "options": COST_ELEMENT_OPTIONS,
    },
    {"fieldname": "compare_planned", "label": "Compare With Planned", "fieldtype": "Check", "default": "1"},
    {
        "fieldname": "cost_kind",
        "label": "Cost Kind",
        "fieldtype": "Select",
        "options": "Operational\nAfter Month Close",
        "default": "Operational",
        "reqd": 1,
    },
]

COLUMNS = [
    {"fieldname": "production_order", "label": "Production Order", "fieldtype": "Link",
     "options": "Production Order", "width": 160},
    {"fieldname": "item", "label": "Product", "fieldtype": "Link", "options": "Item", "width": 200},
    {"fieldname": "cost_element", "label": "Cost Element", "fieldtype": "Data", "width": 130},
    {"fieldname": "wip_open", "label": "WIP Opening", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "costs", "label": "Costs For Period", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "released", "label": "Charged To Output", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "wip_close", "label": "WIP Closing", "fieldtype": "Currency", "width": 130, "precision": 2},
    {"fieldname": "produced", "label": "Produced", "fieldtype": "Float", "width": 110, "precision": 3},
    {"fieldname": "unit_cost", "label": "Unit Cost", "fieldtype": "Currency", "width": 120, "precision": 2},
    {"fieldname": "planned_unit_cost", "label": "Planned Unit Cost", "fieldtype": "Currency",
     "width": 130, "precision": 2},
    {"fieldname": "deviation", "label": "Deviation", "fieldtype": "Currency", "width": 120, "precision": 2},
    {"fieldname": "deviation_percent", "label": "Deviation, %", "fieldtype": "Percent",
     "width": 110, "precision": 1},
    {"fieldname": "share", "label": "Element Share, %", "fieldtype": "Percent", "width": 110, "precision": 1},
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
