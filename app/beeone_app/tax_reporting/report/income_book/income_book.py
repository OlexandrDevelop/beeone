"""ZVT-017 Income Book report structure.

Row selection, running totals and the quarter/year subtotals belong to the
behavior tasks; this module defines the shared filter and column contract of
docs/звітність/книга-обліку-доходів.md only.
"""

from copy import deepcopy

import frappe
from frappe.utils import flt

from beeone_app.ledger.report import structure

REPORT = "Income Book"
QUARTERS = "\n1\n2\n3\n4"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "quarter", "label": "Quarter", "fieldtype": "Select", "options": QUARTERS},
    {"fieldname": "show_non_income", "label": "Show Non-Income Entries", "fieldtype": "Check",
     "default": 0},
]

COLUMNS = [
    {"fieldname": "line_no", "label": "Entry No", "fieldtype": "Int", "width": 90},
    {"fieldname": "entry_date", "label": "Entry Date", "fieldtype": "Date", "width": 110},
    {"fieldname": "amount", "label": "Income", "fieldtype": "Currency", "precision": "2",
     "width": 130},
    {"fieldname": "vat_amount", "label": "Including VAT", "fieldtype": "Currency",
     "precision": "2", "width": 120},
    {"fieldname": "source_document", "label": "Document", "fieldtype": "Data", "width": 180},
    {"fieldname": "description", "label": "Description / Counterparty", "fieldtype": "Data",
     "width": 260},
    {"fieldname": "cumulative", "label": "Cumulative Income From Year Start",
     "fieldtype": "Currency", "precision": "2", "width": 160},
    {"fieldname": "period_total", "label": "Quarter / Year Total", "fieldtype": "Currency",
     "precision": "2", "width": 150},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def _entries(filters, kinds):
    values = {"organization": filters.organization, "start": f"{int(filters.year)}-01-01", "end": f"{int(filters.year)}-12-31"}
    kind_marks = ", ".join(f"%(k{i})s" for i, _ in enumerate(kinds))
    values.update({f"k{i}": kind for i, kind in enumerate(kinds)})
    return frappe.db.sql(
        f"""select line_no, entry_date, entry_kind, amount, vat_amount, source_document, description, proof_document, item
            from `tabTax Book Entry`
            where organization = %(organization)s and entry_date between %(start)s and %(end)s and entry_kind in ({kind_marks})
            order by entry_date, entry_time, line_no, creation""",
        values,
        as_dict=True,
    )


def _quarter(date):
    return (date.month - 1) // 3 + 1


def get_report_structure(filters=None):
    """The tab «Структура» of the book: the entries as the book has them (the only level is the line of the form);
    the resource is the income over the VAT in it."""
    return structure.form_structure([("income", "Income", (("amount", "Income"), ("vat_amount", "Including VAT")))])


def execute(filters=None):
    """Entries «Дохід» of the year by date with the cumulative income from the start of the year and the totals of the quarters
    (docs/звітність/книга-обліку-доходів.md); «Не дохід» only on request. The numbering is the order in the year."""
    filters = frappe._dict(filters or {})
    columns = get_columns()
    if not (filters.get("organization") and filters.get("year")):
        return columns, []
    entries = _entries(filters, ["income"] + (["non_income"] if filters.get("show_non_income") else []))
    rows, cumulative, totals = [], 0.0, {}
    for number, entry in enumerate(entries, start=1):
        income = entry.entry_kind == "income"
        if income:
            cumulative += flt(entry.amount)
            totals[_quarter(entry.entry_date)] = totals.get(_quarter(entry.entry_date), 0.0) + flt(entry.amount)
        if filters.get("quarter") and _quarter(entry.entry_date) != int(filters.quarter):
            continue
        rows.append({
            "line_no": number, "entry_date": entry.entry_date, "amount": flt(entry.amount), "vat_amount": flt(entry.vat_amount),
            "source_document": entry.source_document, "description": entry.description,
            "cumulative": round(cumulative, 2) if income else None, "period_total": None,
        })
    for quarter in sorted(totals):
        if not filters.get("quarter") or int(filters.quarter) == quarter:
            rows.append({"description": frappe._("Підсумок кварталу {0}").format(quarter), "period_total": round(totals[quarter], 2)})
    if not filters.get("quarter") and totals:
        rows.append({"description": frappe._("Підсумок року"), "period_total": round(sum(totals.values()), 2)})
    return structure.stacked(REPORT, columns, rows, get_report_structure(filters))
