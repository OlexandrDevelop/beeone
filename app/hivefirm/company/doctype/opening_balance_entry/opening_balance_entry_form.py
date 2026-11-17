# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Opening Balance Entry: behaviour of the «Дата» field and the totals (KOM-191).

Source: docs/компанія/введення-початкових-залишків.md (Нумерація і дата; Поведінка полів › Шапка › Дата; А2–А4).
"""

import frappe
from frappe.utils import add_days, getdate

from hivefirm.company.doctype.opening_balance_entry.opening_balance_calc import (
    recalc_document_amount,
    reread_rates,
)
from hivefirm.core.forms import on_change, on_create, totals

DOCTYPE = "Opening Balance Entry"
END_OF_DAY = "23:59:59"


@on_create(DOCTYPE)
def fill_date(doc):
    """The end of the day before accounting_start_date; the current moment when the start date is not set."""
    from hivefirm.company.settings import get_setting

    start = getdate(get_setting("accounting_start_date")) if get_setting("accounting_start_date") else None
    if start and start.year > 1:
        doc.posting_date = add_days(start, -1)
        doc.posting_time = END_OF_DAY
    else:
        now = frappe.utils.now_datetime()
        doc.posting_date = now.date().isoformat()
        doc.posting_time = now.strftime("%H:%M:%S")


@on_change(DOCTYPE, "posting_date")
def on_date_change(doc, row=None):
    reread_rates(doc)
    recalc_document_amount(doc)


@totals(DOCTYPE)
def calc_totals(doc):
    recalc_document_amount(doc)
