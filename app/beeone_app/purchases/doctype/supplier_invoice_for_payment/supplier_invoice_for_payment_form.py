# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Supplier Invoice for Payment: «При зміні» of the order, the due date and the rows (ZAK-009).

Source of truth: docs/закупівлі/рахунок-постачальника.md («Підсумки документа», «Поведінка полів»). The shared chain organization /
counterparty / contract is in beeone_app/core/head_defaults.py.
"""

import frappe

from beeone_app.core.forms import confirm, on_change, on_create
from beeone_app.purchases import form_common as common
from beeone_app.purchases import pricing
from beeone_app.purchases.doctype.supplier_invoice_for_payment import supplier_invoice_for_payment_basis as basis

DOCTYPE = "Supplier Invoice for Payment"
_get = pricing._get
_set = pricing._set


def _rows(doc):
    return list(_get(doc, "inventory", []) or [])


def _append(doc, values):
    if isinstance(doc, dict):
        doc.setdefault("inventory", []).append(values)
        return values
    return doc.append("inventory", values)


def _totals(doc):
    pricing.recalc_totals(doc)


@on_create(DOCTYPE)
def on_create_invoice(doc):
    if not _get(doc, "supplier_date") and _get(doc, "posting_date"):
        _set(doc, "supplier_date", str(_get(doc, "posting_date"))[:10])


@on_change(DOCTYPE, "contract")
def on_change_contract_due_date(doc, row=None):
    if _get(doc, "contract"):
        _set(doc, "due_date", basis.due_date(_get(doc, "contract"), str(_get(doc, "posting_date") or "")[:10] or None))


@on_change(DOCTYPE, "supplier_order")
def on_change_supplier_order(doc, row=None):
    """The empty table is filled from the order with its prices; a filled one — after a question."""
    name = _get(doc, "supplier_order")
    if not name:
        return
    order = frappe.get_doc(basis.ORDER, name)
    if _rows(doc):
        confirm("Табличну частину буде перезаповнено за замовленням. Продовжити?", key="refill_by_order")
        _set(doc, "inventory", [])
    for values in basis.row_values(order):
        _append(doc, values)
    _totals(doc)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is not None:
        common.item_defaults(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.qty")
def on_change_qty(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.uom")
def on_change_uom(doc, row=None):
    if row is not None:
        common.uom_changed(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.price")
def on_change_price(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.amount")
def on_change_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_amount(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.vat_rate")
def on_change_vat_rate(doc, row=None):
    if row is not None:
        pricing.count_vat(doc, row)
    _totals(doc)


@on_change(DOCTYPE, "inventory.vat_amount")
def on_change_vat_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_vat_amount(doc, row)
    _totals(doc)
