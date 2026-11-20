"""MAI-060 report structure: Fixed Asset Card (1C: «Інвентарна картка обліку ОЗ», форма ОЗ-6).

Defines the filter, column and movement-table contract of docs/майно/звіт-інвентарна-картка.md;
the aggregation over the Asset Balance register (balances at report_date, parameter
slice, movement history) belongs to the behavior tasks.
"""

from copy import deepcopy

from hivefirm.assets import enums

VARIANTS = ["Asset Card (OZ-6)", "Cards By Department"]

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization", "reqd": 1},
    {"fieldname": "report_date", "label": "As Of Date", "fieldtype": "Date", "reqd": 1, "default": "Today"},
    {"fieldname": "asset", "label": "Asset", "fieldtype": "Link", "options": "Fixed Asset"},
    {"fieldname": "asset_group", "label": "Asset Group", "fieldtype": "Select", "options": "\n" + enums.options("asset_group")},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit"},
    {"fieldname": "responsible", "label": "Accountable Person", "fieldtype": "Link", "options": "Employee"},
    {"fieldname": "variant", "label": "Variant", "fieldtype": "Select", "options": "\n".join(VARIANTS), "default": VARIANTS[0]},
]


def _currency(fieldname, label):
    return {"fieldname": fieldname, "label": label, "fieldtype": "Currency", "width": 130, "precision": 2}


COLUMNS = [
    {"fieldname": "asset", "label": "Asset", "fieldtype": "Link", "width": 220, "options": "Fixed Asset"},
    {"fieldname": "inventory_number", "label": "Inventory Number", "fieldtype": "Data", "width": 130},
    {"fieldname": "passport_data", "label": "Serial Number, Year, Manufacturer", "fieldtype": "Data", "width": 200},
    {"fieldname": "ledger_account", "label": "Ledger Account", "fieldtype": "Data", "width": 110},
    {"fieldname": "commissioning_date", "label": "Commissioning Date", "fieldtype": "Date", "width": 120},
    _currency("initial_cost", "Initial Cost"),
    _currency("accumulated_depreciation", "Accumulated Depreciation"),
    _currency("residual_value", "Residual Value"),
    {"fieldname": "depreciation_method", "label": "Depreciation Method", "fieldtype": "Data", "width": 150},
    {"fieldname": "useful_life_months", "label": "Useful Life, Months", "fieldtype": "Int", "width": 110},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "width": 160, "options": "Business Unit"},
    {"fieldname": "responsible", "label": "Accountable Person", "fieldtype": "Link", "width": 160, "options": "Employee"},
]

# «Рух об'єкта» table of the printed card; the document column opens the source document.
MOVEMENT_OPERATIONS = ["commissioning", "transfer", "modernization", "revaluation", "disposal"]

MOVEMENT_COLUMNS = [
    {"fieldname": "date", "label": "Date", "fieldtype": "Date", "width": 100},
    {"fieldname": "document", "label": "Document", "fieldtype": "Dynamic Link", "width": 200, "options": "document_type"},
    {"fieldname": "operation", "label": "Operation", "fieldtype": "Data", "width": 130},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "width": 160, "options": "Business Unit"},
    {"fieldname": "responsible", "label": "Accountable Person", "fieldtype": "Link", "width": 160, "options": "Employee"},
    _currency("cost_change", "Cost Change"),
    _currency("depreciation_change", "Depreciation Change"),
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def get_movement_columns():
    """Return an independent copy of the movement table column definitions."""
    return deepcopy(MOVEMENT_COLUMNS)


def execute(filters=None):
    """Return the column contract; rows are produced by the behavior tasks."""
    return get_columns(), []
