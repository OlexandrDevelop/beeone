# Copyright (c) 2026, BeeOne contributors
# License: MIT. See LICENSE

"""Landed Cost: «При зміні» of the rows «Витрати», totals and the allocation А13 (ZAK-008).

Source of truth: docs/закупівлі/додаткові-витрати.md («Підсумки документа», А13, «Поведінка полів»). `document_amount` = Σ `costs.amount`
(without VAT), `vat_amount` = Σ `costs.vat_amount`; the allocation spreads `document_amount` over the rows of the receipts by
`distribution_method`: the amount of the row (`by_amount`), the quantity (`by_qty`), the weight (`by_weight`); `manual` keeps the
typed values. The rounding difference goes to the row with the biggest base.
"""

from decimal import Decimal

import frappe
from frappe import _

from beeone_app.core.forms import on_change, on_create
from beeone_app.purchases import form_common as common
from beeone_app.purchases import pricing

DOCTYPE = "Landed Cost"
DEFAULT_METHOD = "by_amount"
_get = pricing._get
_set = pricing._set
_dec = pricing._dec


def _rows(doc, table="costs"):
    return list(_get(doc, table, []) or [])


# ---------------------------------------------------------------- totals and А13


def recalc_totals(doc):
    rows = _rows(doc)
    if not rows:
        return
    _set(doc, "document_amount", float(sum((_dec(_get(r, "amount")) for r in rows), Decimal(0))))
    _set(doc, "vat_amount", float(sum((_dec(_get(r, "vat_amount")) for r in rows), Decimal(0))))


def _base(doc, row, method):
    if method == "by_amount":
        return _dec(_get(row, "base_amount"))
    if method == "by_qty":
        return _dec(_get(row, "qty"))
    if method == "by_weight":
        weight = _dec(frappe.db.get_value("Item", _get(row, "item"), "weight")) if _get(row, "item") else Decimal(0)
        if weight <= 0:
            frappe.throw(_("Вага номенклатури „{0}“ не задана").format(_get(row, "item")))
        return weight * _dec(_get(row, "qty"))
    return Decimal(0)


def allocate(doc):
    """А13: `allocated_amount` of every row of «Накладні та розподіл»; `manual` is left as typed."""
    method = _get(doc, "distribution_method") or DEFAULT_METHOD
    rows = _rows(doc, "allocation")
    if method == "manual" or not rows:
        return
    total = _dec(_get(doc, "document_amount"))
    bases = [_base(doc, row, method) for row in rows]
    whole = sum(bases, Decimal(0))
    if whole <= 0:
        for row in rows:
            _set(row, "allocated_amount", 0)
        return
    shares = [pricing._round2(total * base / whole) for base in bases]
    shares[bases.index(max(bases))] += total - sum(shares, Decimal(0))
    for row, share in zip(rows, shares):
        _set(row, "allocated_amount", float(share))


def _recalc(doc):
    recalc_totals(doc)
    allocate(doc)


# ---------------------------------------------------------------- creation


@on_create(DOCTYPE)
def on_create_landed_cost(doc):
    if not _get(doc, "distribution_method"):
        _set(doc, "distribution_method", DEFAULT_METHOD)
    for row in _rows(doc):
        if not _get(row, "cost_kind"):
            _set(row, "cost_kind", "other")


# ---------------------------------------------------------------- header


@on_change(DOCTYPE, "distribution_method")
def on_change_distribution_method(doc, row=None):
    allocate(doc)


@on_change(DOCTYPE, "vat_taxation")
def on_change_vat_taxation(doc, row=None):
    common.apply_taxation(doc, ("costs",))
    _recalc(doc)


@on_change(DOCTYPE, "amount_includes_vat")
def on_change_amount_includes_vat(doc, row=None):
    for row in _rows(doc):
        pricing.count_vat(doc, row)
    _recalc(doc)


# ---------------------------------------------------------------- «Витрати»


@on_change(DOCTYPE, "costs.item")
def on_change_cost_item(doc, row=None):
    if row is None or not _get(row, "item"):
        return
    vat_rate, stock_uom = frappe.db.get_value("Item", _get(row, "item"), ["vat_rate", "stock_uom"])
    _set(row, "cost_kind", "other")
    _set(row, "qty", 1)
    _set(row, "uom_doctype", "UOM")
    _set(row, "uom", stock_uom)
    _set(row, "conversion_factor", 1)
    _set(row, "vat_rate", common.exempt_vat_rate() if _get(doc, "vat_taxation", "taxable") != "taxable" else vat_rate)
    price, _warning = pricing.price_for_row(doc, {"item": _get(row, "item"), "conversion_factor": 1, "vat_rate": _get(row, "vat_rate")})
    _set(row, "price", price)
    pricing.recalc_row(doc, row)
    _recalc(doc)


@on_change(DOCTYPE, "costs.uom")
def on_change_cost_uom(doc, row=None):
    if row is not None:
        common.uom_changed(doc, row)
    _recalc(doc)


@on_change(DOCTYPE, "costs.qty")
def on_change_cost_qty(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
    _recalc(doc)


@on_change(DOCTYPE, "costs.price")
def on_change_cost_price(doc, row=None):
    if row is not None:
        pricing.recalc_row(doc, row)
    _recalc(doc)


@on_change(DOCTYPE, "costs.amount")
def on_change_cost_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_amount(doc, row)
    _recalc(doc)


@on_change(DOCTYPE, "costs.vat_rate")
def on_change_cost_vat_rate(doc, row=None):
    if row is not None:
        pricing.count_vat(doc, row)
    _recalc(doc)


@on_change(DOCTYPE, "costs.vat_amount")
def on_change_cost_vat_amount(doc, row=None):
    if row is not None:
        pricing.recalc_from_vat_amount(doc, row)
    _recalc(doc)


# ---------------------------------------------------------------- «Накладні та розподіл»


@on_change(DOCTYPE, "allocation.receipt")
def on_change_allocation_receipt(doc, row=None):
    if row is not None:
        _read_receipt_row(row)
    allocate(doc)


@on_change(DOCTYPE, "allocation.receipt_row")
def on_change_allocation_receipt_row(doc, row=None):
    if row is not None:
        _read_receipt_row(row)
    allocate(doc)


def _read_receipt_row(row):
    """`item`, `item_variant`, `batch`, `qty`, `base_amount` of the row come from the row of the receipt."""
    receipt, number = _get(row, "receipt"), int(_get(row, "receipt_row") or 0)
    if not receipt:
        return
    inventory = frappe.get_all(
        "Purchase Receipt Item",
        filters={"parent": receipt, "parenttype": "Purchase Receipt"},
        fields=["item", "item_variant", "batch", "qty", "amount"],
        order_by="idx asc",
    )
    if not 1 <= number <= len(inventory):
        return
    source = inventory[number - 1]
    for field, value in (("item", source.item), ("item_variant", source.item_variant), ("batch", source.batch), ("qty", source.qty), ("base_amount", source.amount)):
        _set(row, field, value)


def sync_from_receipts(doc):
    """The server reads the values of the rows from the receipts again before saving."""
    for row in _rows(doc, "allocation"):
        if _get(row, "receipt") and _get(row, "receipt_row"):
            _read_receipt_row(row)


def prepare(doc):
    """Before saving: the rows «Витрати» by А2з, the totals, the rows of the allocation from the receipts, А13."""
    for row in _rows(doc):
        if _get(row, "price") is not None or _get(row, "amount") is not None:
            pricing.sync_row(doc, row)
    sync_from_receipts(doc)
    recalc_totals(doc)
    if all(_get(row, "receipt") for row in _rows(doc, "allocation")):
        allocate(doc)


# ---------------------------------------------------------------- the command «Підібрати накладні»


@frappe.whitelist()
def pick_receipts(organization, posting_date=None, taken=None):
    """The rows of the posted receipts «Від постачальника» of the organization up to the date of the document (all rows of a receipt)."""
    if not organization:
        frappe.throw(_("Не заповнено поле „Організація“"), frappe.MandatoryError)
    taken = {tuple(x) for x in (frappe.parse_json(taken) if taken else [])}
    filters = {"organization": organization, "docstatus": 1, "operation_kind": "from_supplier"}
    if posting_date:
        filters["posting_date"] = ["<=", str(posting_date)[:10]]
    rows = []
    for receipt in frappe.get_all("Purchase Receipt", filters=filters, pluck="name", order_by="posting_date asc, posting_time asc, name asc"):
        items = frappe.get_all(
            "Purchase Receipt Item",
            filters={"parent": receipt, "parenttype": "Purchase Receipt"},
            fields=["item", "item_variant", "batch", "qty", "amount"],
            order_by="idx asc",
        )
        for number, item in enumerate(items, start=1):
            if (receipt, number) in taken:
                continue
            rows.append(
                {"receipt": receipt, "receipt_row": number, "item": item.item, "item_variant": item.item_variant, "batch": item.batch, "qty": item.qty, "base_amount": item.amount}
            )
    return rows


@frappe.whitelist()
def distribute(doc):
    """The command «Розподілити»: А13 for the given (maybe unsaved) document; returns the amounts of the rows."""
    doc = frappe.parse_json(doc)
    recalc_totals(doc)
    allocate(doc)
    return {
        "document_amount": _get(doc, "document_amount"),
        "vat_amount": _get(doc, "vat_amount"),
        "allocated": [_get(row, "allocated_amount") for row in _rows(doc, "allocation")],
    }
