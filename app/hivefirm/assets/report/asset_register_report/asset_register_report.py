"""Asset statement: signed balances and movements, dated depreciation parameters.

Source: docs/майно/звіт-відомість-майна.md.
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
    """Signed register balances and period movements (docs: «Колонки»)."""
    import frappe
    from hivefirm.assets.report.asset_data import statement

    filters = frappe._dict(filters or {})
    rows = statement(filters)
    if filters.get("detail") == "Totals":
        grouped = {}
        money_fields = [c["fieldname"] for c in COLUMNS if c["fieldtype"] == "Currency"]
        for row in rows:
            group = grouped.setdefault(row["asset_group"], {"asset_group": row["asset_group"]})
            for key in money_fields:
                group[key] = round(group.get(key, 0) + row[key], 2)
        rows = list(grouped.values())
    return get_columns(), rows
