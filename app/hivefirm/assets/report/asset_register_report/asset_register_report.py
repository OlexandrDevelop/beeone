"""MAI-010 report structure: Asset Register Report (1C: «Відомість амортизації та зносу майна»).

Defines the filter and column contract of docs/майно/звіт-відомість-майна.md only;
the aggregation over the Asset Balance register (opening/closing balances,
turnovers, grouping, drill-down, depreciation method/term lookup) belongs to
the behavior tasks.
"""

from copy import deepcopy

from hivefirm.assets import enums

FILTERS = [
    {"fieldname": "period_from", "label": "Period From", "fieldtype": "Date", "reqd": 1},
    {"fieldname": "period_to", "label": "Period To", "fieldtype": "Date", "reqd": 1, "default": "Today"},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "MultiSelectList", "options": "Organization"},
    {"fieldname": "asset", "label": "Asset", "fieldtype": "MultiSelectList", "options": "Fixed Asset"},
    {"fieldname": "asset_group", "label": "Asset Group", "fieldtype": "Select", "options": "\n" + enums.options("asset_group")},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {"fieldname": "responsible", "label": "Accountable Person", "fieldtype": "Link", "options": "Employee"},
    {
        "fieldname": "asset_state",
        "label": "State",
        "fieldtype": "Select",
        "options": "\n" + enums.options("asset_state"),
        "default": "in_use",
    },
    {"fieldname": "detail", "label": "Show", "fieldtype": "Select", "options": "Totals\nBy Assets", "default": "By Assets", "reqd": 1},
]


def _currency(fieldname, label):
    return {"fieldname": fieldname, "label": label, "fieldtype": "Currency", "width": 130, "precision": 2}


COLUMNS = [
    {"fieldname": "asset", "label": "Asset", "fieldtype": "Link", "width": 220, "options": "Fixed Asset"},
    {"fieldname": "inventory_number", "label": "Inventory Number", "fieldtype": "Data", "width": 130},
    _currency("cost_opening", "Initial Cost: Opening"),
    _currency("cost_in", "Cost Additions"),
    _currency("cost_out", "Cost Disposals"),
    _currency("cost_closing", "Initial Cost: Closing"),
    _currency("dep_opening", "Depreciation: Opening"),
    _currency("dep_accrued", "Depreciation Accrued"),
    _currency("dep_out", "Depreciation Written Off"),
    _currency("dep_closing", "Depreciation: Closing"),
    _currency("residual_opening", "Residual Value: Opening"),
    _currency("residual_closing", "Residual Value: Closing"),
    {"fieldname": "method_term", "label": "Method / Term", "fieldtype": "Data", "width": 180},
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
