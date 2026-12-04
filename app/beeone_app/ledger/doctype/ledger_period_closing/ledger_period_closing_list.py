# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""BUH-120: Ledger Period Closing list columns, filters, row colour and the form commands.

Source: docs/бухоблік/закриття-періоду.md (Форми, Права).
"""

import frappe
from frappe import _
from frappe.utils import get_first_day, get_last_day, getdate

DOCTYPE = "Ledger Period Closing"
COLUMNS = (
    ("period", "Місяць"),
    ("organization", "Організація"),
    ("closing_state", "Стан"),
    ("name", "Номер"),
    ("responsible", "Відповідальний"),
)
FILTER_FIELDS = ("organization", "year")
COMMANDS = (
    "Виконати закриття",
    "Виконати з кроку…",
    "Скасувати закриття",
    "Журнал проводок",
    "ОСВ за місяць",
)
# commands that change the ledger need the accountant; the reports are open to the viewers too
ACCOUNTANT_COMMANDS = COMMANDS[:3]


def columns():
    return [{"fieldname": f, "label": _(label)} for f, label in COLUMNS]


def commands():
    return [_(label) for label in COMMANDS]


def row_color(state) -> str:
    from beeone_app.ledger.doctype.ledger_period_closing.ledger_period_closing_form import state_color

    return state_color(state)


def year_filter(year):
    """Filters of the list for the calendar year of the month (the closing month is the first day of it)."""
    year = int(year)
    return [[DOCTYPE, "period", "between", [f"{year}-01-01", f"{year}-12-31"]]]


@frappe.whitelist()
def get_list_data(organization=None, year=None):
    """Rows of the list filtered by organization and year, the latest month first."""
    filters = []
    if organization:
        filters.append([DOCTYPE, "organization", "=", organization])
    if year:
        filters += year_filter(year)
    data = frappe.get_list(
        DOCTYPE,
        filters=filters,
        fields=["name", "period", "organization", "closing_state", "responsible", "docstatus"],
        order_by="period desc",
    )
    for row in data:
        row["color"] = row_color(row.get("closing_state"))
    return {"columns": columns(), "data": data}


def command_context(doc) -> dict:
    """Parameters the form commands «Журнал проводок» and «ОСВ за місяць» open the reports with."""
    if isinstance(doc, str):
        doc = frappe.get_doc(DOCTYPE, doc)
    period = getdate(doc.get("period"))
    return {
        "journal": {"registrar": doc.get("name")},
        "trial_balance": {
            "organization": doc.get("organization"),
            "from": str(get_first_day(period)),
            "to": str(get_last_day(period)),
        },
    }


@frappe.whitelist()
def get_command_context(name):
    frappe.get_doc(DOCTYPE, name).check_permission("read")
    return command_context(name)
