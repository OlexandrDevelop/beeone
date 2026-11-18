"""VZR-009 report structure: Settlements By Documents (1C: «Розрахунки за документами»).

Defines the filter and column contract only; the per-document breakdown
(grouping organization -> counterparty -> contract -> settlement document,
FIFO distribution of payments in the by-contract mode, drill-down to payments)
belongs to the behavior tasks.
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'period_from',
  'label': 'Period From',
  'fieldtype': 'Date',
  'reqd': 1},
 {'fieldname': 'period_to',
  'label': 'Period To',
  'fieldtype': 'Date',
  'reqd': 1,
  'default': 'Today'},
 {'fieldname': 'ledger_kind',
  'label': 'Settlements Kind',
  'fieldtype': 'Select',
  'options': 'Customers\nSuppliers',
  'default': 'Customers',
  'reqd': 1},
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
 {'fieldname': 'order_doctype',
  'label': 'Order Type',
  'fieldtype': 'Select',
  'options': '\nCustomer Order\nSupplier Order'},
 {'fieldname': 'order',
  'label': 'Order',
  'fieldtype': 'Dynamic Link',
  'options': 'order_doctype'},
 {'fieldname': 'settlement_type',
  'label': 'Settlement Type',
  'fieldtype': 'Select',
  'options': '\nDebt\nAdvance'},
 {'fieldname': 'amount_in',
  'label': 'Show In',
  'fieldtype': 'Select',
  'options': 'Settlement Currency\nAccounting Currency',
  'default': 'Accounting Currency',
  'reqd': 1},
 {'fieldname': 'only_open',
  'label': 'Only Open',
  'fieldtype': 'Check',
  'default': '1'}]

COLUMNS = [{'fieldname': 'document',
  'label': 'Document',
  'fieldtype': 'Dynamic Link',
  'width': 200,
  'options': 'document_type'},
 {'fieldname': 'document_type',
  'label': 'Document Type',
  'fieldtype': 'Data',
  'width': 140,
  'hidden': 1},
 {'fieldname': 'document_date',
  'label': 'Document Date',
  'fieldtype': 'Date',
  'width': 110},
 {'fieldname': 'document_amount',
  'label': 'Document Amount',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'paid',
  'label': 'Paid',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'balance',
  'label': 'Balance',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'due_date',
  'label': 'Due Date',
  'fieldtype': 'Date',
  'width': 110},
 {'fieldname': 'overdue_days',
  'label': 'Overdue Days',
  'fieldtype': 'Int',
  'width': 110}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Return the column contract; rows are produced by the behavior tasks."""
    return get_columns(), []
