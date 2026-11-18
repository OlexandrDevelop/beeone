"""ZAK-010 report structure: Purchases Report (1C: Отчет «Закупки»).

Defines the filter and column contract only; the aggregation over the
Purchases Register (grouping, returns, landed cost, currency conversion)
belongs to the behavior tasks.
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'date_from', 'label': 'Period From', 'fieldtype': 'Date', 'reqd': 1},
 {'fieldname': 'date_to', 'label': 'Period To', 'fieldtype': 'Date', 'reqd': 1, 'default': 'Today'},
 {'fieldname': 'organization',
  'label': 'Organization',
  'fieldtype': 'MultiSelectList',
  'options': 'Organization'},
 {'fieldname': 'counterparty',
  'label': 'Supplier',
  'fieldtype': 'MultiSelectList',
  'options': 'Counterparty'},
 {'fieldname': 'item', 'label': 'Item', 'fieldtype': 'MultiSelectList', 'options': 'Item'},
 {'fieldname': 'category',
  'label': 'Item Category',
  'fieldtype': 'Link',
  'options': 'Item Category'},
 {'fieldname': 'warehouse', 'label': 'Warehouse', 'fieldtype': 'Link', 'options': 'Business Unit'},
 {'fieldname': 'responsible', 'label': 'Responsible', 'fieldtype': 'Link', 'options': 'Employee'},
 {'fieldname': 'supplier_order',
  'label': 'Supplier Order',
  'fieldtype': 'Link',
  'options': 'Supplier Order'},
 {'fieldname': 'display_currency',
  'label': 'Display Currency',
  'fieldtype': 'Link',
  'options': 'Currency'},
 {'fieldname': 'show_vat', 'label': 'Show VAT', 'fieldtype': 'Check', 'default': '1'},
 {'fieldname': 'include_landed_cost',
  'label': 'Include Additional Costs',
  'fieldtype': 'Check',
  'default': '1'},
 {'fieldname': 'include_returns', 'label': 'Include Returns', 'fieldtype': 'Check', 'default': '1'}]

COLUMNS = [{'fieldname': 'counterparty',
  'label': 'Supplier',
  'fieldtype': 'Link',
  'width': 200,
  'options': 'Counterparty'},
 {'fieldname': 'item', 'label': 'Item', 'fieldtype': 'Link', 'width': 200, 'options': 'Item'},
 {'fieldname': 'qty', 'label': 'Quantity', 'fieldtype': 'Float', 'width': 110, 'precision': 3},
 {'fieldname': 'amount',
  'label': 'Amount Excl VAT',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'vat_amount',
  'label': 'VAT Amount',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'amount_with_vat',
  'label': 'Amount Incl VAT',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'landed_cost',
  'label': 'Additional Costs',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'full_cost',
  'label': 'Full Cost',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'avg_price',
  'label': 'Average Price',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'min_price',
  'label': 'Minimum Price',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'max_price',
  'label': 'Maximum Price',
  'fieldtype': 'Currency',
  'width': 120,
  'precision': 2},
 {'fieldname': 'share_percent',
  'label': 'Share, %',
  'fieldtype': 'Percent',
  'width': 100,
  'precision': 1}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Return the column contract; rows are produced by the behavior tasks."""
    return get_columns(), []
