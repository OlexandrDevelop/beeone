# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Supplier Return: «При зміні» of the basis and of the rows, totals (ZAK-039).

Source of truth: docs/закупівлі/повернення-постачальнику.md («Поведінка полів», А9з, А2з). The shared chain organization / counterparty /
contract is in beeone_app/core/head_defaults.py.
"""

import frappe

from beeone_app.core.forms import confirm, on_change, on_create
from beeone_app.purchases import form_common as common
from beeone_app.purchases import pricing
from beeone_app.purchases.doctype.supplier_return import supplier_return_basis as basis

DOCTYPE = "Supplier Return"
_get = pricing._get
_set = pricing._set


def _rows(doc):
    return list(_get(doc, "inventory", []) or [])


def _append(doc, values):
    if isinstance(doc, dict):
        doc.setdefault("inventory", []).append(values)
        return values
    return doc.append("inventory", values)


@on_create(DOCTYPE)
def on_create_supplier_return(doc):
    if not _get(doc, "operation_kind"):
        _set(doc, "operation_kind", "to_supplier")


@on_change(DOCTYPE, "base_receipt")
def on_change_base_receipt(doc, row=None):
    """The header is taken from the receipt; the empty table is filled by А9з (the filled one — after a question)."""
    receipt_name = _get(doc, "base_receipt")
    if not receipt_name:
        return
    receipt = frappe.get_doc(basis.RECEIPT, receipt_name)
    if receipt.docstatus != 1:
        return
    for field in basis.HEADER_FIELDS:
        if receipt.get(field) is not None:
            _set(doc, field, receipt.get(field))
    if _rows(doc):
        confirm("Табличну частину буде перезаповнено за накладною. Продовжити?", key="refill_by_receipt")
        _set(doc, "inventory", [])
    for values in basis.fill_rows(doc, receipt):
        pricing.recalc_row(doc, _append(doc, values))
    pricing.recalc_totals(doc)


def _totals(doc):
    pricing.recalc_totals(doc)


@on_change(DOCTYPE, "inventory.item")
def on_change_item(doc, row=None):
    if row is None:
        return
    common.item_defaults(doc, row)
    _set(row, "receipt_row", None)
    if _get(doc, "base_receipt"):
        source = frappe.db.get_value(
            "Purchase Receipt Item", {"parent": _get(doc, "base_receipt"), "item": _get(row, "item")}, ["price", "vat_rate"], as_dict=True
        )
        if source:
            _set(row, "price", source.price)
            _set(row, "vat_rate", source.vat_rate)
            pricing.recalc_row(doc, row)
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
