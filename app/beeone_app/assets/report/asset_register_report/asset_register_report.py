"""Asset statement: signed balances and movements, dated depreciation parameters.

Source: docs/майно/звіт-відомість-майна.md.
"""

from copy import deepcopy

from beeone_app.assets import enums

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


REPORT = "Asset Register Report"
DETAIL = "asset"
MONEY_FIELDS = [c["fieldname"] for c in COLUMNS if c["fieldtype"] == "Currency"]


def _group_label(value):
    try:
        return enums.label("asset_group", value)
    except KeyError:
        return value


def get_report_structure(filters=None):
    """The tab «Структура»: the levels are the asset group, the organization, the department and the accountable
    person; the asset is the row itself (the default; «Show: Totals» is the asset group). Resources: the initial
    cost, the depreciation and the residual value one under another at the opening and the closing, the cost and
    the depreciation of the additions and of the disposals."""
    from beeone_app.administration.report import report_structure

    detail = (filters or {}).get("detail")
    return report_structure.build(
        dimensions=[
            ("asset_group", "Asset Group"), ("organization", "Organization"), ("department", "Department"),
            ("responsible", "Accountable Person"), (DETAIL, "Asset"),
        ],
        default=["asset_group"] if detail == "Totals" else [DETAIL],
        resources=[
            ("opening", "At Opening", ("cost_opening", "Initial Cost"), ("dep_opening", "Depreciation"),
             ("residual_opening", "Residual Value")),
            ("additions", "Additions", ("cost_in", "Initial Cost"), ("dep_accrued", "Depreciation")),
            ("disposals", "Disposals", ("cost_out", "Initial Cost"), ("dep_out", "Depreciation")),
            ("closing", "At Closing", ("cost_closing", "Initial Cost"), ("dep_closing", "Depreciation"),
             ("residual_closing", "Residual Value")),
        ],
    )


def execute(filters=None):
    """Signed register balances and period movements (docs: «Колонки»); the levels of the tab «Структура» group
    the assets with the sums of the groups."""
    import frappe
    from beeone_app.administration.report import report_structure
    from beeone_app.assets.report.asset_data import statement

    filters = frappe._dict(filters or {})
    rows = statement(filters)
    structure = get_report_structure(filters)
    user_settings = report_structure.settings(REPORT)
    levels = report_structure.chosen_levels(structure, user_settings)
    if levels:
        label = report_structure.labeller(
            doctypes={"organization": "Organization", "department": "Business Unit", "responsible": "Employee",
                      "asset": "Fixed Asset"},
            labels={"asset_group": {v: _group_label(v) for v in {r["asset_group"] for r in rows} if v}},
        )
        rows = report_structure.group_rows(rows, levels, MONEY_FIELDS, detail=DETAIL, label=label)
        return report_structure.stack(report_structure.with_group_column(get_columns()), rows, structure, user_settings)
    if filters.get("detail") == "Totals":
        grouped = {}
        for row in rows:
            group = grouped.setdefault(row["asset_group"], {"asset_group": row["asset_group"]})
            for key in MONEY_FIELDS:
                group[key] = round(group.get(key, 0) + row[key], 2)
        rows = list(grouped.values())
    return report_structure.stack(get_columns(), rows, structure, user_settings)
