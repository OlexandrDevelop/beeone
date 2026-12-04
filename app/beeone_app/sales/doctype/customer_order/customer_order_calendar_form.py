# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Customer Order: payment calendar (A4) and the copy of the applied discounts (PRD-025).

Source of truth: docs/продажі/замовлення-покупця.md (A4; «Використовувати платіжний календар»;
ТЧ «Платіжний календар»; ТЧ «Застосовані знижки»).
"""

from datetime import timedelta

import frappe
from frappe.utils import getdate

from beeone_app.core.forms import on_change, on_copy, on_create
from beeone_app.sales.doctype.customer_order import pricing

DOCTYPE = "Customer Order"
TABLE = "payment_calendar"
HUNDRED = pricing.Decimal(100)


def _rows(doc):
    return list(pricing._get(doc, TABLE, []) or [])


def _document_date(doc):
    value = pricing._get(doc, "posting_date")
    return getdate(value) if value else None


def _first_date(doc):
    return pricing._get(doc, "shipment_date") or _document_date(doc)


def _append_row(doc, values):
    if isinstance(doc, dict):
        doc.setdefault(TABLE, []).append(values)
        return values
    return doc.append(TABLE, values)


def _setting(fieldname):
    from beeone_app.company.settings import get_setting

    try:
        return get_setting(fieldname)
    except Exception:
        return None


def fill_new_rows(doc):
    """A row added without a date or a percent: the date of the previous row, the percent 100 − Σ of the others."""
    rows = _rows(doc)
    for no, row in enumerate(rows):
        if not pricing._get(row, "payment_date"):
            previous = pricing._get(rows[no - 1], "payment_date") if no else None
            pricing._set(row, "payment_date", previous or _first_date(doc))
        if pricing._get(row, "payment_percent") is None:
            others = sum((pricing._dec(pricing._get(other, "payment_percent")) for other in rows if other is not row), pricing.Decimal(0))
            pricing._set(row, "payment_percent", float(max(HUNDRED - others, pricing.Decimal(0))))


def _vat_of_percent(doc, percent):
    return pricing._round2(pricing._dec(pricing._get(doc, "vat_amount")) * percent / HUNDRED)


def recalc_calendar(doc):
    """A4: the amounts of the rows follow `payment_percent`; the rounding difference goes to the last row."""
    if not pricing._get(doc, "use_payment_calendar"):
        return
    fill_new_rows(doc)
    rows = _rows(doc)
    if not rows:
        return
    document_amount = pricing._dec(pricing._get(doc, "document_amount"))
    vat_amount = pricing._dec(pricing._get(doc, "vat_amount"))
    paid = paid_vat = pricing.Decimal(0)
    for row in rows:
        percent = pricing._dec(pricing._get(row, "payment_percent"))
        amount = pricing._round2(document_amount * percent / HUNDRED)
        vat = _vat_of_percent(doc, percent)
        paid += amount
        paid_vat += vat
        pricing._set(row, "payment_amount", float(amount))
        pricing._set(row, "payment_vat_amount", float(vat))
    total_percent = sum((pricing._dec(pricing._get(row, "payment_percent")) for row in rows), pricing.Decimal(0))
    if total_percent == HUNDRED:
        last = rows[-1]
        pricing._set(last, "payment_amount", float(pricing._dec(pricing._get(last, "payment_amount")) + document_amount - paid))
        pricing._set(last, "payment_vat_amount", float(pricing._dec(pricing._get(last, "payment_vat_amount")) + vat_amount - paid_vat))


def enable_calendar(doc):
    """One row: the shipment date (or the document date), 100 %; then A4."""
    if _rows(doc):
        return
    _append_row(
        doc,
        {"payment_date": _first_date(doc), "payment_percent": 100, "payment_amount": 0, "payment_vat_amount": 0},
    )
    recalc_calendar(doc)


@on_create(DOCTYPE)
def on_create_customer_order_calendar(doc):
    if not pricing._get(doc, "use_payment_calendar") and _setting("plan_payment_in_orders"):
        pricing._set(doc, "use_payment_calendar", 1)
    if pricing._get(doc, "use_payment_calendar"):
        enable_calendar(doc)


@on_change(DOCTYPE, "use_payment_calendar")
def on_change_use_payment_calendar(doc, row=None):
    if pricing._get(doc, "use_payment_calendar"):
        enable_calendar(doc)
    elif isinstance(doc, dict):
        doc[TABLE] = []
    else:
        doc.set(TABLE, [])


@on_change(DOCTYPE, "payment_calendar.payment_percent")
def on_change_payment_percent(doc, row=None):
    recalc_calendar(doc)


@on_change(DOCTYPE, "payment_calendar.payment_amount")
def on_change_payment_amount(doc, row=None):
    if row is None:
        return
    document_amount = pricing._dec(pricing._get(doc, "document_amount"))
    if not document_amount:
        return
    percent = pricing._round2(pricing._dec(pricing._get(row, "payment_amount")) / document_amount * HUNDRED)
    pricing._set(row, "payment_percent", float(percent))
    pricing._set(row, "payment_vat_amount", float(_vat_of_percent(doc, percent)))


@on_copy(DOCTYPE)
def on_copy_customer_order_calendar(doc, source):
    """The dates of the calendar keep their distance in days from the document date; the applied discounts are dropped."""
    old_date = _document_date(source)
    new_date = _document_date(doc)
    if old_date and new_date:
        shift = timedelta(days=(new_date - old_date).days)
        for row in _rows(doc):
            date = pricing._get(row, "payment_date")
            if date:
                pricing._set(row, "payment_date", getdate(date) + shift)
    if isinstance(doc, dict):
        doc["auto_discount_detail"] = []
    else:
        doc.set("auto_discount_detail", [])
