"""NOM-020 Item Catalog report structure.

Data selection, price slices and stock balances belong to the behavior tasks;
this module defines the shared filter and column contract only.
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'on_date', 'label': 'Date', 'fieldtype': 'Date', 'reqd': 1, 'default': 'Today'}, {'fieldname': 'item_group', 'label': 'Item Group', 'fieldtype': 'Link', 'options': 'Item'}, {'fieldname': 'category', 'label': 'Category', 'fieldtype': 'Link', 'options': 'Item Category'}, {'fieldname': 'item_type', 'label': 'Item Type', 'fieldtype': 'Select', 'options': '\nstock\nservice\nwork\noperation\nbundle'}, {'fieldname': 'price_types', 'label': 'Price Types', 'fieldtype': 'MultiSelectList', 'options': 'Price Type'}, {'fieldname': 'warehouse', 'label': 'Warehouse', 'fieldtype': 'Link', 'options': 'Business Unit'}, {'fieldname': 'supplier', 'label': 'Default Supplier', 'fieldtype': 'Link', 'options': 'Counterparty'}, {'fieldname': 'only_in_stock', 'label': 'Only In Stock', 'fieldtype': 'Check'}, {'fieldname': 'no_movement_days', 'label': 'Days Without Movement', 'fieldtype': 'Int', 'default': 0}, {'fieldname': 'include_disabled', 'label': 'Include Disabled', 'fieldtype': 'Check'}, {'fieldname': 'search', 'label': 'Search', 'fieldtype': 'Data', 'length': 100}]

COLUMNS = [{'fieldname': 'item_code', 'label': 'Item Code', 'fieldtype': 'Data', 'width': 120}, {'fieldname': 'sku', 'label': 'SKU', 'fieldtype': 'Data', 'width': 120}, {'fieldname': 'item_name', 'label': 'Item Name', 'fieldtype': 'Data', 'width': 250}, {'fieldname': 'item_type', 'label': 'Item Type', 'fieldtype': 'Data', 'width': 100}, {'fieldname': 'category', 'label': 'Category', 'fieldtype': 'Link', 'width': 150, 'options': 'Item Category'}, {'fieldname': 'stock_uom', 'label': 'UOM', 'fieldtype': 'Link', 'width': 90, 'options': 'UOM'}, {'fieldname': 'barcode', 'label': 'Barcode', 'fieldtype': 'Data', 'width': 140}, {'fieldname': 'stock', 'label': 'Stock', 'fieldtype': 'Float', 'width': 110}, {'fieldname': 'reserve', 'label': 'Reserve', 'fieldtype': 'Float', 'width': 110}, {'fieldname': 'available', 'label': 'Available Stock', 'fieldtype': 'Float', 'width': 110}, {'fieldname': 'expected', 'label': 'Expected', 'fieldtype': 'Float', 'width': 110}, {'fieldname': 'default_supplier', 'label': 'Default Supplier', 'fieldtype': 'Link', 'width': 180, 'options': 'Counterparty'}, {'fieldname': 'last_purchase_price', 'label': 'Last Purchase Price', 'fieldtype': 'Currency', 'width': 130}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


REPORT = "Item Catalog"
DETAIL = "item"
SUMS = ("stock", "reserve", "available", "expected")


def get_report_structure(filters=None):
    """The tab «Структура»: a list of items, so the levels are the item type, the category, the default supplier
    and the unit; the item (the default) is the row itself. Resources: the stock over the reserve, the available
    stock over the expected one."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[
            ("item_type", "Item Type"), ("category", "Category"), ("default_supplier", "Default Supplier"),
            ("stock_uom", "UOM"), (DETAIL, "Item"),
        ],
        default=[DETAIL],
        resources=[
            ("stock_reserve", "Stock", ("stock", "Stock"), ("reserve", "Reserve")),
            ("available_expected", "Available Stock", ("available", "Available Stock"), ("expected", "Expected")),
        ],
    )


def execute(filters=None):
    from beeone_app.administration.report import report_structure

    rows = []
    return report_structure.apply_list(
        REPORT, get_report_structure(filters), get_columns(), rows, SUMS, detail=DETAIL,
        label=report_structure.labeller(doctypes={"category": "Item Category", "default_supplier": "Counterparty"}),
        value=lambda row, key: row.get("item_name") or row.get("item_code") if key == DETAIL else row.get(key),
        precision={f: 3 for f in SUMS},
    )
