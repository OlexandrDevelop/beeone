# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Month Closing: behaviour of the header (FIN-02-1).

Source: docs/фінанси/закриття-місяця.md (Поведінка полів › Місяць): a change of the month gives the first day of the month,
the date of the document and the lock date = the last day of the month, the cost method of the accounting policy and
«Передати в бухоблік» (on when the organization keeps the regulated ledger in the month).
"""

import frappe
from frappe.utils import get_first_day, get_last_day, getdate

from beeone_app.core.forms import on_change, on_create

DOCTYPE = "Month Closing"
END_OF_DAY = "23:59:59"


def _apply_month(doc):
    if not doc.get("period_month"):
        return
    doc.period_month = get_first_day(getdate(doc.period_month))
    doc.posting_date = get_last_day(doc.period_month)
    doc.posting_time = END_OF_DAY
    doc.lock_date_target = doc.posting_date
    if doc.get("organization"):
        from beeone_app.company.policy import cost_method_on_date

        doc.cost_method = cost_method_on_date(doc.organization, doc.period_month) or doc.get("cost_method")
        from beeone_app.finance.month_closing import ledger_transfer

        ledger_transfer.default_flag(doc)


@on_change(DOCTYPE, "period_month")
def on_change_period_month(doc, row=None):
    _apply_month(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    _apply_month(doc)


@on_create(DOCTYPE)
def on_create_month_closing(doc):
    """A new closing: the month fields and «Передати в бухоблік» of the organization filled by default."""
    _apply_month(doc)
