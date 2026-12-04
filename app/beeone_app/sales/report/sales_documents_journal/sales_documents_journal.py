"""PRD-012 report structure: Sales Documents Journal.

A list report over several sales DocTypes that stores no data of its own. The sources are in `sources.py` (PRD-160); the
selections (PRD-161, `filters.py`) and commands (PRD-162) are not part of this module yet.
"""

from copy import deepcopy

from beeone_app.sales.report.sales_documents_journal.filters import apply_filters, default_filters
from beeone_app.sales.report.sales_documents_journal.sources import collect_rows

COLUMNS = [
    {"fieldname": "doctype", "label": "Document Type", "fieldtype": "Link", "options": "DocType", "width": 170},
    {"fieldname": "name", "label": "Number", "fieldtype": "Dynamic Link", "options": "doctype", "width": 160},
    {"fieldname": "posting_date", "label": "Date", "fieldtype": "Datetime", "width": 150},
    {"fieldname": "counterparty", "label": "Counterparty", "fieldtype": "Link", "options": "Counterparty", "width": 180},
    {"fieldname": "contract", "label": "Contract", "fieldtype": "Link", "options": "Counterparty Contract", "width": 160},
    {"fieldname": "operation_kind", "label": "Operation Kind", "fieldtype": "Data", "width": 140},
    {"fieldname": "state", "label": "State", "fieldtype": "Data", "width": 140},
    {"fieldname": "document_amount", "label": "Amount", "fieldtype": "Currency", "options": "currency", "width": 130, "precision": 2},
    {"fieldname": "currency", "label": "Currency", "fieldtype": "Link", "options": "Currency", "width": 80},
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link", "options": "Organization", "width": 160},
    {"fieldname": "responsible", "label": "Responsible", "fieldtype": "Link", "options": "Employee", "width": 160},
    {"fieldname": "department", "label": "Department", "fieldtype": "Link", "options": "Business Unit", "width": 140},
    {"fieldname": "comment", "label": "Comment", "fieldtype": "Data", "width": 220},
]


def get_columns():
    """Return an independent copy of the column definitions."""
    return deepcopy(COLUMNS)


REPORT = "Sales Documents Journal"
DETAIL = "document"


def get_report_structure(filters=None):
    """The tab «Структура»: a journal of documents, so the levels are the document type, the counterparty, the
    month, the organization, the responsible, the department, the state and the currency; the document (the
    default, as the journal is without a grouping) is the row itself. No resources: one amount only."""
    from beeone_app.administration.report import report_structure

    return report_structure.build(
        dimensions=[
            ("doctype", "Document Type"), ("counterparty", "Counterparty"), ("month", "Month"),
            ("organization", "Organization"), ("responsible", "Responsible"), ("department", "Department"),
            ("state", "State"), ("currency", "Currency"), (DETAIL, "Document"),
        ],
        default=[DETAIL],
    )


def _value(row, key):
    if key == "month":
        return row["posting_date"].strftime("%Y-%m") if row.get("posting_date") else None
    if key == DETAIL:
        return row.get("name")
    return row.get(key)


def execute(filters=None):
    """Columns and the document rows of the active sources, selected, sorted and grouped by the filters (PRD-161);
    without a grouping in the filters the levels of the tab «Структура» group the documents."""
    from beeone_app.administration.report import report_structure

    selections = {**default_filters(), **{k: v for k, v in dict(filters or {}).items() if v not in (None, "")}}
    rows = apply_filters(collect_rows(), selections)
    if selections.get("group_by"):
        return get_columns(), rows
    return report_structure.apply_list(
        REPORT, get_report_structure(filters), get_columns(), rows, ("document_amount",), detail=DETAIL,
        label=report_structure.labeller(doctypes={
            "counterparty": "Counterparty", "organization": "Organization", "responsible": "Employee",
            "department": "Business Unit",
        }),
        value=_value,
    )
