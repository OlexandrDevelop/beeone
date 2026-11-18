"""CIN-011 Price List report structure.

Price slices, dynamic price types, currency/VAT conversion and stock balances
belong to the behavior tasks; this module defines the shared filter and column
contract only. Price columns `price_{n}` are added per selected price type at
build time, so they are not part of the static column list.
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'on_date', 'label': 'Date', 'fieldtype': 'Date', 'reqd': 1, 'default': 'Today'}, {'fieldname': 'price_types', 'label': 'Price Types', 'fieldtype': 'MultiSelectList', 'options': 'Price Type', 'reqd': 1}, {'fieldname': 'item_group', 'label': 'Item Group', 'fieldtype': 'Link', 'options': 'Item'}, {'fieldname': 'category', 'label': 'Category', 'fieldtype': 'Link', 'options': 'Item Category'}, {'fieldname': 'item_kind', 'label': 'Item Type', 'fieldtype': 'Select', 'options': '\nstock\nservice\nwork\noperation\nbundle'}, {'fieldname': 'only_with_price', 'label': 'Only With Price', 'fieldtype': 'Check', 'default': 1}, {'fieldname': 'only_in_stock', 'label': 'Only In Stock', 'fieldtype': 'Check', 'default': 0}, {'fieldname': 'warehouse', 'label': 'Warehouse', 'fieldtype': 'Link', 'options': 'Warehouse'}, {'fieldname': 'show_stock', 'label': 'Show Stock', 'fieldtype': 'Check', 'default': 0}, {'fieldname': 'show_images', 'label': 'Show Images', 'fieldtype': 'Check', 'default': 0}, {'fieldname': 'show_variants', 'label': 'Show Variants', 'fieldtype': 'Check', 'default': 1}, {'fieldname': 'report_currency', 'label': 'Report Currency', 'fieldtype': 'Link', 'options': 'Currency'}, {'fieldname': 'with_vat', 'label': 'Price With VAT', 'fieldtype': 'Select', 'options': '\nas_in_price_type\nwith_vat\nwithout_vat', 'default': 'as_in_price_type'}]

COLUMNS = [{'fieldname': 'item_code', 'label': 'Item Code', 'fieldtype': 'Data', 'width': 120}, {'fieldname': 'item_title', 'label': 'Item', 'fieldtype': 'Data', 'width': 250}, {'fieldname': 'sku', 'label': 'SKU', 'fieldtype': 'Data', 'width': 120}, {'fieldname': 'uom', 'label': 'UOM', 'fieldtype': 'Link', 'width': 90, 'options': 'UOM'}, {'fieldname': 'stock', 'label': 'Stock', 'fieldtype': 'Float', 'width': 110}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    return get_columns(), []
