# Copyright (c) 2026, HiveFirm contributors
# License: MIT. See LICENSE

"""Supplier Order: filling and «При зміні» of the header and the rows (ZAK-007).

Source of truth: docs/закупівлі/замовлення-постачальнику.md («Поведінка полів»). The prices and amounts are counted by
А1з–А4з of beeone_app/purchases/pricing.py, the shared helpers are in beeone_app/purchases/form_common.py.
"""

import frappe
from frappe.utils import getdate

from beeone_app.core.choice import choice
from beeone_app.core.forms import confirm, on_change, on_copy, on_create
from beeone_app.purchases import form_common as common
from beeone_app.purchases import pricing
from beeone_app.purchases.doctype.supplier_order import supplier_order_checks  # noqa: F401  (registers the choice of the state)

DOCTYPE = "Supplier Order"
_get = pricing._get
_set = pricing._set


def _rows(doc):
    return list(_get(doc, "inventory", []) or [])


# ---------------------------------------------------------------- creation and copying


@on_create(DOCTYPE)
def on_create_supplier_order(doc):
    if not _get(doc, "order_state"):
        _set(doc, "order_state", common.setting("new_supplier_order_state"))
    if not _get(doc, "receipt_date") and _get(doc, "posting_date"):
        _set(doc, "receipt_date", getdate(doc.get("posting_date")))
    if not _get(doc, "use_payment_calendar") and common.setting("plan_payment_in_orders"):
        _set(doc, "use_payment_calendar", 1)
    if _get(doc, "use_payment_calendar"):
        pricing.enable_calendar(doc)


@on_copy(DOCTYPE)
def on_copy_supplier_order(doc, source):
    """A copy gets the initial state and the new date of receipt; the dates of the calendar keep their distance in days."""
    from datetime import timedelta

    _set(doc, "order_state", common.setting("new_supplier_order_state") or _get(doc, "order_state"))
    old_date, new_date = _get(source, "posting_date"), _get(doc, "posting_date")
    _set(doc, "receipt_date", getdate(new_date) if new_date else None)
    if old_date and new_date:
        shift = timedelta(days=(getdate(new_date) - getdate(old_date)).days)
        for row in _get(doc, "payment_calendar", []) or []:
            if _get(row, "payment_date"):
                _set(row, "payment_date", getdate(row.payment_date) + shift)
        for row in _rows(doc):
            if _get(row, "row_receipt_date"):
                _set(row, "row_receipt_date", getdate(row.row_receipt_date) + shift)


# ---------------------------------------------------------------- header


def _after_prices_changed(doc, question):
    if _rows(doc):
        confirm(question, key="refill_prices")
        pricing.refill_prices(doc)


@on_change(DOCTYPE, "organization")
def on_change_organization(doc, row=None):
    _set(doc, "contract", common.main_contract(_get(doc, "organization"), _get(doc, "counterparty")))
    _set(doc, "bank_account", None)
    common.fill_from_contract(doc)


@on_change(DOCTYPE, "counterparty")
def on_change_counterparty(doc, row=None):
    _set(doc, "contract", common.main_contract(_get(doc, "organization"), _get(doc, "counterparty")))
    common.fill_from_contract(doc)
    if not _get(doc, "counterparty_price_type"):
        common.default_price_type(doc)
    _after_prices_changed(doc, "Змінився постачальник. Перезаповнити ціни?")


@on_change(DOCTYPE, "contract")
def on_change_contract(doc, row=None):
    common.fill_from_contract(doc)
    _after_prices_changed(doc, "Змінився договір. Перезаповнити ціни?")


@on_change(DOCTYPE, "counterparty_price_type")
def on_change_price_type(doc, row=None):
    common.fill_from_price_type(doc)
    pricing.recalc_totals(doc)
    _after_prices_changed(doc, "Змінився вид цін. Перезаповнити ціни?")


@on_change(DOCTYPE, "posting_date")
def on_change_posting_date(doc, row=None):
    common.apply_rate(doc)
    receipt = _get(doc, "receipt_date")
    posting = getdate(doc.get("posting_date")) if _get(doc, "posting_date") else None
    if posting and (not receipt or getdate(receipt) < posting):
        _set(doc, "receipt_date", posting)
    _after_prices_changed(doc, "Дата змінилася. Перезаповнити ціни?")


@on_change(DOCTYPE, "currency")
def on_change_currency(doc, row=None):
    common.apply_rate(doc)
    _after_prices_changed(doc, "Змінилася валюта. Перезаповнити ціни?")


@on_change(DOCTYPE, "exchange_rate")
def on_change_exchange_rate(doc, row=None):
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "amount_includes_vat")
def on_change_amount_includes_vat(doc, row=None):
    common.apply_taxation(doc)


@on_change(DOCTYPE, "vat_taxation")
def on_change_vat_taxation(doc, row=None):
    common.apply_taxation(doc)


@on_change(DOCTYPE, "receipt_date")
def on_change_receipt_date(doc, row=None):
    """The rows whose date was the old date of receipt get the new one."""
    before = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    old = _get(before, "receipt_date") if before else None
    for row_ in _rows(doc):
        if not _get(row_, "row_receipt_date") or (old and getdate(row_.row_receipt_date) == getdate(old)):
            _set(row_, "row_receipt_date", _get(doc, "receipt_date"))


@on_change(DOCTYPE, "customer_order")
def on_change_customer_order(doc, row=None):
    for row_ in _rows(doc):
        if not _get(row_, "row_customer_order"):
            _set(row_, "row_customer_order", _get(doc, "customer_order"))


@on_change(DOCTYPE, "use_payment_calendar")
def on_change_use_payment_calendar(doc, row=None):
    if _get(doc, "use_payment_calendar"):
        pricing.enable_calendar(doc)
    else:
        doc.set("payment_calendar", []) if hasattr(doc, "set") and not isinstance(doc, dict) else doc.update({"payment_calendar": []})


# ---------------------------------------------------------------- rows


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    common.item_defaults(doc, row)
    _set(row, "row_receipt_date", _get(doc, "receipt_date"))
    _set(row, "row_customer_order", _get(doc, "customer_order"))
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.item_variant")
def on_change_item_variant(doc, row=None):
    if row is None:
        return
    price, _warning = pricing.price_for_row(doc, row)
    _set(row, "price", price)
    pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is not None:
        common.uom_changed(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.amount")
def on_change_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_amount(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is not None:
        pricing.count_vat(doc, row)
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_change_vat_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_vat_amount(doc, row)
    pricing.recalc_totals(doc)


# ---------------------------------------------------------------- payment calendar


@on_change(DOCTYPE, "payment_calendar.payment_percent")
def on_change_payment_percent(doc, row=None):
    pricing.recalc_calendar(doc)


@on_change(DOCTYPE, "payment_calendar.payment_amount")
def on_change_payment_amount(doc, row=None):
    """A manual amount gives the percent and the VAT of the payment."""
    document_amount = pricing._dec(_get(doc, "document_amount"))
    if row is None or not document_amount:
        return
    percent = pricing._round2(pricing._dec(_get(row, "payment_amount")) / document_amount * pricing.HUNDRED)
    _set(row, "payment_percent", float(percent))
    _set(row, "payment_vat_amount", float(pricing._vat_of_percent(doc, percent)))


# ---------------------------------------------------------------- choices


@choice(DOCTYPE, "counterparty", message="Контрагент „{значення}“ не підходить для цього документа")
def counterparty_choice(doc, row=None):
    # the filter «Постачальник» is soft: a counterparty without the flag is still accepted by the save checks
    return {"is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "contract")
def contract_choice(doc, row=None):
    return {
        "counterparty": _get(doc, "counterparty") or "",
        "organization": _get(doc, "organization") or "",
        "contract_kind": "with_supplier",
        "deletion_mark": 0,
    }


@choice(DOCTYPE, "counterparty_price_type")
def price_type_choice(doc, row=None):
    return {"counterparty": _get(doc, "counterparty") or "", "disabled": 0}


@choice(DOCTYPE, "receipt_warehouse")
def warehouse_choice(doc, row=None):
    return {"unit_type": ["in", ["warehouse", "retail_store"]], "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "department")
def department_choice(doc, row=None):
    return {"unit_type": "department", "is_group": 0, "deletion_mark": 0}


@choice(DOCTYPE, "inventory.item")
def item_choice(doc, row=None):
    return {"is_group": 0, "disabled": 0, "item_type": ["in", ["stock", "service"]]}


@choice(DOCTYPE, "inventory.item_variant")
def variant_choice(doc, row=None):
    return {"item": _get(row, "item") or ""} if row is not None else {}
