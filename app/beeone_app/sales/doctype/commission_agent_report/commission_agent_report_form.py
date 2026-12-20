# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Commission Agent Report: «При зміні», defaults and totals (PRD-012).

Source of truth: docs/продажі/звіт-комісіонера.md (А12, «Підсумки», «Поведінка полів»). A row is counted as in
`pricing.py` (А2); `row_commission_amount = round(total × row_commission_percent / 100, 2)`; the header takes
`document_amount` = Σ total, `vat_amount` = Σ vat_amount, `commission_amount` = Σ row_commission_amount and
`payable_amount` = `document_amount` − `commission_amount`. The server counts them again before the save.
"""

import frappe
from frappe import _
from frappe.utils import add_months, get_first_day, get_last_day, getdate, nowdate

from beeone_app.core.forms import on_change, on_create, totals
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Commission Agent Report"
TABLE = "inventory"


def _rows(doc):
    return pricing._get(doc, TABLE, []) or []


def previous_month():
    """The first and the last day of the previous month (docs/продажі/звіт-комісіонера.md:140)."""
    day = add_months(nowdate(), -1)
    return str(get_first_day(day)), str(get_last_day(day))


def contract_percent(contract):
    """«Винагорода, %» of the contract (docs/продажі/звіт-комісіонера.md:175)."""
    if not contract:
        return None
    return frappe.db.get_value("Counterparty Contract", contract, "commission_percent")


def _count_row(doc, row):
    pricing.recalc_row(doc, row)
    percent = pricing._dec(pricing._get(row, "row_commission_percent"))
    pricing._set(row, "row_commission_amount", float(pricing._round2(pricing._dec(pricing._get(row, "total")) * percent / 100)))


def recalculate(doc):
    """А12 for every row and the totals of the header."""
    header_percent = pricing._get(doc, "commission_percent")
    for row in _rows(doc):
        if not pricing._get(row, "shipment_date") and pricing._get(doc, "period_to"):
            # the default of the shipment date of a row is the end of the report period
            pricing._set(row, "shipment_date", pricing._get(doc, "period_to"))
        if pricing._get(row, "row_commission_percent") is None:
            pricing._set(row, "row_commission_percent", header_percent or 0)
        _count_row(doc, row)
    pricing.recalc_totals(doc, (TABLE,))
    commission = sum((pricing._dec(pricing._get(row, "row_commission_amount")) for row in _rows(doc)), pricing._dec(0))
    document_amount = pricing._dec(pricing._get(doc, "document_amount"))
    pricing._set(doc, "commission_amount", float(pricing._round2(commission)))
    pricing._set(doc, "payable_amount", float(pricing._round2(document_amount - commission)))


def check_shipment_dates(doc):
    """The shipment date of a row (the first event of VAT, Tax Code art. 187.1) lies in the report period and is not later
    than the date of the report: period_from ≤ shipment_date ≤ posting_date."""
    period_from, posting_date = getdate(doc.get("period_from")), getdate(doc.get("posting_date"))
    for row in _rows(doc):
        value = pricing._get(row, "shipment_date")
        if not value:
            continue
        day = getdate(value)
        if (period_from and day < period_from) or (posting_date and day > posting_date):
            frappe.throw(_("Shipment date of a row is outside the report period or later than the report date"))


@on_create(DOCTYPE)
def on_create_report(doc):
    period_from, period_to = previous_month()
    if not pricing._get(doc, "period_from"):
        pricing._set(doc, "period_from", period_from)
    if not pricing._get(doc, "period_to"):
        pricing._set(doc, "period_to", period_to)
    if not pricing._get(doc, "currency"):
        pricing._set(doc, "currency", frappe.db.get_single_value("BeeOne Settings", "accounting_currency"))
    if not pricing._get(doc, "business_line"):
        pricing._set(doc, "business_line", frappe.db.get_single_value("BeeOne Settings", "default_business_line"))
    if not pricing._get(doc, "department"):
        pricing._set(doc, "department", frappe.db.get_single_value("BeeOne Settings", "default_department"))


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    percent = contract_percent(pricing._get(doc, "contract"))
    if percent is not None:
        pricing._set(doc, "commission_percent", percent)
        on_change_commission_percent(doc)


@on_change(DOCTYPE, "commission_percent")
def on_change_commission_percent(doc, row=None):
    percent = pricing._get(doc, "commission_percent") or 0
    for line in _rows(doc):
        pricing._set(line, "row_commission_percent", percent)
    recalculate(doc)


@on_change(DOCTYPE, "inventory.row_commission_percent")
def on_change_row_percent(doc, row=None):
    recalculate(doc)


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    recalculate(doc)


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    recalculate(doc)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    recalculate(doc)


@totals(DOCTYPE)
def count_totals(doc):
    recalculate(doc)
