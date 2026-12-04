# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Field behaviour of the Special Wear Monthly Writeoff form (MAI-073, FND-004).

Source of truth: docs/майно/списання-вартості-спецодягу.md, «Поведінка полів». The checks on save and posting are in
special_wear_monthly_writeoff.py; the calculation (А1) is MAI-049.
"""

import frappe
from frappe.utils import get_last_day, getdate, today

from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Special Wear Monthly Writeoff"
TABLE = "lines"
MONTHS = (
    "січень", "лютий", "березень", "квітень", "травень", "червень",
    "липень", "серпень", "вересень", "жовтень", "листопад", "грудень",
)  # fmt: skip


def month_end(day):
    return getdate(get_last_day(getdate(day or today())))


def month_label(day) -> str:
    day = getdate(day)
    return f"{MONTHS[day.month - 1]} {day.year}"


def _get(doc, key, default=None):
    value = doc.get(key) if hasattr(doc, "get") else getattr(doc, key, None)
    return default if value is None else value


def _default_organization():
    from beeone_app.company.doctype.cash_box.cash_box_form import default_organization

    return default_organization()


@on_create(DOCTYPE)
def on_create_special_wear_monthly_writeoff(doc):
    doc.posting_date = month_end(today())
    doc.organization = _default_organization()


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    """The date is brought to the end of its month; the calculation is redone on posting."""
    if _get(doc, "posting_date"):
        doc.posting_date = month_end(doc.posting_date)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    """The calculation belongs to the organization: it is cleared when the organization changes."""
    doc.set(TABLE, [])
    doc.total_amount = 0
