# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""SSC Self Calculation: behaviour of the fields — creation, quarter, base kind, exemption dates, months (T-2883).

Source: docs/звітність/есв-фоп-за-себе.md (Поведінка полів). The rules of the server save are in ssc_self_calculation.py.
"""

import frappe
from frappe import _
from frappe.utils import add_months, cint, flt, getdate, nowdate

from beeone_app.core.forms import on_change, on_create, on_copy, totals
from beeone_app.tax_reporting.doctype.ssc_self_calculation.ssc_self_calculation import (
    SOLE_PROPRIETOR,
    calculate_totals,
    fill_months,
    quarter_rate,
)

DOCTYPE = "SSC Self Calculation"


def _previous_quarter(today):
    """The last ended quarter: (year, quarter)."""
    back = add_months(getdate(today), -3)
    return back.year, (back.month - 1) // 3 + 1


def _user_fop():
    """The main organization of the user when it is a sole proprietor."""
    from beeone_app.money.doctype.cash_payment.cash_payment_form import _user_organization

    organization = _user_organization()
    kind = frappe.db.get_value("Organization", organization, "legal_entity_kind") if organization else None
    return organization if kind == SOLE_PROPRIETOR else None


def _recount(doc):
    """The rows of the quarter by the base kind; a document without the quarter or the organization has no rows yet."""
    if not (doc.get("organization") and cint(doc.get("year")) and cint(doc.get("quarter"))):
        return
    fill_months(doc, recount=True)
    calculate_totals(doc)


@on_create(DOCTYPE)
def on_create_ssc_self_calculation(doc):
    from beeone_app.company.policy import default_ssc_base_kind

    doc.posting_date, doc.posting_time = nowdate(), frappe.utils.nowtime()
    doc.organization = doc.get("organization") or _user_fop()
    doc.year, doc.quarter = _previous_quarter(doc.posting_date)
    kind = default_ssc_base_kind(doc.organization, doc.posting_date) if doc.organization else None
    doc.base_kind = kind if kind == "chosen" else "minimum"
    doc.comment = ""
    try:
        _recount(doc)
    except frappe.ValidationError:  # the parameters are missing: the user is told at save
        frappe.clear_messages()


@on_copy(DOCTYPE)
def on_copy_ssc_self_calculation(doc, source):
    doc.posting_date, doc.posting_time = nowdate(), frappe.utils.nowtime()


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    _recount(doc)


@on_change(DOCTYPE, "year")
def on_change_year(doc, row=None):
    _recount(doc)


@on_change(DOCTYPE, "quarter")
def on_change_quarter(doc, row=None):
    _recount(doc)


@on_change(DOCTYPE, "base_kind")
def on_change_base_kind(doc, row=None):
    _recount(doc)


@on_change(DOCTYPE, "exempt_from")
def on_change_exempt_from(doc, row=None):
    _recount(doc)


@on_change(DOCTYPE, "exempt_to")
def on_change_exempt_to(doc, row=None):
    _recount(doc)


@on_change(DOCTYPE, "months.base")
def on_change_month_base(doc, row=None):
    if row is not None and not row.get("exempt"):
        row.amount = flt(flt(row.base) * flt(quarter_rate(doc)) / 100, 2)


@on_change(DOCTYPE, "months.exempt")
def on_change_month_exempt(doc, row=None):
    if row is not None and row.get("exempt"):
        row.base = row.amount = 0


@totals(DOCTYPE)
def calc_ssc_self_calculation_totals(doc):
    doc.total_amount = flt(sum(flt(r.amount) for r in doc.get("months") or []), 2)
    doc.due_amount = max(flt(doc.total_amount - flt(doc.get("paid_amount")), 2), 0)
