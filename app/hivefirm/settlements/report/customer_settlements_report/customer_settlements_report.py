"""VZR-007 report structure: Customer Settlements Report (1C: Отчет «Расчеты с покупателями»).

Defines the filter and column contract only; the aggregation over the
Customer Settlements register (opening/closing balances, turnovers, overdue
part, grouping counterparty -> contract -> [order]) belongs to the behavior tasks.
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'period_from', 'label': 'Period From', 'fieldtype': 'Date', 'reqd': 1},
 {'fieldname': 'period_to',
  'label': 'Period To',
  'fieldtype': 'Date',
  'reqd': 1,
  'default': 'Today'},
 {'fieldname': 'organization',
  'label': 'Organization',
  'fieldtype': 'Link',
  'options': 'Organization'},
 {'fieldname': 'counterparty',
  'label': 'Counterparty',
  'fieldtype': 'Link',
  'options': 'Counterparty'},
 {'fieldname': 'contract',
  'label': 'Contract',
  'fieldtype': 'Link',
  'options': 'Counterparty Contract'},
 {'fieldname': 'customer_order',
  'label': 'Customer Order',
  'fieldtype': 'Link',
  'options': 'Customer Order'},
 {'fieldname': 'settlement_currency',
  'label': 'Settlement Currency',
  'fieldtype': 'Link',
  'options': 'Currency'},
 {'fieldname': 'amount_in',
  'label': 'Show In',
  'fieldtype': 'Select',
  'options': 'Settlement Currency\nAccounting Currency',
  'default': 'Accounting Currency',
  'reqd': 1},
 {'fieldname': 'settlement_type',
  'label': 'Settlement Type',
  'fieldtype': 'Select',
  'options': '\nDebt\nAdvance'},
 {'fieldname': 'only_debt', 'label': 'Only With Debt', 'fieldtype': 'Check', 'default': '0'}]

COLUMNS = [{'fieldname': 'counterparty',
  'label': 'Counterparty',
  'fieldtype': 'Link',
  'width': 220,
  'options': 'Counterparty'},
 {'fieldname': 'contract',
  'label': 'Contract',
  'fieldtype': 'Link',
  'width': 180,
  'options': 'Counterparty Contract'},
 {'fieldname': 'customer_order',
  'label': 'Customer Order',
  'fieldtype': 'Link',
  'width': 160,
  'options': 'Customer Order'},
 {'fieldname': 'debt_opening',
  'label': 'Opening Debt',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'advance_opening',
  'label': 'Opening Advance',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'receipt',
  'label': 'Receipt',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'expense',
  'label': 'Expense',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'debt_closing',
  'label': 'Closing Debt',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'advance_closing',
  'label': 'Closing Advance',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'overdue',
  'label': 'Overdue',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Return the column contract; rows are produced by the behavior tasks."""
    return get_columns(), []
