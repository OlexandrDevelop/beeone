"""ADM-005 report structure over the platform Activity Log.

Querying, grouping and event classification belong to the behavior tasks;
this module defines the shared filter and column contract only.
"""

from copy import deepcopy


FILTERS = [{'fieldname': 'period_from', 'label': 'Period From', 'fieldtype': 'Datetime', 'reqd': 1},
 {'fieldname': 'period_to', 'label': 'Period To', 'fieldtype': 'Datetime', 'reqd': 1},
 {'fieldname': 'user', 'label': 'User', 'fieldtype': 'Link', 'options': 'User'},
 {'fieldname': 'operation',
  'label': 'Operation',
  'fieldtype': 'Select',
  'options': '\nLogin\nLogout\nImpersonate\nProcessing\nExchange\nSettings'},
 {'fieldname': 'status', 'label': 'Status', 'fieldtype': 'Select', 'options': '\nSuccess\nFailed'},
 {'fieldname': 'log_level',
  'label': 'Log Level',
  'fieldtype': 'Select',
  'options': '\ninfo\nwarning\nerror'},
 {'fieldname': 'reference_doctype',
  'label': 'Object Type',
  'fieldtype': 'Link',
  'options': 'DocType'},
 {'fieldname': 'ip_address', 'label': 'IP Address', 'fieldtype': 'Data', 'length': 45},
 {'fieldname': 'search', 'label': 'Search Text', 'fieldtype': 'Data', 'length': 100},
 {'fieldname': 'limit', 'label': 'Record Limit', 'fieldtype': 'Int', 'default': 200, 'reqd': 1}]

COLUMNS = [{'fieldname': 'communication_date',
  'label': 'Date and Time',
  'fieldtype': 'Datetime',
  'width': 170},
 {'fieldname': 'user', 'label': 'User', 'fieldtype': 'Link', 'options': 'User', 'width': 180},
 {'fieldname': 'operation', 'label': 'Operation', 'fieldtype': 'Data', 'width': 140},
 {'fieldname': 'log_level', 'label': 'Log Level', 'fieldtype': 'Data', 'width': 110},
 {'fieldname': 'status', 'label': 'Status', 'fieldtype': 'Data', 'width': 100},
 {'fieldname': 'subject', 'label': 'Subject', 'fieldtype': 'Data', 'width': 250},
 {'fieldname': 'content', 'label': 'Content', 'fieldtype': 'Text', 'width': 300},
 {'fieldname': 'reference', 'label': 'Reference', 'fieldtype': 'Data', 'width': 180},
 {'fieldname': 'ip_address', 'label': 'IP Address', 'fieldtype': 'Data', 'width': 140}]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)
