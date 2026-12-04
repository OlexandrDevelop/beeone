"""ZVT-018 Income Expense Book report structure.

Data selection from Tax Book Entry, totals by month/quarter/year and the
net income / loss summary belong to the behavior tasks; this module defines
the shared filter and column contract of
docs/звітність/книга-обліку-доходів-і-витрат.md only.
"""

from copy import deepcopy

import frappe
from frappe.utils import flt

from beeone_app.ledger.report import structure

REPORT = "Income Expense Book"
SECTIONS = "All\nIncome\nExpenses"

FILTERS = [
    {"fieldname": "organization", "label": "Organization", "fieldtype": "Link",
     "options": "Organization", "reqd": 1},
    {"fieldname": "year", "label": "Year", "fieldtype": "Int", "reqd": 1},
    {"fieldname": "quarter", "label": "Quarter", "fieldtype": "Int"},
    {"fieldname": "section", "label": "Section", "fieldtype": "Select",
     "options": SECTIONS, "default": "All", "reqd": 1},
    {"fieldname": "confirmed_only", "label": "Confirmed Expenses Only", "fieldtype": "Check",
     "default": 0},
]

COLUMNS = [
    {"fieldname": "section", "label": "Section", "fieldtype": "Data", "width": 110},
    {"fieldname": "line_no", "label": "Line No", "fieldtype": "Int", "width": 80},
    {"fieldname": "entry_date", "label": "Date", "fieldtype": "Date", "width": 110},
    {"fieldname": "source_document", "label": "Document", "fieldtype": "Data", "width": 200},
    {"fieldname": "description", "label": "Description", "fieldtype": "Data", "width": 240},
    {"fieldname": "proof_document", "label": "Proof Document", "fieldtype": "Data", "width": 200},
    {"fieldname": "item", "label": "Expense Item", "fieldtype": "Link",
     "options": "Income Expense Item", "width": 180},
    {"fieldname": "amount", "label": "Amount", "fieldtype": "Currency", "precision": 2,
     "width": 130},
]


def get_filters():
    """Return an independent copy of the report filter definitions."""
    return deepcopy(FILTERS)


def get_columns():
    """Return an independent copy of the report column definitions."""
    return deepcopy(COLUMNS)


def get_report_structure(filters=None):
    """The tab «Структура» of the book: sections I and II as the book has them (the only level is the line of the
    form); no resources (one amount a line)."""
    return structure.form_structure()


def execute(filters=None):
    """Section I «Доходи» and section II «Витрати» of the year by date, with the totals of the sections and the net income
    (docs/звітність/книга-обліку-доходів-і-витрат.md)."""
    filters = frappe._dict(filters or {})
    columns = get_columns()
    if not (filters.get("organization") and filters.get("year")):
        return columns, []
    year = int(filters.year)
    entries = frappe.db.sql(
        """select line_no, entry_date, entry_kind, amount, source_document, description, proof_document, item
           from `tabTax Book Entry`
           where organization = %(organization)s and entry_date between %(start)s and %(end)s and entry_kind in ('income', 'expense')
           order by entry_date, entry_time, line_no, creation""",
        {"organization": filters.organization, "start": f"{year}-01-01", "end": f"{year}-12-31"},
        as_dict=True,
    )
    quarter = int(filters.quarter) if filters.get("quarter") else None
    section = filters.get("section") or "All"
    rows, sums = [], {"income": 0.0, "expense": 0.0}
    for kind, title in (("income", "Доходи"), ("expense", "Витрати")):
        if section not in ("All", {"income": "Income", "expense": "Expenses"}[kind]):
            continue
        number = 0
        for entry in (e for e in entries if e.entry_kind == kind):
            if quarter and (entry.entry_date.month - 1) // 3 + 1 != quarter:
                continue
            if kind == "expense" and filters.get("confirmed_only") and not entry.proof_document:
                continue
            number += 1
            sums[kind] += flt(entry.amount)
            rows.append({
                "section": frappe._(title), "line_no": number, "entry_date": entry.entry_date, "source_document": entry.source_document,
                "description": entry.description, "proof_document": entry.proof_document, "item": entry.item, "amount": flt(entry.amount),
            })
        rows.append({"section": frappe._(title), "description": frappe._("Разом"), "amount": round(sums[kind], 2)})
    if section == "All":
        rows.append({"section": frappe._("Підсумок"), "description": frappe._("Чистий дохід"), "amount": round(sums["income"] - sums["expense"], 2)})
    return structure.stacked(REPORT, columns, rows, get_report_structure(filters))
