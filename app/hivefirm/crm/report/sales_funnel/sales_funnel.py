"""CRM-012 report structure: Sales Funnel (1C: Отчет.ВоронкаПродаж).

Defines the filter and column contract only; the funnel calculation
(cohort / flow counting, conversion, forecast) belongs to the behavior tasks.
"""

from copy import deepcopy

FILTERS = [{'fieldname': 'date_from', 'label': 'Period From', 'fieldtype': 'Date', 'reqd': 1},
 {'fieldname': 'date_to', 'label': 'Period To', 'fieldtype': 'Date', 'reqd': 1, 'default': 'Today'},
 {'fieldname': 'responsible', 'label': 'Responsible', 'fieldtype': 'Link', 'options': 'Employee'},
 {'fieldname': 'source', 'label': 'Source', 'fieldtype': 'Link', 'options': 'Lead Source'},
 {'fieldname': 'date_kind',
  'label': 'Date Kind',
  'fieldtype': 'Select',
  'options': 'lead_created\nstage_entered',
  'default': 'lead_created',
  'reqd': 1},
 {'fieldname': 'include_lost', 'label': 'Include Lost', 'fieldtype': 'Check', 'default': '1'},
 {'fieldname': 'weighted', 'label': 'Weighted Forecast', 'fieldtype': 'Check', 'default': '0'}]

COLUMNS = [{'fieldname': 'stage',
  'label': 'Funnel Stage',
  'fieldtype': 'Link',
  'width': 200,
  'options': 'Lead Stage'},
 {'fieldname': 'entered', 'label': 'Entered Stage', 'fieldtype': 'Int', 'width': 110},
 {'fieldname': 'passed', 'label': 'Passed Further', 'fieldtype': 'Int', 'width': 110},
 {'fieldname': 'conv_prev',
  'label': 'Conversion from Previous, %',
  'fieldtype': 'Percent',
  'width': 130},
 {'fieldname': 'conv_start',
  'label': 'Conversion from Start, %',
  'fieldtype': 'Percent',
  'width': 130},
 {'fieldname': 'lost_here', 'label': 'Lost at Stage', 'fieldtype': 'Int', 'width': 110},
 {'fieldname': 'avg_days',
  'label': 'Average Days at Stage',
  'fieldtype': 'Float',
  'width': 130,
  'precision': 1},
 {'fieldname': 'amount',
  'label': 'Leads Amount',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'forecast',
  'label': 'Forecast',
  'fieldtype': 'Currency',
  'width': 130,
  'precision': 2},
 {'fieldname': 'won_amount',
  'label': 'Won Amount',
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
