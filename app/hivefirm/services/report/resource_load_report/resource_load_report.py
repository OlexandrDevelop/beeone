"""ROB-009 report structure: Resource Load Report.

Data selection, grouping and totals belong to the behavior tasks;
this module defines the shared filter and column contract only.
"""

import json
from copy import deepcopy
from pathlib import Path

_DEFINITION = json.loads(Path(__file__).with_name("resource_load_report.json").read_text(encoding="utf-8"))

FILTERS = _DEFINITION["filters"]
COLUMNS = _DEFINITION["columns"]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Return the column contract; rows are produced by the behavior tasks."""
    return get_columns(), []
