"""Fixed asset cards with date-bounded values, parameters and movement histories.

Source: docs/майно/звіт-інвентарна-картка.md.
"""

from copy import deepcopy

from beeone_app.assets import enums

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


REPORT = "Fixed Asset Card"


def get_report_structure(filters=None):
    """The tab «Структура»: a row is the printed card OZ-6 of one asset (with its movements), so the report has
    no levels: a group row would be an empty card. Resource: the initial cost, the accumulated depreciation and
    the residual value one under another."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        resources=[
            ("value", "Value", ("initial_cost", "Initial Cost"), ("accumulated_depreciation", "Accumulated Depreciation"),
             ("residual_value", "Residual Value")),
        ],
    )


def execute(filters=None):
    """One card per asset, with its movement history available to printing/export."""
    import frappe
    from frappe.utils import flt, getdate
    from beeone_app.assets.report.asset_data import selection, parameters, by_asset, dimensions, matches, amounts
    from beeone_app.ledger.postings.opening_balances import ASSET_ACCOUNTS

    filters = frappe._dict(filters or {})
    if not filters.get("organization"):
        frappe.throw(frappe._("Organization is required"))
    on = getdate(filters.get("report_date"))
    assets, movements = selection(filters, on)
    rows = []
    operations = dict(zip(("Asset Acquisition", "Asset Transfer", "Asset Modernization", "Asset Revaluation", "Asset Disposal"), MOVEMENT_OPERATIONS))
    for (organization, asset), history in by_asset(movements).items():
        department, responsible = dimensions(history)
        if not matches(filters, department, responsible):
            continue
        item = assets[asset]
        params = parameters(organization, asset, on)
        balance = amounts(history)
        acquisition = next((r.posting_date for r in history if r.registrar_type == "Asset Acquisition"), None)
        row = dict(asset=asset, organization=organization, inventory_number=item.inventory_number,
                   passport_data=", ".join(str(v) for v in (item.serial_number, item.manufacture_year, item.manufacturer) if v),
                   ledger_account=ASSET_ACCOUNTS.get(item.asset_group, (None,))[0], commissioning_date=acquisition,
                   initial_cost=balance["cost"], accumulated_depreciation=balance["depreciation"],
                   residual_value=flt(balance["cost"] - balance["depreciation"], 2),
                   depreciation_method=params.get("depreciation_method", item.depreciation_method),
                   useful_life_months=params.get("useful_life_months", item.useful_life_months),
                   department=department, responsible=responsible)
        # A transfer has two register legs but one historical event.
        events = {}
        for movement in history:
            operation = operations.get(movement.registrar_type)
            if not operation:
                continue
            key = (movement.registrar_type, movement.registrar)
            event = events.setdefault(key, dict(date=movement.posting_date,
                document_type=movement.registrar_type, document=movement.registrar, operation=operation,
                cost_change=0, depreciation_change=0))
            event["cost_change"] = flt(event["cost_change"] + flt(movement.cost), 2)
            event["depreciation_change"] = flt(event["depreciation_change"] + flt(movement.depreciation), 2)
            if movement.direction == "receipt" or "department" not in event:
                event.update(department=movement.department, responsible=movement.responsible)
        row["movements"] = list(events.values())
        rows.append(row)
    from beeone_app.administration.report import report_structure

    rows = sorted(rows, key=lambda r: (r["inventory_number"] or "", r["asset"]))
    return report_structure.apply_list(REPORT, get_report_structure(filters), get_columns(), rows)
