"""PRD-012 report structure: Sales Documents Journal.

A list report over several sales DocTypes that stores no data of its own. The sources are in `sources.py` (PRD-160); the
selections (PRD-161, `filters.py`) and commands (PRD-162) are not part of this module yet.
"""

from copy import deepcopy

from hivefirm.sales.report.sales_documents_journal.filters import apply_filters, default_filters
from hivefirm.sales.report.sales_documents_journal.sources import collect_rows

COLUMNS = [
    {"fieldname": "doctype", "label": "Document Type", "fieldtype": "Link", "options": "DocType", "width": 170},
    {"fieldname": "name", "label": "Number", "fieldtype": "Dynamic Link", "options": "doctype", "width": 160},
    {"fieldname": "posting_date", "label": "Date", "fieldtype": "Datetime", "width": 150},
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty", "width": 180},
    {"fieldname": "contract", "label": "Contract", "fieldtype": "Link", "options": "Contract", "width": 160},
    {"fieldname": "operation_kind", "label": "Operation Kind", "fieldtype": "Data", "width": 140},
    {"fieldname": "state", "label": "State", "fieldtype": "Data", "width": 140},
    {"fieldname": "document_amount", "label": "Amount", "fieldtype": "Currency", "options": "currency", "width": 130, "precision": 2},
    {"fieldname": "currency", "label": "Currency", "fieldtype": "Link", "options": "Currency", "width": 80},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization", "width": 160},
    {"fieldname": "responsible", "label": "Responsible", "fieldtype": "Link", "options": "Employee", "width": 160},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Department", "width": 140},
    {"fieldname": "comment", "label": "Comment", "fieldtype": "Data", "width": 220},
]


def get_columns():
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


def execute(filters=None):
    """Columns and the document rows of the active sources, selected, sorted and grouped by the filters (PRD-161)."""
    selections = {**default_filters(), **{k: v for k, v in dict(filters or {}).items() if v not in (None, "")}}
    return get_columns(), apply_filters(collect_rows(), selections)
